"""Compile one saved point into a native scalar display binding."""

from copy import deepcopy
import json
import re

import hmi_tasks as io
from hmi import (RUNTIME_INTEGER_TYPE_BITS, device_capability, device_enable_state_error,
                 effective_device_enabled, generic_modbus_tcp_address_error, integral_numeric_value,
                 is_metadata_driver_reference, resolve_generic_modbus_tcp_address_base)
from json_delta import ABSENT_OLD_VALUE, _typed_equal
from project_bindings import _read_device, default_properties
from project_focus import _address, _identity
from project_references import _key, point_access
import workflow_checks


_WIDGETS = {"label", "lcd", "bit_lamp", "word_lamp", "pro_h", "pro_v"}
_NUMERIC_TYPES = RUNTIME_INTEGER_TYPE_BITS.keys() | {"REAL32", "REAL64"}
_POINT_IDS = ("pointId", "point_id", "variableId")
_ADDRESS_FIELDS = ("deviceId", "segment", "address", "type", "length", "bitStart")
_PROPERTIES = ("propertyName", "targetProperty", "bindingProperty")
_WRITE_FIELDS = ("writeDevice", "bitWriteDevice", "multiBitWriteDevice")
_READ_FIELDS = set(_ADDRESS_FIELDS + _POINT_IDS + _PROPERTIES + ("enabled",))
_SOURCE_FIELDS = set(_ADDRESS_FIELDS + _POINT_IDS + ("editableSegment",))
_DIRECT_READ_MODES = {"0", "6", "read", "readonly", "readwrite", "read/write"}


def _fail(code, message):
    raise io.TaskError(code, message)


def _map(node, key):
    value = node.get(key, {})
    if not isinstance(value, dict):
        _fail("binding_conflict", "Expected a native binding object")
    return value


def _coordinate(segment, address):
    pattern = r"([0-9]{1,7})\.([0-9]{1,2})" if segment.endswith("_bit") else r"([0-9]{1,7})"
    match = re.fullmatch(pattern, address)
    return tuple(int(part) for part in match.groups()) if match else ()


