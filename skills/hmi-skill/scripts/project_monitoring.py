"""Read-only .tnp checks shared by offline check and staged file edits."""
import math
import posixpath

from project_references import point_access


def _object(value):
    return value if isinstance(value, dict) else {}


def _rows(section, key, path, errors):
    rows = _object(section).get(key)
    if isinstance(rows, list):  # hmi.check already diagnoses malformed root sections.
        for index, row in enumerate(rows):
            where = f"{path}.{key}[{index}]"
            if isinstance(row, dict):
                yield row, where
            else:
                errors.append(f"{where}: expected an object")


def _text(row, key, where, errors):
    value = row.get(key)
    if key == "eventTypeId" and type(value) is int:
        return str(value)  # Built-in type IDs may be numeric.
    if isinstance(value, str) and value.strip():
        return value.strip()
    errors.append(f"{where}.{key}: missing or empty string")
    return ""


def _unique(row, key, where, used, errors):
    value = _text(row, key, where, errors).casefold()
    if value and value in used:
        errors.append(f"{where}.{key}: duplicate ID {value}")
    used.add(value)


def _enabled(row, where, errors, default=True):
    value = row.get("enabled", default)
    if type(value) is not bool:
        errors.append(f"{where}.enabled: expected a boolean")
    return value is True


def _integer(row, key, where, lower, upper, errors):
    value = row.get(key)
    if type(value) is not int or not lower <= value <= upper:
        errors.append(f"{where}.{key}: expected an integer in {lower}..{upper}")
        return None
    return value


def _point(row, where, points, active, errors):
    pair = tuple(_text(row, field, where, errors).casefold() for field in ("deviceId", "pointId"))
    if all(pair):
        if pair not in points:
            errors.append(f"{where}.pointId: no such point on this device ({pair[0]}/{pair[1]})")
        elif active and point_access(points[pair]) == "write":
            errors.append(f"{where}.pointId: cannot use a write-only point for feedback ({pair[0]}/{pair[1]})")
    return pair


def _history_sources(manifest, local):
    """Map exact dc_data.var_id keys to known local sources, without opening a database."""
    history = _object(manifest.get("history"))
    if not history.get("groups") or _object(local).get("deviceId") not in ("0", "local_hmi"):
        return {}
    site = _object(_object(manifest.get("settings")).get("site"))
    points = {}
    for point, _ in _rows(local, "points", "", []):
        key = _text(point, "pointId", "", []).casefold()
        segment = _text(point, "segment", "", []).upper()
        parts = _text(point, "address", "", []).split(".")
        if segment not in ("LW", "RW", "LB", "LW_BIT", "RW_BIT") or not all(
                part.isascii() and part.isdecimal() for part in parts):
            continue
        address = ".".join(part.lstrip("0") or "0" for part in parts)
        points[key] = None if key in points else f"{segment}/{address}"
    sources = {}
    for group, _ in _rows(history, "groups", "", []):
        if group.get("enabled", True) is not True or group.get("sampleMode", "periodic") != "periodic":
            continue
        directory = site.get("data_save_directory", _object(group.get("storage")).get("directory"))
        if not isinstance(directory, str) or not directory.strip():
            continue
        directory = posixpath.normpath(directory.strip().replace("\\", "/"))
        for row, _ in _rows(group, "points", "", []):
            if row.get("enabled", True) is not True or row.get("deviceId") != "0":
                continue
            # Runtime resolves a point case-insensitively, but stores the task's exact ID.
            point_id = _text(row, "pointId", "", [])
            source = points.get(point_id.casefold())
            if point_id and source:
                sources[point_id] = (directory, source)
    return sources


def history_source_warnings(before, old_local, after, local):
    """Only warn on a proven source change. Whether old rows exist is a runtime fact."""
    if not isinstance(before, dict) or before.get("projectId") != after.get("projectId"):
        return []
    old = _history_sources(before, old_local)
    new = _history_sources(after, local)
    return [
        f"history_source_changed: Local HMI pointId={key!r} {old[key][1]} -> {new[key][1]}. "
        "If earlier rows are retained, history queries and CSV show them at the current address. "
        "For a different measurement use a new pointId and update references."
        for key in sorted(old.keys() & new.keys())
        if old[key][0] == new[key][0] and old[key][1] != new[key][1]
    ]


def copy_history_warnings(receipt, report):
    warnings = [w for w in report.get("warnings", [])
                if isinstance(w, str) and w.startswith("history_source_changed:")]
    if warnings:
        receipt.setdefault("warnings", []).extend(warnings)


