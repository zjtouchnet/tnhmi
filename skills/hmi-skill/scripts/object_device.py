"""Compile a device-only workflow round through the native Lua device planner."""

import base64
from collections import Counter
from copy import deepcopy
import json
import re
from types import SimpleNamespace

import device_task_io
import hmi_tasks as io
from project_lua_links import _links, _tokens
import workflow_checks
import workflow_plan


DEVICE_OPS = frozenset(("device.create", "points.add", "points.copy", "device.update", "points.update",
                        "device.customLua.create"))
_FIELDS = {
    "device.create": {"driverId", "model", "interface", "draftMode", "deviceId",
                      "deviceCode", "displayName", "location", "values", "enabled"},
    "points.copy": {"sourceDeviceId", "deviceId", "points", "createMembers"},
    "points.add": {"deviceId", "points", "range", "createMembers"},
    "device.update": {"deviceId", "patch"},
    "points.update": {"deviceId", "pointIds", "patch"},
}
_POINT_FIELDS = {"pointId", "name", "displayName", "description", "segment", "address",
                 "dataType", "length", "accessMode", "fields", "sampling", "reporting"}
_CONNECTION_FIELDS = {"ipAddress", "port", "stationNumber", "baudRate", "dataBits",
                      "stopBits", "parity", "packInterval"}
_SCRIPT_FIELDS = {"lua_str", "script", "code"}
_ID_FIELDS = {"deviceId": "deviceId", "device_id": "deviceId", "dev_id": "deviceId",
              "pointId": "pointId", "point_id": "pointId", "variableId": "pointId",
              "memberId": "memberId"}
_POINT_NAMES = (("name",), ("displayName",), ("fields", "var_name"))
_ITEM_NAMES = (("name",), ("displayName",))
_DEVICE_NAMES = (("deviceCode",), ("displayName",))


def _require(condition, message):
    if not condition:
        raise io.TaskError("invalid_device_operation", message)


def _fields(value, allowed, required=()):
    return isinstance(value, dict) and set(required) <= value.keys() <= set(allowed)


def _text(value):
    return (isinstance(value, str) and 0 < len(value) <= 128 and value == value.strip()
            and all(ord(char) >= 32 and ord(char) != 127 for char in value))


def _point(row, *, template=False):
    required = {"segment", "dataType"} if template else {"name", "segment", "address", "dataType"}
    allowed = _POINT_FIELDS - {"pointId", "name", "address", "displayName"} if template else _POINT_FIELDS
    _require(_fields(row, allowed, required), "Expected explicit native point fields")
    for key in ("pointId", "name", "segment", "address", "dataType", "displayName", "accessMode"):
        _require(key not in row or _text(row[key]), "Expected a typed point " + key)
    _require("length" not in row or type(row["length"]) is int, "Point length must be an integer")
    _require("description" not in row or isinstance(row["description"], str),
             "Point description must be a string")
    if "fields" in row:
        fields = row["fields"]
        _require(_fields(fields, {"bit_start"}) and
                 ("bit_start" not in fields or type(fields["bit_start"]) is int),
                 "Point fields accept only an integer bit_start")
    for key, flag, period in (("sampling", "enabled", "periodMilliseconds"),
                               ("reporting", "change", "cycleSeconds")):
        if key in row:
            value = row[key]
            _require(_fields(value, {flag, period}) and (flag not in value or type(value[flag]) is bool)
                     and (period not in value or type(value[period]) is int),
                     "Point " + key + " accepts only native flag and period fields")