def _span(dtype):
    if dtype == "REAL64":
        return 4
    if dtype == "REAL32":
        return 2
    return max(1, RUNTIME_INTEGER_TYPE_BITS.get(dtype, 0) // 16)


def _validate_local(segment, address, dtype, bit_start):
    coordinate = _coordinate(segment, address)
    if segment in ("lb", "lw_bit", "rw_bit"):
        valid = (dtype == "BOOL" and bit_start == -1 and coordinate
                 and (coordinate[0] <= 1048575 if segment == "lb"
                      else coordinate[0] <= 524287 and coordinate[1] <= 15))
    else:
        valid = segment in ("lw", "rw") and coordinate and coordinate[0] + _span(dtype) <= 524288
    if not valid:
        _fail("invalid_binding_address", "Invalid scalar Local HMI segment, address or type")


def _validate_modbus(device, segment, address, dtype, bit_start):
    extension = _map(_map(device, "driverProperties"), "extProperties")
    model = extension.get("model")
    connection = _map(device, "connection")
    driver = _map(device, "driver")
    host = connection.get("ipAddress", connection.get("host"))
    port = connection.get("port")
    if (_key(device.get("driverId")) != "modbus_tcp" or _key(model) != "modbus tcp"
            or _map(device, "interface").get("mode") != 2):
        _fail("unsupported_binding_address", "The external driver has no validated scalar read address format")
    if (not isinstance(host, str) or not host.strip() or type(port) is not int or not 1 <= port <= 65535
            or extension.get("tcp_ip", host) != host
            or integral_numeric_value(extension.get("tcp_port", port)) != port):
        _fail("point_unreadable", "The selected device has incomplete or conflicting connection settings")

    capability = device_capability("modbus_tcp", model, "Ethernet")
    if (not capability or not capability["interfaceKnown"]
            or is_metadata_driver_reference(driver.get("file"), capability["entry"])):
        _fail("unsupported_binding_address", "The selected Modbus TCP profile is not available")
    row = next((row for row in capability["segments"] if _key(row[1]) == segment and "r" in row[6]), None)
    base, error = resolve_generic_modbus_tcp_address_base(extension, capability)
    if (row is None or error or generic_modbus_tcp_address_error(address, row, base)
            or (row[2] == "bit" and (dtype != "BOOL" or bit_start != -1))):
        _fail("invalid_binding_address", "Invalid scalar Modbus TCP segment, address or type")
    start = int(address) - (int(row[3]) if base == 1 else 0)
    if start + _span(dtype) > 65536:
        _fail("invalid_binding_address", "The scalar Modbus TCP read crosses the address range")


def _point_binding(snapshot, catalog, ref):
    match = catalog.resolve(ref)
    path = snapshot.root / match["path"]
    device = snapshot.documents[path]
    point = workflow_checks._lookup(device, match["base"])
    fields = _map(point, "fields")
    owner = ref["deviceId"]
    if (not effective_device_enabled(device) or device_enable_state_error(device)
            or point.get("enabled", True) is not True or fields.get("enable_lua") not in (None, 0, "0", False)
            or point_access(point) not in ("read", "readWrite")
            or "".join(_key(fields.get("read_write_type", point.get("accessMode"))).split()) not in _DIRECT_READ_MODES):
        _fail("point_unreadable", "The point must allow an enabled direct read")
    if len(catalog.graph.lookup.get(("point", "", _key(ref["id"])), ())) != 1:
        _fail("ambiguous_binding_point", "The point ID is shared by multiple devices")

    segment, address, dtype = (point.get(field) for field in ("segment", "address", "dataType"))
    if not all(isinstance(value, str) and value and value == value.strip() and "|" not in value
               for value in (segment, address, dtype, owner)):
        _fail("invalid_binding_address", "Expected complete native scalar address fields")
    length = point.get("length")
    bit_start = integral_numeric_value(fields.get("bit_start", -1))
    dtype = dtype.upper()
    if (type(length) is not int or length != 1 or dtype not in _NUMERIC_TYPES | {"BOOL"}
            or (bit_start != -1 and (bit_start is None or not 0 <= bit_start < RUNTIME_INTEGER_TYPE_BITS.get(dtype, 0)))
            or ("data_len" in fields and integral_numeric_value(fields["data_len"]) != length)
            or ("bitStart" in point and integral_numeric_value(point["bitStart"]) != bit_start)):
        _fail("invalid_binding_layout", "The point needs a supported scalar type, length and bit layout")

    if owner == "0":
        if path.name.casefold() != "local_hmi.json":
            _fail("invalid_binding_address", "Local HMI points must come from the native local device")
        _validate_local(segment.casefold(), address, dtype, bit_start)
    else:
        _validate_modbus(device, segment.casefold(), address, dtype, bit_start)

    reference = dict(deviceId=owner, segment=segment, address=address)
    coordinate = _coordinate(segment.casefold(), address)
    if sum(isinstance(row, dict) and _key(row.get("segment")) == segment.casefold()
           and isinstance(row.get("address"), str)
           and _coordinate(segment.casefold(), row["address"].strip()) == coordinate
           for row in device["points"]) != 1 or len(catalog.graph.lookup.get(("address", *_address(reference)), ())) != 1:
        _fail("ambiguous_binding_point", "More than one point identifies this device address")
    return dict(enabled=True, deviceId=owner, segment=segment, address=address,
                type=dtype, length=length, bitStart=bit_start)


def _check_existing_binding(read, mirror, source, property_name, catalog):
    existing = (read, mirror, source)
    if any(set(row) - _READ_FIELDS for row in (read, mirror)) or set(source) - _SOURCE_FIELDS:
        _fail("binding_conflict", "This widget has a read source that requires its native editor")
    if any(row.get(key, "") not in ("", property_name) for row in (read, mirror) for key in _PROPERTIES):
        _fail("binding_conflict", "This widget has a custom read binding property")
    for field in _ADDRESS_FIELDS + ("enabled",):
        values = [row[field] for row in existing if field in row and row[field] != ""]
        if any(not _typed_equal(values[0], value) for value in values[1:]):
            _fail("binding_conflict", "The widget has conflicting read binding fields")
    identifiers = [row[key] for row in existing for key in _POINT_IDS if key in row]
    if any(not isinstance(value, str) for value in identifiers):
        _fail("binding_conflict", "The widget has invalid read binding point references")
    identifiers = {_key(value) for value in identifiers if value}
    if len(identifiers) > 1:
        _fail("binding_conflict", "The widget has conflicting read binding point references")
    if identifiers:
        nodes = catalog.graph.lookup.get(("point", "", next(iter(identifiers))), ())
        before = _read_device(read, source)
        if len(nodes) != 1 or _address(nodes[0]) != _address(before):
            _fail("binding_conflict", "The read binding point and address disagree")


def _binding_fields(props, property_name, new, point_ref, catalog):
    read = _map(props, "readDevice")
    config = _map(props, "dataBindingConfig")
    if (props.get("writeEnabled", False) is not False or props.get("readOnly", True) is not True
            or any(_map(node, field).get("enabled", False) is not False
                   for node in (props, config) for field in _WRITE_FIELDS)
            or any(config.get(field) for field in ("expressionEnabled", "readExpression", "deviceValueSource"))
            or props.get("readExpression")):
        _fail("unsafe_binding_target", "The widget has write behavior or a configured read expression")
    interactions = _map(props, "interactions")
    events = interactions.get("events", [])
    if (not isinstance(events, list)
            or (interactions.get("enabled", True) is not False and any(
                not isinstance(event, dict) or (event.get("enabled", True) is not False and event.get("steps"))
                for event in events))):
        _fail("unsafe_binding_target", "The widget has configured interaction steps")

    source = _map(config, "source")
    mirror = _map(config, "readDevice")
    if any(type(row["enabled"]) is not bool for row in (read, mirror) if "enabled" in row):
        _fail("binding_conflict", "Expected a boolean read binding enable field")
    _check_existing_binding(read, mirror, source, property_name, catalog)

    def update_ids(row):
        return {key: point_ref["id"] for key in _POINT_IDS if key in row}

    after = dict(readDevice={**read, **new, **update_ids(read)})
    if config:
        after["dataBindingConfig"] = {
            **config,
            "readDevice": {**mirror, **after["readDevice"], **update_ids(mirror)},
            "source": {**source, **{key: new[key] for key in _ADDRESS_FIELDS if key in source
                                    or key in ("type", "length", "bitStart")}, **update_ids(source)},
        }
    return after


def binding_updates(snapshot, catalog, change):
    """Resolve the fixed native paths and readback assertions for one bindRead edit."""
    if (not workflow_checks._keys(change, ("op", "target", "point")) or change["op"] != "bindRead"
            or not all(workflow_checks._ref(change[role]) and change[role]["kind"] == kind
                       for role, kind in (("target", "widget"), ("point", "point")))):
        _fail("invalid_operation", "Use bindRead with one scoped widget and one scoped point")
    ref, point_ref = change["target"], change["point"]
    match = catalog.resolve(ref)
    relative = match["path"]
    path = snapshot.root / relative
    page = snapshot.documents[path]
    widget = workflow_checks._lookup(page, match["base"])
    kind = widget.get("widgetType")
    if not isinstance(kind, str) or kind not in _WIDGETS or default_properties().get(kind) != "value":
        _fail("unsupported_binding_target", "The widget does not support the scalar display binding operation")
    bindings = page.get("bindings", [])
    if not isinstance(bindings, list) or any(
            not isinstance(row, dict) or _key(row.get("controlId")) == _key(ref["id"]) for row in bindings):
        _fail("binding_conflict", "The widget has an explicit page binding")
    identity = _identity(ref)
    edges = (catalog.graph.edges[index] for index in catalog.graph.neighbors.get(identity, ()))
    if any(edge["relation"] == "write" and _identity(edge["source"]) == identity and not edge.get("review")
           for edge in edges):
        _fail("unsafe_binding_target", "The widget has a configured write link")
    new = _point_binding(snapshot, catalog, point_ref)
    dtype, bit_start = new["type"], new["bitStart"]
    if ((kind == "bit_lamp" and dtype != "BOOL" and bit_start < 0)
            or (kind == "word_lamp" and dtype not in RUNTIME_INTEGER_TYPE_BITS and dtype != "BOOL")
            or (kind in ("lcd", "pro_h", "pro_v") and dtype not in _NUMERIC_TYPES)):
        _fail("incompatible_binding_point", "The point type does not match this scalar display")

    props = deepcopy(_map(widget, "props"))
    fields = _binding_fields(props, "value", new, point_ref, catalog)
    checks = []
    updates = []
    for name, value in fields.items():
        checks.append(dict(kind="widget", pageId=ref["pageId"], widgetId=ref["id"],
                           pathComponents=["props", name], equals=value))
        old = props.get(name, ABSENT_OLD_VALUE)
        if not _typed_equal(old, value):
            updates.append(dict(pathComponents=[*match["base"], "props", name], oldValue=old, newValue=value))
    if not updates:
        _fail("unchanged_operation", "The widget already reads the selected point")
    checks.append(dict(kind="link", source=dict(ref), target=dict(point_ref), relation="read"))
    return relative, updates, checks


def compile_binding(snapshot, catalog, operation):
    """Return the closed file-round operation and independent readback assertions."""
    if not workflow_checks._keys(operation, ("id", "op", "target", "point"), ("dependsOn",)):
        _fail("invalid_operation", "Expected id, op, target and point with optional dependsOn")
    change = {key: deepcopy(operation[key]) for key in ("op", "target", "point")}
    relative, _, checks = binding_updates(snapshot, catalog, change)
    try:
        workflow_checks.validate([dict(id=operation["id"], checks=checks)])
    except ValueError:
        _fail("invalid_operation", "The read binding acceptance checks are invalid")
    return dict(files=[dict(path=relative, expectedSha256=snapshot.hashes[snapshot.root / relative],
                            changes=[change])], checks=checks)


def render_bindings(snapshot, catalog, name, changes, raw):
    """Patch only guarded native binding members and preserve the rest of the page bytes."""
    from file_round import _value_start

    path = snapshot.root / name
    if path not in snapshot.hashes or io.sha(raw) != snapshot.hashes[path]:
        _fail("stale_binding_source", "The native page changed since the read binding was resolved")
    if not isinstance(changes, list) or not 1 <= len(changes) <= 256:
        _fail("invalid_operation", "Expected 1..256 read bindings")
    document = deepcopy(snapshot.documents[path])
    source = raw.decode("utf-8-sig")
    spans, seen = [], set()
    for change in changes:
        relative, updates, _ = binding_updates(snapshot, catalog, change)
        binding_key = _identity(change["target"])
        if relative != name or binding_key in seen:
            _fail("binding_conflict", "Each read binding must target a distinct widget on this page")
        seen.add(binding_key)
        for update in updates:
            parts, value = update["pathComponents"], update["newValue"]
            parent = workflow_checks._lookup(document, parts[:-1])
            encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
            if parts[-1] in parent:
                start, end = _value_start(source, tuple(parts))
            else:
                start = end = _value_start(source, tuple(parts[:-1]))[0] + 1
                encoded = json.dumps(parts[-1]) + ": " + encoded + ("," if parent else "")
            spans.append((start, end, encoded))
            parent[parts[-1]] = value
    for start, end, encoded in sorted(spans, reverse=True):
        source = source[:start] + encoded + source[end:]
    rendered = source.encode("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8")
    if not _typed_equal(document, io.strict_json(rendered)):
        _fail("binding_conflict", "The rendered page does not match the expected native read fields")
    return rendered