def _history(history, points, errors):
    # SourceProjectDataDocument uses one point identity set across all groups.
    names, selected = set(), set()
    for group, path in _rows(history, "groups", "history", errors):
        _unique(group, "groupId", path, names, errors)
        _text(group, "name", path, errors)
        enabled = _enabled(group, path, errors)
        mode = group.get("sampleMode", "periodic")
        if mode not in ("periodic", "change", "periodicAndChange", "triggered"):
            errors.append(f"{path}.sampleMode: unknown history mode")
        elif enabled and mode != "periodic":
            errors.append(f"{path}.sampleMode: runtime supports periodic only. Disable this group or select periodic")
        if "samplePeriodMs" in group:
            _integer(group, "samplePeriodMs", path, 100, 86400000, errors)
        storage = group.get("storage", {})
        if not isinstance(storage, dict):
            errors.append(f"{path}.storage: expected an object")
        elif "retentionDays" in storage:
            _integer(storage, "retentionDays", path + ".storage", 1, 3650, errors)
        if not isinstance(group.get("points"), list):
            errors.append(f"{path}.points: expected an array")
        for row, location in _rows(group, "points", path, errors):
            active = _enabled(row, location, errors) and enabled
            pair = _point(row, location, points, active, errors)
            if pair in selected:
                errors.append(f"{location}.pointId: duplicate history point across groups ({pair[0]}/{pair[1]})")
            selected.add(pair)
            if active and pair in points and pair[0] != "0":
                errors.append(f"{location}.deviceId: runtime history requires a Local HMI point or a disabled task")
            band = row.get("deadband", 0)
            if type(band) not in (int, float) or band < 0:
                errors.append(f"{location}.deadband: expected a nonnegative number")


def _address(row, path, errors, check_bits):
    for key in ("deviceId", "segment", "address", "dataType"):
        _text(row, key, path, errors)
    length = _integer(row, "length", path, 1, 2147483647, errors)
    if "bitStart" in row:
        check_bits(row.get("dataType"), length, row["bitStart"], path, errors, require_json_integer=True)


def _trigger(trigger, where, errors, check_bits):
    op = _text(trigger, "operator", where, errors)
    if not op or op.lower() in ("on", "off", "rising", "falling"):
        return
    # Accept the designer's ComparisonOperator aliases as well as native symbols.
    equality = op in ("==", "!=", "equals", "eq", "notEquals", "ne")
    if not equality and op not in (">", ">=", "<", "<=", "greaterThan", "greater", "gt",
                                   "greaterOrEqual", "ge", "lessThan", "less", "lt", "lessOrEqual", "le"):
        errors.append(f"{where}.operator: unknown comparison")
        return
    mode = trigger.get("valueMode", "fixed")
    if isinstance(mode, str) and mode.strip().casefold() == "dynamic_address":
        _address(_object(trigger.get("source")), where + ".source", errors, check_bits)
    else:
        value = trigger.get("value")
        if not isinstance(value, (str, int, float)):
            errors.append(f"{where}.value: missing comparison value")
        elif not equality:
            try:
                valid = type(value) is not bool and math.isfinite(float(value))
            except (ValueError, OverflowError):
                valid = False
            if not valid:
                errors.append(f"{where}.value: expected a finite numeric threshold")


def _events(events, points, errors, check_bits):
    types, runtime_ids, subtypes, ids = set(), set(), set(), set()
    for row, path in _rows(events, "customEventTypes", "events", errors):
        _unique(row, "eventTypeId", path, types, errors)
        if "runtimeId" in row:
            runtime_id = _integer(row, "runtimeId", path, 16, 50, errors)
            if runtime_id is not None and runtime_id in runtime_ids:
                errors.append(f"{path}.runtimeId: duplicate runtime event type ID")
            runtime_ids.add(runtime_id)
    for row, path in _rows(events, "customSubEventTypes", "events", errors):
        _unique(row, "subEventTypeId", path, subtypes, errors)
        _text(row, "eventTypeId", path, errors)
        if "severity" in row:
            _integer(row, "severity", path, 0, 5, errors)
    for event, path in _rows(events, "events", "events", errors):
        _unique(event, "eventId", path, ids, errors)
        for key in ("name", "eventTypeId", "subEventTypeId"):
            _text(event, key, path, errors)
        active = _enabled(event, path, errors)
        source = _object(event.get("source"))
        if source.get("sourceKind") == "point":
            _point(source, path + ".source", points, active, errors)
        elif source.get("sourceKind") == "directAddress":
            _address(source, path + ".source", errors, check_bits)
        else:
            errors.append(f"{path}.source.sourceKind: use point or directAddress")
        _trigger(_object(event.get("trigger")), path + ".trigger", errors, check_bits)
        output = _object(event.get("notification"))
        if _enabled(output, path + ".notification", errors, default=False):
            _address(output, path + ".notification", errors, check_bits)
            if output.get("writeMode", "fixed") not in ("fixed", "eventValue", "triggerValue"):
                errors.append(f"{path}.notification.writeMode: use fixed, eventValue or triggerValue")
            if "resetEnabled" in output and type(output["resetEnabled"]) is not bool:
                errors.append(f"{path}.notification.resetEnabled: expected a boolean")


def validate_monitoring(manifest, devices, errors, check_bits):
    points = {}
    for device_id, device in devices.items():
        rows = device.get("points")
        if isinstance(rows, list):
            for row in rows:
                key = _object(row).get("pointId")
                if isinstance(key, str) and key.strip():
                    points[(device_id, key.strip().casefold())] = row
    _history(manifest.get("history"), points, errors)
    _events(manifest.get("events"), points, errors, check_bits)