def _copy_points(snapshot, previous, op):
    """Reuse scalar point layouts, without cloning connections, scripts or write access."""
    from project_references import point_access
    devices = {doc["deviceId"]: doc for path, doc in snapshot.documents.items() if path.parent == snapshot.devices}
    drivers = {key: device.get("driverId") for key, device in devices.items()}
    drivers.update({item["deviceId"]: item["driverId"] for item in previous
                    if item["kind"] == "device.create" and "deviceId" in item})
    source, target = op.get("sourceDeviceId"), op["deviceId"]
    _require(_text(source) and source in devices and drivers.get(source) in ("local_hmi", "modbus_tcp")
             and drivers[source] == drivers.get(target), "Use the same supported source and target driver")
    points = {}
    for item in devices[source].get("points", []):
        key = item.get("pointId")
        _require(_text(key) and key not in points, "Ambiguous source point")
        points[key] = item
    rows, result = op.get("points"), []
    _require(isinstance(rows, list) and 1 <= len(rows) <= 1000, "Use explicit point mappings")
    for mapping in rows:
        required = {"sourceId", "pointId", "name", "address"}
        _require(_fields(mapping, required | {"displayName"}, required) and all(map(_text, mapping.values()))
                 and mapping["sourceId"] in points, "Specify an exact source and a new ID, name and address")
        src = points[mapping["sourceId"]]
        fields = src.get("fields", {})
        _require(isinstance(fields, dict) and src.get("length") == 1 and point_access(src) in ("read", "readWrite")
                 and not fields.get("lua_str") and fields.get("enable_lua") in (None, False, "0")
                 and src.get("enabled", True) is True, "Copy direct readable scalar points only")
        bit = fields.get("bit_start", src.get("bitStart", -1))
        _require(type(bit) is int and src.get("bitStart", bit) == bit, "Inconsistent bit selection")
        new = {k:v for k,v in mapping.items() if k != "sourceId"}
        new.update(segment=src["segment"], dataType=src["dataType"], length=1, accessMode="read",
                   fields=dict(bit_start=bit))
        result.append(new)
    return dict(deviceId=target, points=result, createMembers=op.get("createMembers", False))


def _native_operations(snapshot, operations):
    try:
        layers = workflow_plan.levels(operations)
    except ValueError as error:
        raise io.TaskError("invalid_device_operation", str(error)) from error
    by_id = {operation["id"]: operation for operation in operations}
    result = []
    for task_id in (item for layer in layers for item in layer):
        row = by_id[task_id]
        kind = row.get("op")
        _require(isinstance(kind, str) and kind in DEVICE_OPS, "Unsupported device workflow operation")
        _require(row.keys() <= _FIELDS[kind] | {"id", "op", "dependsOn"},
                 "Unexpected field in " + kind)
        op = {key: value for key, value in row.items() if key in _FIELDS[kind]}
        _require((kind == "device.create" and "deviceId" not in op) or _text(op.get("deviceId")),
                 "Specify an exact device ID")
        if kind == "points.copy":
            op = _copy_points(snapshot, result, op)
            kind = "points.add"
        if kind == "device.create":
            _require(all(_text(op.get(key)) for key in ("driverId", "model", "interface")),
                     "Specify driverId, model and interface")
            _require(op.get("enabled", False) is False, "New workflow devices must be disabled")
            for key in ("deviceCode", "displayName", "draftMode"):
                _require(key not in op or _text(op[key]), "Invalid " + key)
            if "location" in op:
                location = op["location"]
                keys = {"locationId", "locationCode", "displayName"}
                _require(_fields(location, keys, keys) and all(map(_text, location.values())),
                         "Expected explicit locationId, locationCode and displayName")
            if "values" in op:
                _require(_fields(op["values"], {"connection"}) and
                         _fields(op["values"].get("connection", {}), _CONNECTION_FIELDS),
                         "Device overrides accept a typed connection object")
        elif kind == "points.add":
            _require(("points" in op) != ("range" in op), "Specify explicit points or a range")
            _require(type(op.get("createMembers", False)) is bool, "createMembers must be boolean")
            if "points" in op:
                points = op["points"]
                _require(isinstance(points, list) and 1 <= len(points) <= 1000, "Use 1..1000 explicit points")
                for point in points:
                    _point(point)
            else:
                row = op["range"]
                required = {"startAddress", "step", "count", "template"}
                _require(_fields(row, required | {"namePrefix", "displayPrefix"}, required) and
                         type(row["step"]) is int and type(row["count"]) is int and
                         1 <= row["count"] <= 1000 and row["step"] >= 1 and
                         all(key not in row or _text(row[key]) for key in
                             ("startAddress", "namePrefix", "displayPrefix")),
                         "Expected explicit decimal start, positive step, count and point template")
                _point(row["template"], template=True)
        else:
            names = {"deviceCode", "displayName"} if kind == "device.update" else {"name", "displayName"}
            patch = op.get("patch")
            _require(_fields(patch, names) and patch and all(map(_text, patch.values())),
                     "Only explicit name fields can be updated")
            if kind == "points.update":
                ids = op.get("pointIds")
                _require(isinstance(ids, list) and ids and all(map(_text, ids)),
                         "Rename points by exact point IDs")
        result.append(dict(kind=kind, **op))
    return result


def _capture(snapshot):
    root, _, pages, devices = snapshot.inventory
    return [dict(path=path.relative_to(root).as_posix(), sha256=digest)
            for path, digest in sorted(snapshot.hashes.items(), key=lambda item: item[0].as_posix())
            if path in (snapshot.manifest, root / "simulation.json") or
            path.is_relative_to(pages) or path.parent == devices]


def _exact_targets(snapshot, operations):
    """Lua lookup folds ASCII case. Workflow callers pin the exact stored ID."""
    devices = {doc.get("deviceId"): {p.get("pointId") for p in doc.get("points", [])}
               for path, doc in snapshot.documents.items() if path.parent == snapshot.devices}
    for op in operations:
        device_id = op.get("deviceId")
        if op["kind"] == "device.create":
            if device_id is not None:
                devices.setdefault(device_id, set())
            continue
        if device_id not in devices:
            raise io.TaskError("missing_device", "Specify a device by exact stored or declared ID")
        points = devices[device_id]
        if op["kind"] == "points.add":
            points.update(row["pointId"] for row in op.get("points", []) if "pointId" in row)
        elif op["kind"] == "points.update" and not set(op["pointIds"]) <= points:
            raise io.TaskError("missing_point", "Specify points by exact stored or declared IDs")


def _labels(rows, field):
    return Counter(row[field].casefold() for row in rows
                   if isinstance(row.get(field), str) and row[field].strip())


def _new_collision(before, after):
    return any(count > 1 and count > before[label] for label, count in after.items())


def _review(path, root, detail):
    raise io.TaskError("device_rename_requires_review",
                       detail + " in " + path.relative_to(root).as_posix())


def _names(before, after, base, fields, aliases, ignored):
    def get(row, parts):
        for field in parts:
            row = row.get(field) if isinstance(row, dict) else None
        return row
    pairs = [(get(before, parts), get(after, parts)) for parts in fields]
    if any(old != new for old, new in pairs):
        ignored.update(base + parts for parts in fields)
        for old, new in pairs:
            if old != new:
                aliases.update(name.casefold() for name in (old, new) if isinstance(name, str) and name.strip())


def _lua_names(text, pattern, stable_ids, path, root):
    # Reuse the lexical reader. Unresolved PLC calls, host aliases and
    # escaped literals leave the possible name target indeterminate.
    for _, kind, target, _, anchor in _links(text):
        if kind in ("host", "syntax", "action") or (kind == "point" and target is None) or (
                kind == "address" and (target is None or not all(target))):
            _review(path, root, "Review unresolved Lua device/point references")
        if kind == "point" and anchor and target in stable_ids["pointId"]:
            literal, _ = anchor
            text = text[:literal.start] + " " * (literal.end - literal.start) + text[literal.end:]
    for token in _tokens(text) or []:
        if pattern.search(token.text.casefold()) or ("\\" in token.text and token.text.startswith(("'", '"'))):
            _review(path, root, "Review a possible Lua name reference")


def _scan_names(value, location, ignored, pattern, aliases, stable_ids, path, root):
    if location in ignored:
        return
    if isinstance(value, dict):
        for key, child in value.items():
            if key.casefold() in aliases:
                _review(path, root, "Review a possible name reference in a JSON key")
            _scan_names(child, location + (key,), ignored, pattern, aliases, stable_ids, path, root)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _scan_names(child, location + (index,), ignored, pattern, aliases, stable_ids, path, root)
    elif isinstance(value, str) and value and location:
        field = location[-1]
        if isinstance(field, str) and field.endswith("ScriptBase64"):
            try:
                value = base64.b64decode(value, validate=True).decode("utf-8-sig")
            except (ValueError, UnicodeError):
                _review(path, root, "Review an unreadable embedded Lua script")
            _lua_names(value, pattern, stable_ids, path, root)
        elif field in _SCRIPT_FIELDS:
            _lua_names(value, pattern, stable_ids, path, root)
        elif value not in stable_ids.get(_ID_FIELDS.get(field), ()) and pattern.search(value.casefold()):
            _review(path, root, "Review a possible name reference")


def _verify_names(snapshot, after):
    aliases, ignored = set(), {}
    before_devices, after_devices = [], []
    for path, doc in snapshot.documents.items():
        if path.parent != snapshot.devices:
            continue
        updated = after.get(path, doc)
        before_devices.append(doc)
        after_devices.append(updated)
        if path not in after:
            continue
        paths = ignored.setdefault(path, set())
        _names(doc, updated, (), _DEVICE_NAMES, aliases, paths)
        for field, label_fields in (("points", _POINT_NAMES), ("members", _ITEM_NAMES)):
            for index, (old, new) in enumerate(zip(doc.get(field, []), updated.get(field, []))):
                _names(old, new, (field, index), label_fields, aliases, paths)
            if _new_collision(_labels(doc.get(field, []), "name"), _labels(updated.get(field, []), "name")):
                _review(path, snapshot.root, "Review duplicate " + field + " names")
    after_devices.extend(doc for path, doc in after.items() if path not in snapshot.documents)
    if _new_collision(_labels(before_devices, "deviceCode"), _labels(after_devices, "deviceCode")):
        _review(snapshot.manifest, snapshot.root, "Review duplicate device codes")
    if not aliases:
        return
    stable_ids = dict(deviceId={device.get("deviceId") for device in before_devices},
                      pointId={row.get("pointId") for device in before_devices for row in device.get("points", [])},
                      memberId={row.get("memberId") for device in before_devices for row in device.get("members", [])})
    pattern = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(name) for name in sorted(aliases)) + r")(?!\w)")
    for path, doc in snapshot.documents.items():
        if path.suffix.lower() == ".lua":
            try:
                script = doc.decode("utf-8-sig")
            except UnicodeError:
                _review(path, snapshot.root, "Review unreadable Lua")
            _lua_names(script, pattern, stable_ids, path, snapshot.root)
        else:
            _scan_names(doc, (), ignored.get(path, set()), pattern, aliases, stable_ids, path, snapshot.root)


def _assertions(snapshot, after):
    """Pin readable JSON facts; byte digests cover full point tables."""
    checks = []
    for path, doc in after.items():
        old = snapshot.documents.get(path, {})
        relative = path.relative_to(snapshot.root).as_posix()
        def check(parts, value):
            checks.append(dict(kind="json", path=relative, pathComponents=list(parts), equals=value))
        check(("deviceId",), doc["deviceId"])
        if not old:
            check(("enabled",), False)
        for (key,) in _DEVICE_NAMES:
            if key in doc and doc[key] != old.get(key):
                check((key,), doc[key])
        previous = old.get("points", [])
        points = doc.get("points", [])
        for index in range(min(len(previous), len(points))):
            for (key,) in _ITEM_NAMES:
                if points[index].get(key) != previous[index].get(key):
                    check(("points", index, key), points[index][key])
        if len(points) > len(previous):
            for index in sorted({len(previous), len(points) - 1}):
                for key in ("pointId", "name", "segment", "address", "dataType"):
                    check(("points", index, key), points[index][key])
    workflow_checks.validate([dict(id="device-plan", checks=checks)])
    return checks


def _plan_files(snapshot, operations):
    if any(op.get("op") == "device.customLua.create" for op in operations):
        from custom_lua_device import create_disabled
        _require(len(operations) == 1, "Create one custom_lua device and its points in a separate round")
        doc = create_disabled(snapshot, operations[0])
        path = snapshot.devices / (doc["deviceId"] + ".json")
        _require(path not in snapshot.hashes and not path.exists(), "Device file already exists")
        return [dict(path=path.relative_to(snapshot.root).as_posix(), operation="create",
                     expectedSha256=None, bom=False,
                     content=json.dumps(doc, ensure_ascii=False, sort_keys=True, indent=2) + "\n")]
    native = _native_operations(snapshot, operations)
    _exact_targets(snapshot, native)
    captured = _capture(snapshot)
    spec = dict(expectedProjectSha256=io.sha(json.dumps(captured, sort_keys=True, separators=(",", ":")).encode()),
                operations=native)
    result, _, request = device_task_io.compute(SimpleNamespace(project=snapshot.manifest, lua=None), io, spec)
    if captured != request["fileHashes"]:
        raise io.TaskError("stale_project", "Device inputs differ from the workflow snapshot")
    return result["files"]


def _compute(snapshot, operations):
    planned = _plan_files(snapshot, operations)
    snapshot.verify(snapshot.hashes)
    files, outputs, documents = [], {}, {}
    for entry in planned:
        name = entry["path"]
        path = snapshot.root / name
        if (entry["operation"] not in ("create", "update") or path.parent != snapshot.devices or
                path.suffix.lower() != ".json" or path.relative_to(snapshot.root).as_posix() != name or
                snapshot.hashes.get(path) != entry["expectedSha256"]):
            raise io.TaskError("invalid_device_plan", "Expected only guarded native device files")
        new = (b"\xef\xbb\xbf" if entry["bom"] else b"") + entry["content"].encode("utf-8")
        doc = io.strict_json(new)
        if entry["operation"] == "create" and (doc.get("enabled") is not False or doc.get("featureFlags") != 0):
            raise io.TaskError("invalid_device_plan", "New workflow devices must remain disabled")
        documents[path] = doc
        outputs[name] = new
        files.append(dict(path=name, expectedSha256=entry["expectedSha256"],
                          changes=[dict(op="devicePlan", expectedAfterSha256=io.sha(new))]))
    _verify_names(snapshot, documents)
    files[0]["changes"][0].update(operations=deepcopy(operations), sourceRevision=snapshot.revision)
    return files, outputs, documents


def compile_devices(snapshot, catalog, operations):
    """Make file-round entries without embedding device JSON or source secrets."""
    files, _, documents = _compute(snapshot, operations)
    return dict(files=files, checks=_assertions(snapshot, documents))


def verify_device_plan(snapshot, files):
    """Rebuild the full device write set from a pinned snapshot and typed operations."""
    message = "Device-plan files must match the recomputed typed operation round"
    try:
        ordered = sorted(files, key=lambda file: file["path"])
        anchor = ordered[0]["changes"][0]
        operations = anchor["operations"]
        revision = anchor["sourceRevision"]
    except (TypeError, KeyError, IndexError) as error:
        raise io.TaskError("device_plan_changed", message) from error
    if revision != snapshot.revision:
        raise io.TaskError("stale_project", "The device-plan project revision changed")
    expected, outputs, _ = _compute(snapshot, operations)
    if ordered != expected:
        raise io.TaskError("device_plan_changed", message)
    return outputs
