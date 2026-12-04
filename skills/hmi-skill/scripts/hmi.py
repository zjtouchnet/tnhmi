"""Portable source-project helpers; only verify/preview invoke a designer CLI."""
import argparse
import base64
import binascii
import csv
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import sqlite3
import uuid

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

SKILL = Path(__file__).resolve().parents[1]
# Isolated Python (-I) omits the script directory. Resolve only packaged
# siblings, never the caller's current directory or an installed snapshot.
sys.path.insert(0, str(SKILL / "scripts"))


def strict_json_loads(text):
    def reject_constant(value):
        raise ValueError("Non-JSON numeric constant: " + value)
    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key: " + key)
            result[key] = value
        return result
    return json.loads(text, parse_constant=reject_constant, object_pairs_hook=unique_keys)


def read_json(path):
    return strict_json_loads(path.read_text(encoding="utf-8-sig"))


def device_enable_state_error(device):
    """Check saved state consistency without rewriting legacy data or defaults."""
    if "enabled" in device and type(device["enabled"]) is not bool:
        return "enabled must be a JSON boolean"
    if "featureFlags" not in device:
        return ""  # Native legacy fallback uses enabled, defaulting to true.
    flags = device["featureFlags"]
    if not (type(flags) is int or
            (type(flags) is float and math.isfinite(flags) and flags.is_integer())):
        return "featureFlags must be an integer JSON number, not a boolean/string"
    if "enabled" in device and device["enabled"] != (flags != 0):
        return ("enabled/featureFlags disagree: native loading gives featureFlags priority; "
                "save enabled=false with featureFlags=0 to disable, or enabled=true with "
                "a nonzero integer to enable. Preserve device/point IDs and point sampling")
    return ""


def validate_page_translation(value, context, errors):
    if value == "":
        return
    try:
        if not isinstance(value, str):
            raise ValueError("lang_tr must be an encoded string")
        table = strict_json_loads(base64.b64decode(value, validate=True).decode("utf-8-sig"))
        if (not isinstance(table, dict) or type(table.get("version")) is not int
                or table["version"] < 1 or not isinstance(table.get("items"), list)):
            raise ValueError("decoded table requires positive integer version and items array")
        sources = set()
        for item in table["items"]:
            if not isinstance(item, dict) or not nonempty_string(item.get("source")):
                raise ValueError("each translation item requires a nonempty string source")
            if item["source"] in sources:
                raise ValueError("duplicate translation source: " + item["source"])
            sources.add(item["source"])
            if "desc" in item and not isinstance(item["desc"], str):
                raise ValueError("translation desc must be a string")
            translations = item.get("translations")
            if not isinstance(translations, dict) or any(
                    not nonempty_string(language) or not isinstance(text, str)
                    for language, text in translations.items()):
                raise ValueError("translations must map language IDs to strings")
    except (ValueError, UnicodeError, binascii.Error, TypeError) as error:
        errors.append(context + ": invalid lang_tr: " + str(error))


def validate_page_lifecycle(value, context, errors):
    """Match native canonical Base64/UTF-8 checks, not Lua execution."""
    if not isinstance(value, dict):
        # Native QJsonValue::toObject treats absent/non-object lifecycle as an
        # empty configuration. Do not reject that historical fallback here.
        return
    for key in ("initScriptBase64", "closeScriptBase64", "userTimerScriptBase64"):
        if key not in value:
            continue
        location = context + ": lifecycle." + key
        encoded = value[key]
        if encoded is None:
            continue  # Native treats JSON null as an absent script field.
        if not isinstance(encoded, str):
            errors.append(location + " must be an encoded string")
            continue
        normalized = encoded.strip()
        if not normalized:
            continue
        try:
            decoded = base64.b64decode(normalized, validate=True)
            if base64.b64encode(decoded).decode("ascii") != normalized:
                raise ValueError("noncanonical Base64")
            decoded.decode("utf-8")
        except (ValueError, UnicodeError, binascii.Error) as error:
            errors.append(location + ": invalid Base64/UTF-8 script: " + str(error))


def warn_inactive_lifecycle(value, context, warnings):
    """Non-mutating hint: saving code does not enable its native entry point."""
    if not isinstance(value, dict):
        return
    for field, flag in (("initScriptBase64", "enable_init_script"),
                        ("closeScriptBase64", "enable_end_script"),
                        ("userTimerScriptBase64", "enable_user_timer")):
        encoded = value.get(field)
        if not isinstance(encoded, str) or value.get(flag) is True:
            continue
        try:
            source = base64.b64decode(encoded.strip(), validate=True).decode("utf-8")
        except (ValueError, UnicodeError, binascii.Error):
            continue  # Encoding errors are reported by validate_page_lifecycle.
        if source.strip():
            warnings.append(context + ": lifecycle." + field + " has code but " + flag
                            + " is not true; it will not run. This can be intentional; "
                              "enable explicitly only if the task requires it")


def parse_meta(path):
    result = {"sections": {}}
    section = "header"
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            result["sections"].setdefault(section, [])
            continue
        if section != "header":
            result["sections"].setdefault(section, []).append(next(csv.reader([raw])))
    return result


def finite_number(value):
    return not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)


def integral_numeric_value(value):
    """Existing cross-layer numeric grammar, without imposing a device-specific range."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and math.isfinite(value) and value.is_integer():
        return int(value)
    if isinstance(value, str) and re.fullmatch(r"[+-]?\d+", value.strip()):
        return int(value.strip())
    return None


def same_numeric_value(left, right):
    """Compare duplicated numeric fields across JSON layers without requiring the same JSON type."""
    left_number, right_number = integral_numeric_value(left), integral_numeric_value(right)
    return left_number is not None and right_number is not None and left_number == right_number


# Keep this exact integer-only set aligned with runtimeIntegerTypeBits,
# collectedIntegerTypeBits, and externalBindingIntegerTypeBits in tn_ai_app.
# Do not infer a width from a type-name suffix: REAL/BCD/BOOL are not runtime
# integer bit-field types.
RUNTIME_INTEGER_TYPE_BITS = {
    "INT8": 8, "UINT8": 8,
    "INT16": 16, "UINT16": 16,
    "INT32": 32, "UINT32": 32,
    "INT64": 64, "UINT64": 64,
}


def validate_integer_bitfield(data_type, length, bit_start, context, errors,
                              require_json_integer=False):
    """Validate only explicit bit-fields using the runtime's integer-width contract."""
    start = (bit_start if type(bit_start) is int else None) if require_json_integer \
        else integral_numeric_value(bit_start)
    if start is None:
        errors.append(context + ": bit_start/bitStart must be an integer value")
        return
    if start < -1:
        errors.append(context + ": bit_start/bitStart must be -1 or nonnegative")
        return
    if start == -1:
        return

    # Some legacy source objects omit their own type. Do not guess one from a
    # sibling binding/source object or from a segment name.
    if data_type is None:
        return
    if not isinstance(data_type, str) or not data_type.strip():
        errors.append(context + ": nonnegative bit start requires a typed integer address")
        return
    type_name = data_type.strip().upper()
    type_bits = RUNTIME_INTEGER_TYPE_BITS.get(type_name)
    if type_bits is None:
        errors.append(context + ": nonnegative bit start requires a runtime integer type")
        return
    if length is None:
        errors.append(context + ": bit-field length is required")
        return
    field_width = integral_numeric_value(length)
    if field_width is None or field_width < 1:
        errors.append(context + ": bit-field length must be a positive integer")
        return
    if start >= type_bits or field_width > type_bits - start:
        errors.append(context + f": bit range exceeds the {type_bits}-bit {type_name} value")


def nonempty_string(value):
    return isinstance(value, str) and bool(value.strip())


def safe_id(value):
    return (nonempty_string(value) and value.strip() not in (".", "..")
            and not any(c in value for c in "/\\")
            and not value.endswith((".", " ")))


def project_path(root, relative):
    # Reject foreign-platform absolute paths as well as native traversal.
    if not isinstance(relative, str) or not relative or ":" in relative:
        raise ValueError("Invalid relative project path")
    relative = relative.replace("\\", "/")
    target = (root / relative).resolve()
    if relative.startswith("/") or target == root or not target.is_relative_to(root):
        raise ValueError("Project path escapes the project directory: " + relative)
    return target


def resolve_manifest_argument(path):
    resolved = path.resolve(strict=True)
    if resolved.is_dir():
        preferred = resolved / "project.tnp"
        candidates = sorted(resolved.glob("*.tnp"))
        if preferred.is_file():
            return preferred
        if len(candidates) == 1:
            return candidates[0]
        raise ValueError("Project directory must contain project.tnp or exactly one .tnp file")
    return resolved


def device_capability(driver_id, model, interface_name):
    index = read_json(SKILL / "catalogs/devices/index.json")["drivers"]
    entry = next((e for e in index if e["driverId"].casefold() == driver_id.casefold()), None)
    if not entry:
        return None
    parsed = parse_meta(SKILL / "catalogs/devices" / entry["file"])
    model_rows = [r for r in parsed["sections"].get("models", []) if len(r) > 3 and r[0] == "model"]
    model_row = next((r for r in model_rows if model.casefold() in {v.casefold() for v in r[1:-1]}), None)
    if not model_row or interface_name.casefold() not in {v.casefold() for v in model_row[-1].split(";")}:
        return {"entry": entry, "modelKnown": bool(model_row), "interfaceKnown": False,
                "defaults": {}, "segments": []}
    model_names = {value.casefold() for value in model_row[1:-1]}
    set_rows = [r for r in parsed["sections"].get("model_segment_sets", [])
                if len(r) > 3 and r[1].casefold() in model_names
                and r[2].casefold() == interface_name.casefold()]
    set_names = {r[3] for r in set_rows}
    interface_defaults = {r[2].strip(): r[3] for r in parsed["sections"].get("defaults", [])
                          if len(r) >= 4 and r[0].casefold() in model_names
                          and r[1].casefold() == interface_name.casefold()}
    declared_properties = {r[0].strip() for r in parsed["sections"].get("params", []) if r}
    declared_properties.update(r[2].strip() for r in parsed["sections"].get("defaults", [])
                               if len(r) >= 4 and r[0].casefold() in model_names
                               and r[1].casefold() == interface_name.casefold())
    return {"entry": entry, "modelKnown": True, "interfaceKnown": True,
            "declaredProperties": sorted(declared_properties),
            "defaults": interface_defaults,
            "segments": [r for r in parsed["sections"].get("segments", []) if r and r[0] in set_names]}


def resolve_generic_modbus_tcp_address_base(ext_properties, capability):
    """Resolve only the selected generic Modbus TCP profile's address base."""
    if not isinstance(ext_properties, dict):
        return None, "driverProperties.extProperties must be an object"
    if "address_base" in ext_properties:
        raw_value = ext_properties["address_base"]
    else:
        defaults = capability.get("defaults", {}) if isinstance(capability, dict) else {}
        if "address_base" not in defaults:
            return None, "selected Modbus TCP metadata has no address_base default"
        raw_value = defaults["address_base"]
    base = integral_numeric_value(raw_value)
    if base not in (0, 1):
        return None, "address_base must resolve to 0 or 1"
    return base, None


def generic_modbus_tcp_address_error(address, segment_row, address_base):
    """Check the generic Modbus TCP parser's address start, not its read span."""
    if not isinstance(address, str):
        return None  # The general point validator reports the source-type error.
    text = address.strip()  # The runtime trims the configured address before dispatch.
    if not re.fullmatch(r"[0-9]{1,5}", text, flags=re.ASCII):
        return "address must be a 1-5 digit ASCII decimal string for Modbus TCP"
    value = int(text, 10)
    if address_base == 0:
        if value > 65535:
            return "address is outside Modbus TCP PDU offset range 0..65535 for address_base=0"
        return None
    if address_base != 1:
        return "address_base must resolve to 0 or 1"
    if not isinstance(segment_row, list) or len(segment_row) <= 4:
        return "selected Modbus TCP segment metadata has no manual address bounds"
    start_text, end_text = segment_row[3], segment_row[4]
    if (not isinstance(start_text, str) or not re.fullmatch(r"[0-9]+", start_text, flags=re.ASCII)
            or not isinstance(end_text, str) or not re.fullmatch(r"[0-9]+", end_text, flags=re.ASCII)):
        return "selected Modbus TCP segment metadata has invalid manual address bounds"
    start, end = int(start_text, 10), int(end_text, 10)
    if value < start or value > end:
        return "address is outside the selected segment manual range for address_base=1"
    if value - start > 65535:
        return "address maps outside Modbus TCP PDU offset range 0..65535"
    return None


def is_metadata_driver_reference(filename, entry):
    """Reject the known knowledge filename, not arbitrary legacy plugin names."""
    if not isinstance(filename, str):
        return False
    basename = filename.replace("\\", "/").rsplit("/", 1)[-1].casefold()
    return (basename == str(entry.get("file", "")).casefold()
            and basename != str(entry.get("driverFile", "")).casefold())


def value_at_path(value, components):
    current = value
    for component in components:
        if not isinstance(current, dict) or component not in current:
            return False, None
        current = current[component]
    return True, current


def matches_catalog_type(value, expected):
    return {
        "string": lambda: isinstance(value, str),
        "boolean": lambda: isinstance(value, bool),
        "integer": lambda: type(value) is int,
        "number": lambda: finite_number(value),
        "array": lambda: isinstance(value, list),
        "object": lambda: isinstance(value, dict),
        "null": lambda: value is None
    }.get(expected, lambda: True)()


def validate_variable_write_targets(props, context, errors):
    """Check the published deviceAddress shape, not recipe/PLC execution."""
    validated_target_paths = set()
    interactions = props.get("interactions")
    if not isinstance(interactions, dict):
        return validated_target_paths
    events = interactions.get("events")
    if not isinstance(events, list):
        return validated_target_paths
    for event_index, event in enumerate(events):
        if not isinstance(event, dict) or not isinstance(event.get("steps"), list):
            continue
        for step_index, step in enumerate(event["steps"]):
            if not isinstance(step, dict) or step.get("actionType") != "variable.write":
                continue
            location = (context + f": props.interactions.events[{event_index}]"
                        + f".steps[{step_index}].parameters.target")
            parameters = step.get("parameters")
            target = parameters.get("target") if isinstance(parameters, dict) else None
            if not isinstance(target, dict):
                errors.append(location + " must be a deviceAddress object")
                continue
            target_path = (f"props.interactions.events[{event_index}]"
                           + f".steps[{step_index}].parameters.target")
            validated_target_paths.add(target_path)
            for key in ("deviceId", "segment", "address", "type"):
                if not nonempty_string(target.get(key)):
                    errors.append(location + "." + key + " must be a nonempty string")
            if type(target.get("length")) is not int or target["length"] < 1:
                errors.append(location + ".length must be a positive integer")
            if "bitStart" in target:
                if type(target["bitStart"]) is not int or target["bitStart"] < -1:
                    errors.append(location + ".bitStart must be an integer >= -1")
                elif (target["bitStart"] >= 0
                      and nonempty_string(target.get("type"))
                      and type(target.get("length")) is int and target["length"] >= 1):
                    validate_integer_bitfield(
                        target.get("type"), target.get("length"), target["bitStart"],
                        location + ".bitStart", errors, require_json_integer=True)
            # Native authoring checks known keys; historical opaque metadata
            # remains untouched. Driver/address and runtime checks are separate.
    return validated_target_paths


def address_targets(value, path="props"):
    if isinstance(value, dict):
        if all(key in value for key in ("deviceId", "segment", "address")):
            yield path, value
        for key, child in value.items():
            yield from address_targets(child, path + "." + str(key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from address_targets(child, path + f"[{index}]")


def validate_edit_fractional_initial_value(widget, context, warnings):
    """Warn about a proven single-line validator conflict; never infer or rewrite types."""
    props = widget.get("props", {})
    if (not isinstance(props, dict) or props.get("readOnly") is True
            or widget.get("readOnly") is True or props.get("multiline") is True
            or str(props.get("contentType", "text")).strip().casefold() != "text"
            or str(props.get("inputMode", "")).strip().casefold() == "password"):
        return
    # Only explicit native formats: do not duplicate the legacy binding/fallback resolver.
    data_format = str(props.get("dataFormat", "")).strip().casefold()
    if data_format not in {"bool", "int8", "uint8", "int16", "uint16", "int32",
                           "uint32", "int64", "uint64", "bcd16", "bcd32", "bcd64"}:
        return
    initial = next((props[key] for key in ("value", "text", "defaultValue")
                    if key in props and props[key] is not None and str(props[key]) != ""), None)
    if type(initial) not in (str, int, float):
        return
    try:
        number = Decimal(str(initial).strip())
    except InvalidOperation:
        return  # Text/expressions are not evidence of a fractional numeric input.
    if number.is_finite() and number != number.to_integral_value():
        warnings.append(context + f": fractional initial value conflicts with integer dataFormat={data_format}; "
                        "native single-line keyboard validation rejects the decimal point. "
                        "For decimal input explicitly set props.dataFormat=real32/real64 and decimalPlaces; "
                        "contentType=text, an initial value or nested formatConfig alone do not override "
                        "an explicit integer format. Verify actual input and business readback")


PICTURE_REFERENCE_KEYS = {
    "imageSource", "fallbackImageSource", "startImageSource", "endImageSource"
}


def picture_references(value, path="props"):
    """Yield persisted picture-library references, excluding inline SVG/media paths."""
    if isinstance(value, dict):
        for key, child in value.items():
            child_path = path + "." + str(key)
            if key in PICTURE_REFERENCE_KEYS and isinstance(child, str) and child.strip():
                yield child_path, child.strip()
            yield from picture_references(child, child_path)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from picture_references(child, path + f"[{index}]")


def common_picture_file_names(references):
    """Read only current project references from the actual installed gallery."""
    from picture_db import registered_names
    return registered_names(references)


def validate_picture_reference(reference, location, catalog_names, errors, warnings):
    """Enforce the source-project contract: DB basename, never an assets/path value."""
    value = reference.strip()
    database_name = value[1:].strip() if value.startswith("@") else value
    if (not database_name or database_name in (".", "..") or ":" in database_name
            or "/" in database_name or "\\" in database_name):
        errors.append(location + ": picture reference must be a common_pic short file name, not a path")
        return
    if value.startswith("@"):
        warnings.append(location + ": @ resource reference was not checked in the system gallery; verify it through the target resource resolver")
    elif catalog_names is None:
        warnings.append(location + ": picture existence was not verified; configure the actual hmi_picture database")
    elif database_name.casefold() not in catalog_names:
        errors.append(location + ": picture short file name is not registered in the actual hmi_picture database")


LEGACY_PIPE_CONNECTION_KEYS = (
    "pipe.connection_peer_id",
    "pipe.connection_local_endpoint",
    "pipe.connection_peer_endpoint",
)


def load_pipe_endpoint_catalog():
    path = SKILL / "catalogs/controls/pipe-endpoints.json"
    if not path.is_file():
        return None, "catalogs/controls/pipe-endpoints.json is missing"
    try:
        catalog = read_json(path)
    except (OSError, ValueError) as error:
        return None, "catalogs/controls/pipe-endpoints.json is unreadable: " + str(error)
    if (not isinstance(catalog, dict) or type(catalog.get("schemaVersion")) is not int
            or catalog["schemaVersion"] != 1):
        return None, "pipe endpoint catalog schemaVersion must be 1"
    rows = catalog.get("types", catalog.get("pipeTypes"))
    if not isinstance(rows, list) or not rows:
        return None, "pipe endpoint catalog must contain a nonempty types array"

    index = {}
    for row in rows:
        if not isinstance(row, dict) or not nonempty_string(row.get("typeKey")):
            return None, "pipe endpoint catalog contains a type without a typeKey"
        type_key = row["typeKey"]
        if type_key != type_key.strip() or type_key in index:
            return None, "pipe endpoint catalog has a whitespace or duplicate typeKey: " + type_key
        endpoints = row.get("endpoints")
        if not isinstance(endpoints, list):
            return None, "pipe endpoint catalog endpoints must be an array for " + type_key
        endpoint_keys = []
        for endpoint in endpoints:
            if not isinstance(endpoint, dict) or not nonempty_string(endpoint.get("key")):
                return None, "pipe endpoint catalog has an endpoint without a key for " + type_key
            key = endpoint["key"]
            if key != key.strip() or key in endpoint_keys:
                return None, "pipe endpoint catalog has a whitespace or duplicate endpoint key for " + type_key
            endpoint_keys.append(key)
        endpoint_count = row.get("endpointCount")
        if endpoint_count is not None and (type(endpoint_count) is not int or endpoint_count != len(endpoint_keys)):
            return None, "pipe endpoint catalog endpointCount does not match endpoints for " + type_key
        index[type_key] = {"keys": set(endpoint_keys), "endpointCount": len(endpoint_keys)}
    return index, None


def _pipe_connection_entries(props):
    has_connections = "pipe.connections" in props
    connections = props.get("pipe.connections")
    if isinstance(connections, dict) and connections:
        return connections, "modern"
    local_endpoint = props.get("pipe.connection_local_endpoint")
    peer_id = props.get("pipe.connection_peer_id")
    peer_endpoint = props.get("pipe.connection_peer_endpoint")
    if all(nonempty_string(value) for value in (local_endpoint, peer_id, peer_endpoint)):
        local_endpoint, peer_id, peer_endpoint = (
            local_endpoint.strip(), peer_id.strip(), peer_endpoint.strip()
        )
        return {local_endpoint: {"peer_id": peer_id, "peer_endpoint": peer_endpoint}}, "legacy"
    if any(key in props for key in LEGACY_PIPE_CONNECTION_KEYS):
        return {}, "legacy-incomplete"
    if has_connections:
        return {}, "modern-empty" if isinstance(connections, dict) else "invalid-modern"
    return {}, "none"


def _pipe_medium_text(value):
    if isinstance(value, str):
        return value.strip()
    if type(value) is bool:
        return "true" if value else "false"
    if type(value) in (int, float) and math.isfinite(value):
        return str(value)
    return ""


def validate_write_algorithm_props(props, context, warnings):
    """Warn about a demonstrated ignored key without mutating legacy extensions."""
    if "write.algorithm.type" in props:
        warnings.append(context + ": literal props['write.algorithm.type'] is not consumed; "
                        "update the type member inside the props['write.algorithm'] object, "
                        "preserving its config. A successful file write is not algorithm validation")


def validate_function_key_script_props(props, context, warnings):
    """Flag the demonstrated file-mode wiring gap; do not rewrite saved data."""
    config = props.get("functionKey")
    if not isinstance(config, dict) or config.get("actionType") != "executeScript":
        return
    script = config.get("executeScript")
    name = script.get("functionName") if isinstance(script, dict) else None
    if not isinstance(name, str) or not name.strip():
        warnings.append(context + ": functionKey executeScript requires an existing page-Lua "
                        "functionName; do not substitute source code or invent a callback")
        return
    expected_trigger = "release" if config.get("releaseOnUp") is True else "click"
    interactions = props.get("interactions")
    events = interactions.get("events") if isinstance(interactions, dict) else None
    wired = (isinstance(interactions, dict) and interactions.get("schemaVersion") == 2
             and isinstance(events, list) and any(
                 isinstance(event, dict) and event.get("enabled", True) is True
                 and isinstance(event.get("trigger"), dict)
                 and event["trigger"].get("type") == expected_trigger
                 and isinstance(event.get("steps"), list) and bool(event["steps"])
                 for event in events))
    if not wired:
        warnings.append(context + ": functionKey.executeScript is property-dialog configuration; "
                        "source-file build does not migrate it into runtime actions. Save an enabled "
                        "Interaction V2 " + expected_trigger + " event with script.execute calling "
                        "the selected page function; see references/pages/property-buttons-state.md. "
                        "Do not add a duplicate onClick callback. Event presence alone is not execution proof")


def validate_single_combo_parallel_lists(props, context, warnings):
    """Catch the observed ID/label pairing mistake, without rejecting legacy lists."""
    items, value = props.get("items"), props.get("value")
    if (props.get("multiSelect") is not True
            and isinstance(items, list) and items and isinstance(value, list) and value
            and all(isinstance(item, str) for item in items)
            and all(isinstance(item, str) for item in value)
            and items != value):
        warnings.append(context + ": single-select combobox items and value string arrays are not "
                        "a positional label/ID mapping. Store stable IDs with names in items objects "
                        "and put only the current ID string in value; legacy fields remain unchanged")


def validate_combo_indicator_props(props, context, warnings):
    """Report demonstrated ignored range aliases; never rewrite legacy/unknown data."""
    combo = props.get("comboButton")
    indicator = combo.get("indicator") if isinstance(combo, dict) else None
    if not isinstance(indicator, dict) or indicator.get("mode") != "word" or indicator.get("stateMode") != "range":
        return
    ranges = indicator.get("ranges")
    if not isinstance(ranges, list):
        warnings.append(context + ": comboButton.indicator.ranges must be a typed array of min/max/stateIndex objects")
        return
    for index, item in enumerate(ranges):
        if not isinstance(item, dict) or any(key not in item for key in ("min", "max", "stateIndex")):
            warnings.append(context + f": comboButton.indicator.ranges[{index}] requires min/max/stateIndex; "
                            "from/to/state aliases are not consumed. Preserved as-is; verify real indicator state")


def validate_navigation_props(kind, props, context, warnings):
    """Report known unconsumed aliases without rejecting unknown extensions."""
    if kind == "dock":
        if "items" in props:
            warnings.append(context + ": dock.items is not consumed by the runtime; "
                            "put requested button definitions in props.buttons")
        if "dockMargins" in props and not isinstance(props["dockMargins"], dict):
            warnings.append(context + ": dockMargins must be an object with left/top/right/bottom; "
                            "the runtime ignores a scalar and uses fallback margins")
    elif kind == "tree":
        pending = list(props.get("nodes", [])) if isinstance(props.get("nodes"), list) else []
        while pending:
            node = pending.pop()
            if not isinstance(node, dict):
                continue
            for alias in ("isfolder", "isFolder"):
                if alias in node:
                    warnings.append(context + f": tree node {node.get('id', '')!r} uses ignored {alias}; "
                                    "the historical runtime key is isforder")
            children = node.get("children", [])
            if isinstance(children, list):
                pending.extend(children)


def validate_straight_pipe_axis_hint(widget, context, warnings):
    """Flag conspicuous orthogonal bounds/axis mismatch, not endpoint validity."""
    props = widget.get("props")
    if not isinstance(props, dict) or props.get("pipe.type") != "straight":
        return
    width, height = widget.get("width"), widget.get("height")
    orientation = props.get("pipe.rotation.orientation", 0)
    angle = props.get("pipe.rotation.angle_degrees", 0)
    if (not finite_number(width) or not finite_number(height) or width <= 0 or height <= 0
            or type(orientation) is not int or orientation not in range(4) or not finite_number(angle)):
        return
    degrees = (orientation * 90 + angle) % 180
    vertical = abs(degrees - 90) < 1e-6
    horizontal = min(degrees, 180 - degrees) < 1e-6
    if (vertical and width >= 1.5 * height) or (horizontal and height >= 1.5 * width):
        axis = "vertical" if vertical else "horizontal"
        warnings.append(context + f": straight pipe axis is {axis} but bounds are {width}x{height}; "
                        "resizing does not select pipe.rotation.orientation. Inspect orientation/angle, "
                        "bounds and rendered endpoints together; this is a review hint, not an auto-correction or join verdict")


def validate_page_pipe_topology(page_name, widgets, endpoint_types, catalog_issue, errors, warnings):
    """Check modern and source-readable legacy links without writing either representation."""
    page_widgets = {}
    pipes = []
    for widget in widgets if isinstance(widgets, list) else []:
        if not isinstance(widget, dict):
            continue
        widget_id = widget.get("widgetId")
        if isinstance(widget_id, str) and widget_id:
            page_widgets.setdefault(widget_id, widget)
        if str(widget.get("widgetType", "")).strip().casefold() == "pipe":
            pipes.append(widget)

    metadata_warning_added = False
    endpoint_key_cache = {}
    missing_type_errors = set()

    def endpoint_keys_for(widget, context, required):
        nonlocal metadata_warning_added
        cache_key = id(widget)
        if cache_key in endpoint_key_cache:
            if required and not nonempty_string((widget.get("props") or {}).get("pipe.type")) \
                    and cache_key not in missing_type_errors:
                errors.append(context + ": connected pipe requires an explicit pipe.type; straight fallback is not assumed")
                missing_type_errors.add(cache_key)
            return endpoint_key_cache[cache_key]
        props = widget.get("props", {})
        pipe_type = props.get("pipe.type")
        if not nonempty_string(pipe_type):
            if required:
                errors.append(context + ": connected pipe requires an explicit pipe.type; straight fallback is not assumed")
                missing_type_errors.add(cache_key)
            endpoint_key_cache[cache_key] = None
            return None
        if pipe_type.endswith("_removed"):
            errors.append(context + f": pipe.type {pipe_type!r} is marked removed and cannot be connected")
            endpoint_key_cache[cache_key] = None
            return None
        if endpoint_types is None:
            if not metadata_warning_added:
                warnings.append(
                    f"{page_name}: pipe endpoint keys were not checked because {catalog_issue}; "
                    "no endpoint keys were guessed"
                )
                metadata_warning_added = True
            endpoint_key_cache[cache_key] = None
            return None
        type_info = endpoint_types.get(pipe_type)
        if type_info is None:
            errors.append(context + f": pipe.type {pipe_type!r} is absent from endpoint metadata; straight fallback is not assumed")
            endpoint_key_cache[cache_key] = None
            return None
        if not type_info["keys"]:
            errors.append(context + f": pipe.type {pipe_type!r} has no connectable endpoints in metadata")
            endpoint_key_cache[cache_key] = None
            return None
        endpoint_key_cache[cache_key] = type_info["keys"]
        return endpoint_key_cache[cache_key]

    occupied_endpoints = {}
    reported_medium_pairs = set()
    reported_endpoint_errors = set()
    entries_by_widget = {}

    def report_unknown_endpoint(endpoint_widget, endpoint, pipe_type):
        endpoint_widget_id = str(endpoint_widget.get("widgetId"))
        marker = (endpoint_widget_id, endpoint, pipe_type)
        if marker in reported_endpoint_errors:
            return
        reported_endpoint_errors.add(marker)
        errors.append(
            f"{page_name}/{endpoint_widget_id}: endpoint {endpoint!r} is not valid for pipe.type {pipe_type!r}"
        )

    for widget in pipes:
        props = widget.get("props")
        if not isinstance(props, dict):
            continue
        context = f"{page_name}/{widget.get('widgetId')}"
        validate_straight_pipe_axis_hint(widget, context, warnings)
        connections, connection_source = _pipe_connection_entries(props)
        if "pipe.connections" in props and not isinstance(props.get("pipe.connections"), dict):
            errors.append(context + ": pipe.connections must be an object")
        if connection_source == "legacy-incomplete":
            warnings.append(context + ": incomplete legacy pipe.connection_* fields were left unchanged and not interpreted")
        entries_by_widget[id(widget)] = (connections, connection_source)
        if "pipe.type" in props or connections:
            endpoint_keys_for(widget, context, "pipe.type" in props or bool(connections))

    for widget in pipes:
        props = widget.get("props")
        if not isinstance(props, dict):
            continue
        connections, _ = entries_by_widget.get(id(widget), ({}, "none"))
        if not connections:
            continue
        context = f"{page_name}/{widget.get('widgetId')}"
        local_endpoint_keys = endpoint_keys_for(widget, context, True)
        widget_id = widget.get("widgetId")
        for local_endpoint, link in connections.items():
            if not isinstance(local_endpoint, str) or not local_endpoint.strip():
                errors.append(context + ": pipe.connections contains an empty or non-string local endpoint key")
                continue
            if local_endpoint != local_endpoint.strip():
                errors.append(context + f": pipe.connections endpoint key has surrounding whitespace: {local_endpoint!r}")
                continue
            if not isinstance(link, dict):
                errors.append(context + f": pipe.connections[{local_endpoint!r}] must be an object")
                continue
            peer_id = link.get("peer_id")
            peer_endpoint = link.get("peer_endpoint")
            if not nonempty_string(peer_id) or not nonempty_string(peer_endpoint):
                errors.append(context + f": pipe.connections[{local_endpoint!r}] requires nonempty peer_id and peer_endpoint")
                continue
            if peer_id != peer_id.strip() or peer_endpoint != peer_endpoint.strip():
                errors.append(context + f": pipe.connections[{local_endpoint!r}] identifiers may not have surrounding whitespace")
                continue
            if isinstance(widget_id, str) and peer_id.casefold() == widget_id.casefold():
                errors.append(context + f": pipe endpoint {local_endpoint!r} cannot connect to itself")
                continue
            if local_endpoint_keys is not None and local_endpoint not in local_endpoint_keys:
                report_unknown_endpoint(widget, local_endpoint, props.get("pipe.type"))

            peer_widget = page_widgets.get(peer_id)
            if peer_widget is None:
                errors.append(context + f": peer_id {peer_id!r} does not resolve to a widget on this page")
                continue
            if str(peer_widget.get("widgetType", "")).strip().casefold() != "pipe":
                errors.append(context + f": peer_id {peer_id!r} resolves to widgetType={peer_widget.get('widgetType')!r}, not pipe")
                continue
            peer_props = peer_widget.get("props")
            if not isinstance(peer_props, dict):
                errors.append(context + f": peer {peer_id!r} props must be an object")
                continue

            peer_endpoint_keys = endpoint_keys_for(peer_widget, f"{page_name}/{peer_id}", True)
            if peer_endpoint_keys is not None and peer_endpoint not in peer_endpoint_keys:
                report_unknown_endpoint(peer_widget, peer_endpoint, peer_props.get("pipe.type"))

            slot = (peer_id, peer_endpoint)
            owner = (widget_id, local_endpoint)
            prior_owner = occupied_endpoints.get(slot)
            if prior_owner is not None and prior_owner != owner:
                errors.append(
                    f"{page_name}/{peer_id}: endpoint {peer_endpoint!r} is claimed by both "
                    f"{prior_owner[0]}/{prior_owner[1]} and {widget_id}/{local_endpoint}"
                )
            else:
                occupied_endpoints[slot] = owner

            peer_connections, peer_connection_source = _pipe_connection_entries(peer_props)
            reverse = peer_connections.get(peer_endpoint)
            reverse_ok = (
                isinstance(reverse, dict)
                and reverse.get("peer_id") == widget_id
                and reverse.get("peer_endpoint") == local_endpoint
            )
            if not reverse_ok:
                if peer_connection_source == "legacy-incomplete":
                    warnings.append(
                        f"{page_name}/{peer_id}: reverse relation cannot be checked because legacy pipe.connection_* fields are incomplete"
                    )
                elif peer_connection_source in {"none", "modern-empty"}:
                    errors.append(context + f": {peer_id}/{peer_endpoint} has no reciprocal pipe.connections entry")
                else:
                    errors.append(context + f": {peer_id}/{peer_endpoint} does not reciprocally point to {widget_id}/{local_endpoint}")

            medium = _pipe_medium_text(props.get("ai.pipeMedium"))
            peer_medium = _pipe_medium_text(peer_props.get("ai.pipeMedium"))
            pair_key = tuple(sorted((str(widget_id), str(peer_id)), key=str.casefold))
            if medium and peer_medium and medium.casefold() != peer_medium.casefold() and pair_key not in reported_medium_pairs:
                reported_medium_pairs.add(pair_key)
                errors.append(
                    f"{context}: ai.pipeMedium {medium!r} conflicts with {peer_id}/ai.pipeMedium {peer_medium!r}"
                )


def check(manifest_path, deep=True):
    errors = []
    warnings = []
    root = manifest_path.parent
    manifest = read_json(manifest_path)
    if manifest_path.suffix.lower() != ".tnp":
        errors.append("Project entry must use the .tnp extension")
    if type(manifest.get("schemaVersion")) is not int or manifest["schemaVersion"] != 1:
        errors.append("Unsupported project schemaVersion")
    for field in ("projectId", "name", "displayName", "homePageId"):
        if not isinstance(manifest.get(field), str) or not manifest[field].strip():
            errors.append("Missing project field: " + field)
    build = manifest.get("build", {})
    if not isinstance(build, dict) or not nonempty_string(build.get("target")):
        errors.append("build.target is required")
    if (not isinstance(build, dict) or type(build.get("minimumRuntimeSchema")) is not int
            or build["minimumRuntimeSchema"] <= 0):
        errors.append("build.minimumRuntimeSchema must be a positive integer")
    history = manifest.get("history", {})
    if not isinstance(history, dict) or not isinstance(history.get("groups"), list):
        errors.append("history.groups must be an array")
    events = manifest.get("events", {})
    if (not isinstance(events, dict) or type(events.get("schemaVersion")) is not int
            or events["schemaVersion"] != 1
            or any(not isinstance(events.get(key), list)
                   for key in ("customEventTypes", "customSubEventTypes", "events"))
            or not isinstance(events.get("settings"), dict)):
        errors.append("events must have schemaVersion 1, customEventTypes/customSubEventTypes/events arrays and a settings object")
    recipes = manifest.get("recipes", [])
    if not isinstance(recipes, list):
        errors.append("recipes must be an array")
    else:
        for recipe_index, recipe in enumerate(recipes):
            if not isinstance(recipe, dict):
                errors.append(f"recipes[{recipe_index}] must be an object")
                continue
            targets = recipe.get("plcTargets", [])
            if not isinstance(targets, list):
                errors.append(f"recipes[{recipe_index}].plcTargets must be an array")
                continue
            for target_index, target in enumerate(targets):
                location = f"recipes[{recipe_index}].plcTargets[{target_index}]"
                if not isinstance(target, dict):
                    errors.append(location + " must be an object")
                    continue
                mode = target.get("addressMode", "continuous")
                if not isinstance(mode, str) or mode.casefold() not in ("continuous", "individual"):
                    errors.append(location + ".addressMode must be continuous or individual; mapping is not an implemented address mode")
                transfer = target.get("transferMode", "direct")
                if not isinstance(transfer, str) or transfer.casefold() not in ("direct", "coordinated", "coordinated_sequence"):
                    errors.append(location + ".transferMode must be direct/coordinated/coordinated_sequence")
    # Native loading supplies an empty default security object when absent/empty.
    security = manifest.get("security", {})
    if security and (not isinstance(security, dict)
                     or type(security.get("schemaVersion")) is not int
                     or security["schemaVersion"] != 1
                     or any(not isinstance(security.get(key), list)
                            for key in ("users", "roles", "permissions"))):
        errors.append("security must have schemaVersion 1 and users/roles/permissions arrays")
    paths = manifest.get("paths")
    if not isinstance(paths, dict) or any(not nonempty_string(paths.get(key)) for key in ("pages", "devices", "buildOutput")):
        raise ValueError("paths must contain nonempty pages, devices and buildOutput strings")
    pages_dir = project_path(root, paths["pages"])
    devices_dir = project_path(root, paths["devices"])
    if project_path(root, paths["buildOutput"]).suffix.lower() != ".xdp":
        errors.append("paths.buildOutput must name an .xdp artifact")
    if not pages_dir.is_dir() or not devices_dir.is_dir():
        errors.append("Project pages/devices directory is missing")
    known_types = {entry["widgetType"] for entry in
                   read_json(SKILL / "catalogs/widget-types.json")["types"]}
    generation_policy = read_json(SKILL / "catalogs/controls/generation-policy.json")
    forbidden_types = generation_policy.get("forbiddenWidgetTypes", {})
    control_entries = read_json(SKILL / "catalogs/controls/authoritative-index.json")["controls"]
    control_entries = {entry["requestedType"].casefold(): entry for entry in control_entries}
    if not known_types:
        errors.append("Skill control catalog missing; use the complete packaged skill")
    devices = {}
    device_capabilities = {}
    project_point_owners = {}
    for file in sorted(devices_dir.glob("*.json")):
        device = read_json(file)
        if not isinstance(device, dict):
            errors.append(f"{file.name}: device must be an object")
            continue
        if type(device.get("schemaVersion")) is not int or device["schemaVersion"] != 1:
            errors.append(f"{file.name}: unsupported device schemaVersion")
        device_id = device.get("deviceId")
        if not safe_id(device_id):
            errors.append(f"{file.name}: deviceId must be a nonempty safe string")
            continue
        device_key = device_id.strip().casefold()
        if file.stem.casefold() == "local_hmi":
            if device_key not in ("0", "local_hmi"):
                errors.append(f"{file.name}: Local HMI deviceId must be 0")
            device_key = "0"
        elif device_key != file.stem.casefold():
            errors.append(f"{file.name}: deviceId must match the file name")
        if device_key in devices:
            errors.append(f"{file.name}: duplicate deviceId")
        devices[device_key] = device
        generic_modbus_tcp = False
        generic_modbus_tcp_base = None
        if deep and device_key != "0":
            enable_error = device_enable_state_error(device)
            if enable_error:
                errors.append(f"{file.name}: {enable_error}")
            driver_id = device.get("driverId")
            driver = device.get("driver", {})
            ext = device.get("driverProperties", {}).get("extProperties", {})
            interface = device.get("interface", {})
            connection = device.get("connection", {})
            model = ext.get("model") if isinstance(ext, dict) else None
            interface_name = "Ethernet" if interface.get("mode") == 2 else "COM" if interface.get("mode") == 1 else ""
            if not nonempty_string(driver_id):
                errors.append(f"{file.name}: driverId is required")
            elif not nonempty_string(model) or not interface_name:
                errors.append(f"{file.name}: exact model and interface mode are required for external devices")
            else:
                capability = device_capability(driver_id, model, interface_name)
                device_capabilities[device_key] = capability
                if capability is None:
                    errors.append(f"{file.name}: driverId is not in the packaged device catalog")
                elif not capability["modelKnown"]:
                    errors.append(f"{file.name}: model is not an exact match for driverId")
                elif not capability["interfaceKnown"]:
                    errors.append(f"{file.name}: interface is not supported by the selected model")
                if capability and isinstance(driver, dict) and is_metadata_driver_reference(driver.get("file"), capability["entry"]):
                    errors.append(f"{file.name}: driver.file is the metadata knowledge filename, not the runtime plugin; use catalog driverFile")
                generic_modbus_tcp = (
                    isinstance(driver_id, str) and driver_id.casefold() == "modbus_tcp"
                    and isinstance(model, str) and model.casefold() == "modbus tcp"
                    and interface_name == "Ethernet"
                    and capability is not None and capability["modelKnown"]
                    and capability["interfaceKnown"])
                if generic_modbus_tcp:
                    generic_modbus_tcp_base, base_error = resolve_generic_modbus_tcp_address_base(ext, capability)
                    if base_error:
                        errors.append(f"{file.name}: {base_error}")
            if not isinstance(driver, dict) or not nonempty_string(driver.get("companyName")):
                errors.append(f"{file.name}: external device manufacturer/companyName is required")
            if interface_name == "Ethernet":
                port = connection.get("port") if isinstance(connection, dict) else None
                if type(port) is not int or not 1 <= port <= 65535:
                    errors.append(f"{file.name}: TCP port must be an integer from 1 to 65535")
                if device.get("enabled") and not nonempty_string(connection.get("ipAddress")):
                    errors.append(f"{file.name}: enabled Ethernet device requires connection.ipAddress")
                if isinstance(ext, dict) and "tcp_port" in ext and not same_numeric_value(ext["tcp_port"], port):
                    errors.append(f"{file.name}: connection.port and extProperties.tcp_port must match")
            station = connection.get("stationNumber") if isinstance(connection, dict) else None
            selected_capability = device_capabilities.get(device_key) or {}
            declared_address = (isinstance(ext, dict) and "dev_addr" in ext
                                and "dev_addr" in selected_capability.get("declaredProperties", []))
            base_number = integral_numeric_value(station)
            parameter_number = integral_numeric_value(ext["dev_addr"]) if declared_address else None
            if ((isinstance(connection, dict) and "stationNumber" in connection) or declared_address) and base_number is None:
                errors.append(f"{file.name}: connection.stationNumber must be a non-boolean integer value (integer JSON number or decimal integer text)")
            if declared_address and parameter_number is None:
                errors.append(f"{file.name}: metadata-declared extProperties.dev_addr must be a non-boolean integer value (integer JSON number or decimal integer text)")
            if declared_address and base_number is not None and parameter_number is not None and base_number != parameter_number:
                warnings.append(
                    f"{file.name}: station_parameter_precedence: connection.stationNumber={station!r} "
                    f"differs from extProperties.dev_addr={ext['dev_addr']!r}. Native wizard output may "
                    "legitimately retain base station 0 with a driver parameter such as '1'. The runtime "
                    "attempts base dev_addr first, then nonempty extension properties if setup succeeds; "
                    "the extension may override it. Preserve both values unless the user requests a "
                    "station change; this diagnostic is not communication validation.")
        point_ids = set()
        points = device.get("points", [])
        if not isinstance(points, list):
            errors.append(f"{file.name}: points must be an array")
            points = []
        for point in points:
            if not isinstance(point, dict):
                errors.append(f"{file.name}: point must be an object")
                continue
            point_id = point.get("pointId")
            point_key = point_id.strip().casefold() if nonempty_string(point_id) else ""
            if not point_key or point_key in point_ids:
                errors.append(f"{file.name}: missing or duplicate pointId")
            if point_key and point_key in project_point_owners and project_point_owners[point_key] != file.name:
                errors.append(f"{file.name}: pointId {point_id} is already defined in {project_point_owners[point_key]} (project-wide ID conflict)")
            elif point_key:
                project_point_owners[point_key] = file.name
            point_ids.add(point_key)
            for key in ("segment", "address", "dataType"):
                if not nonempty_string(point.get(key)):
                    errors.append(f"{file.name}/{point_id}: {key} must be a nonempty string")
            if deep and device_key != "0" and device_capabilities.get(device_key):
                rows = device_capabilities[device_key]["segments"]
                segment_row = next((r for r in rows if len(r) > 6 and r[1].casefold() == str(point.get("segment", "")).casefold()), None)
                if not segment_row:
                    errors.append(f"{file.name}/{point_id}: segment is not supported by the selected model/interface")
                elif point.get("accessMode") in ("write", "readWrite") and "w" not in segment_row[6].casefold():
                    errors.append(f"{file.name}/{point_id}: accessMode writes to a read-only segment")
                elif generic_modbus_tcp and generic_modbus_tcp_base is not None:
                    address_error = generic_modbus_tcp_address_error(
                        point.get("address"), segment_row, generic_modbus_tcp_base)
                    if address_error:
                        errors.append(f"{file.name}/{point_id}: {address_error}")
            if point.get("accessMode") not in ("read", "write", "readWrite"):
                errors.append(f"{file.name}/{point_id}: invalid accessMode")
            if type(point.get("length")) is not int or point["length"] < 1:
                errors.append(f"{file.name}/{point_id}: length must be a positive integer")
            else:
                fields = point.get("fields")
                local_real32 = (device_key == "0"
                                and str(point.get("segment", "")).upper() in ("LW", "RW")
                                and str(point.get("dataType", "")).upper() == "REAL32")
                if local_real32 and point["length"] != 1:
                    warnings.append(
                        f"{file.name}/{point_id}: local_real32_scalar_length: one LOCAL LW/RW "
                        "REAL32 scalar uses length/data_length/data_len=1. Its 32-bit type "
                        "occupies two 16-bit words; word span is not the point length. "
                        "Increasing length does not establish a supported numeric array. "
                        "Confirm the intended scalar before editing; this check does not rewrite source.")
                if isinstance(fields, dict):
                    field_data_len = fields.get("data_len")
                    if ("data_len" in fields and field_data_len is not None
                            and not same_numeric_value(point["length"], field_data_len)):
                        hint = (" For one LOCAL LW/RW REAL32 scalar both lengths are 1; "
                                "the type itself occupies two 16-bit words." if local_real32 else "")
                        errors.append(
                            f"{file.name}/{point_id}: fields.data_len must match length" + hint)
                    if "bit_start" in fields:
                        effective_length = (field_data_len if field_data_len is not None
                                            else point["length"])
                        validate_integer_bitfield(
                            point.get("dataType"), effective_length, fields["bit_start"],
                            f"{file.name}/{point_id}.fields.bit_start", errors)
        members = device.get("members", [])
        if not isinstance(members, list):
            errors.append(f"{file.name}: members must be an array")
            members = []
        member_ids, member_names = set(), set()
        for member in members:
            if not isinstance(member, dict):
                errors.append(f"{file.name}: member must be an object")
                continue
            for key, seen in (("memberId", member_ids), ("name", member_names)):
                value = member.get(key, "")
                if not isinstance(value, str):
                    errors.append(f"{file.name}: member {key} must be a string")
                elif value.strip():
                    normalized = value.strip().casefold()
                    if normalized in seen:
                        errors.append(f"{file.name}: duplicate member {key}")
                    seen.add(normalized)
            reference = member.get("pointId", "")
            if not isinstance(reference, str) or (reference.strip()
                    and reference.strip().casefold() not in point_ids):
                errors.append(f"{file.name}: member refers to a missing pointId")
    simulation = root / "simulation.json"
    if simulation.exists():
        config = read_json(simulation)
        if config.get("schemaVersion") != 1 or not isinstance(config.get("simulations"), list):
            errors.append("Invalid simulation.json")
    page_ids = set()
    hosted_pages = {}
    widget_count = 0
    page_items = [(file, read_json(file)) for file in sorted(pages_dir.rglob("*.tui"))]
    references = {source for _, page in page_items for _, source in picture_references(page, "")}
    references.update(page.get("backgroundImage", "") for _, page in page_items
                      if isinstance(page, dict) and isinstance(page.get("backgroundImage"), str)
                      and page["backgroundImage"].strip())
    try:
        catalog_picture_names = common_picture_file_names(references) if references else set()
    except (OSError, ValueError, sqlite3.Error) as error:
        catalog_picture_names = None
        warnings.append("Picture existence was not verified against the live database: " + str(error))
    pipe_endpoint_types, pipe_endpoint_catalog_issue = (
        load_pipe_endpoint_catalog() if deep else (None, None)
    )
    for file, page in page_items:
        if not isinstance(page, dict):
            errors.append(f"{file.name}: page must be an object")
            continue
        page_id = page.get("ui_code")
        normalized_page_id = str(page_id).casefold()
        if not page_id or normalized_page_id in page_ids or page_id != file.stem:
            errors.append(f"{file.name}: missing, duplicate or mismatched ui_code")
        page_ids.add(normalized_page_id)
        if deep:
            if "lifecycleScripts" in page:
                errors.append(file.name + ": lifecycleScripts is page_builder input, not native .tui data; run page_builder update with a spec so lifecycle.initScriptBase64 is generated")
            validate_page_translation(page.get("lang_tr", ""), file.name, errors)
            if "lifecycle" in page:
                validate_page_lifecycle(page["lifecycle"], file.name, errors)
                warn_inactive_lifecycle(page["lifecycle"], file.name, warnings)
        width, height = page.get("pageWidth", 1280), page.get("pageHeight", 720)
        if not all(finite_number(v) and 40 <= v <= 20000 for v in (width, height)):
            errors.append(f"{file.name}: invalid page dimensions")
            continue
        background_fill_type = str(page.get("backgroundFillType", "color")).strip().casefold()
        if background_fill_type not in {"color", "image", "none", "solid"}:
            errors.append(f"{file.name}: unsupported backgroundFillType")
        background_image = page.get("backgroundImage", "")
        if not isinstance(background_image, str):
            errors.append(f"{file.name}: backgroundImage must be a string")
        else:
            if background_fill_type == "image" and not background_image.strip():
                errors.append(f"{file.name}: backgroundFillType=image requires backgroundImage")
            if background_image.strip():
                validate_picture_reference(background_image, f"{file.name}: backgroundImage",
                                           catalog_picture_names, errors, warnings)
        if not isinstance(page.get("widgets"), list):
            errors.append(f"{file.name}: widgets must be an array")
            continue
        hosted_pages[normalized_page_id] = (file.name, page)
        widget_ids = set()
        for widget in page.get("widgets", []):
            widget_count += 1
            if not isinstance(widget, dict):
                errors.append(f"{file.name}: widget must be an object")
                continue
            wid = widget.get("widgetId")
            context = f"{file.name}/{wid}"
            if not isinstance(wid, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", wid):
                errors.append(context + ": invalid widgetId; use an English identifier")
            normalized_id = str(wid).lower()
            if normalized_id in widget_ids:
                errors.append(context + ": duplicate widgetId")
            widget_ids.add(normalized_id)
            widget_type = str(widget.get("widgetType", "")).strip()
            forbidden_rule = forbidden_types.get(widget_type.casefold())
            if forbidden_rule:
                errors.append(context + ": forbidden legacy widgetType " + widget_type
                              + "; use widgetType=" + forbidden_rule.get("replacement", "pipe")
                              + " with the replacement pipe properties")
            elif widget.get("widgetType") not in known_types:
                message = context + ": widgetType not in packaged catalog; native loader may use a placeholder"
                (errors if deep else warnings).append(message)
            x, y = widget.get("x", 0), widget.get("y", 0)
            w, h = widget.get("width", 120), widget.get("height", 48)
            if (not all(finite_number(v) for v in (x, y, w, h, widget.get("z", 0)))
                    or w <= 0 or h <= 0 or w > 16384 or h > 16384):
                errors.append(context + ": invalid geometry")
            elif x < 0 or y < 0 or x + w > width or y + h > height:
                warnings.append(context + ": geometry extends outside the page; inspect layout")
            props = widget.get("props", {})
            if not isinstance(props, dict):
                errors.append(context + ": props must be an object")
                continue
            if "events" in props:
                errors.append(context + ": obsolete props.events; use props.interactions")
            requested_type = str(props.get("bcg.commandKey", "")).strip().casefold()
            if requested_type in forbidden_types:
                rule = forbidden_types[requested_type]
                errors.append(context + ": forbidden legacy props.bcg.commandKey " + requested_type
                              + "; use " + rule.get("replacement", "pipe") + " instead")
            for picture_path, picture_source in picture_references(props):
                validate_picture_reference(picture_source, context + ": " + picture_path,
                                           catalog_picture_names, errors, warnings)
            action_target_paths = set()
            if deep:
                action_target_paths = validate_variable_write_targets(props, context, errors)
                if widget_type == "edit":
                    validate_edit_fractional_initial_value(widget, context, warnings)
                validate_navigation_props(widget_type, props, context, warnings)
                validate_write_algorithm_props(props, context, warnings)
                if widget_type == "function_key":
                    validate_function_key_script_props(props, context, warnings)
                if widget_type == "combobox":
                    validate_single_combo_parallel_lists(props, context, warnings)
                if widget_type == "combo_button":
                    validate_combo_indicator_props(props, context, warnings)
                requested_type = str(props.get("bcg.commandKey", widget.get("widgetType", ""))).casefold()
                entry = control_entries.get(requested_type) or control_entries.get(str(widget.get("widgetType", "")).casefold())
                if entry:
                    field_doc = read_json(SKILL / "catalogs/controls" / entry["fields"])
                    for field in field_doc.get("fields", []):
                        exists, actual = value_at_path(widget, field.get("pathComponents", []))
                        if exists and not matches_catalog_type(actual, field.get("type")):
                            dotted = ".".join(field.get("pathComponents", []))
                            warnings.append(context + f": {dotted} differs from the catalog default type {field.get('type')}; "
                                            "the runtime may accept conversion, so preserve existing values and verify native behavior")
                for target_path, target in address_targets(props):
                    if target.get("enabled") is False or not nonempty_string(str(target.get("deviceId", ""))):
                        continue
                    target_device = str(target["deviceId"]).strip().casefold()
                    if target_device != "0" and target_device not in devices:
                        errors.append(context + f": {target_path} refers to a missing device")
                        continue
                    if not nonempty_string(target.get("segment")) or not nonempty_string(target.get("address")):
                        errors.append(context + f": {target_path} requires nonempty segment and address strings")
                    if "bitStart" in target and target_path not in action_target_paths:
                        validate_integer_bitfield(
                            target.get("type"), target.get("length"), target["bitStart"],
                            context + ": " + target_path + ".bitStart", errors)
                    capability = device_capabilities.get(target_device)
                    if capability and capability.get("interfaceKnown"):
                        if not any(len(r) > 1 and r[1].casefold() == target["segment"].casefold()
                                   for r in capability["segments"]):
                            errors.append(context + f": {target_path} segment is unsupported by the target device")
            for direction in ("readDevice", "writeDevice"):
                binding = props.get(direction, {})
                if not isinstance(binding, dict):
                    errors.append(context + ": " + direction + " must be an object")
                    continue
                # A write binding can explicitly reuse the read address.
                if (direction == "writeDevice" and not binding.get("useDiffAddress")
                        and not binding.get("deviceId")):
                    continue
                device_key = str(binding.get("deviceId", "")).strip().casefold()
                if binding.get("enabled") and device_key != "0" and device_key not in devices:
                    errors.append(context + ": " + direction + " refers to a missing device")
        if deep:
            validate_page_pipe_topology(
                file.name, page.get("widgets", []), pipe_endpoint_types,
                pipe_endpoint_catalog_issue, errors, warnings,
            )
        bindings = page.get("bindings", [])
        if not isinstance(bindings, list):
            errors.append(f"{file.name}: bindings must be an array")
            bindings = []
        for binding in bindings:
            if not isinstance(binding, dict):
                errors.append(f"{file.name}: page binding must be an object")
                continue
            if (str(binding.get("controlId", "")).lower() not in widget_ids
                    or not binding.get("propertyName") or not binding.get("variableId")):
                errors.append(f"{file.name}: invalid page binding controlId/propertyName/variableId")
    if deep:
        validate_hosted_page_graph(hosted_pages, errors, warnings)
    if str(manifest.get("homePageId", "")).casefold() not in page_ids:
        errors.append("homePageId does not resolve to a page")
    return {"success": not errors, "level": "offline-deep" if deep else "offline-basic",
            "pages": len(page_ids), "widgets": widget_count, "devices": len(devices),
            "errors": errors, "warnings": warnings, "nativeValidationExecuted": False,
            "pictureReferencesVerified": catalog_picture_names is not None
            and not any(source.startswith("@") for source in references)}


def validate_hosted_page_graph(pages, errors, warnings):
    """Check hosted-page identities/cycles; ordinary navigation is not embedding."""
    graph = {code: set() for code in pages}
    for code, (filename, page) in pages.items():
        for widget in page.get("widgets", []):
            if not isinstance(widget, dict) or not isinstance(widget.get("props", {}), dict):
                continue
            kind, props = widget.get("widgetType"), widget.get("props", {})
            context = f"{filename}/{widget.get('widgetId')}"
            targets = []
            if kind == "tab":
                entries = props.get("value", [])
                if not isinstance(entries, list):
                    errors.append(context + ": tab.value must be a native page-entry array; a value/Count wrapper or other non-array value is not read by the runtime. Preserve every entry when explicitly correcting this shape")
                    continue
                for index, entry in enumerate(entries):
                    if not isinstance(entry, dict):
                        errors.append(context + f": tab.value[{index}] must be a page-entry object")
                        continue
                    targets.append((f"tab.value[{index}].id", entry.get("id"), entry.get("visible") is False))
            elif kind in ("ui_list", "list_view"):
                for key in ("templateUiCode", "titleTemplateUiCode"):
                    target = props.get(key, "")
                    if target != "":
                        targets.append((key, target, False))
            for field, target, hidden in targets:
                if not isinstance(target, str) or not target.strip():
                    errors.append(context + ": " + field + " must name a nonempty existing page ui_code")
                    continue
                target_code = target.strip().casefold()
                if target_code not in pages:
                    message = context + ": " + field + f" refers to missing page {target!r}"
                    (warnings if hidden else errors).append(message)
                elif not hidden:
                    graph[code].add(target_code)
    # Iterative DFS avoids recursion failure on legitimate deep, acyclic projects.
    colors = {}
    for start in sorted(graph):
        if colors.get(start):
            continue
        colors[start] = 1
        path, stack = [start], [iter(sorted(graph[start]))]
        while stack:
            target = next(stack[-1], None)
            if target is None:
                colors[path.pop()] = 2
                stack.pop()
            elif colors.get(target) == 1:
                cycle = path[path.index(target):] + [target]
                errors.append("Hosted page embedding cycle: " + " -> ".join(cycle)
                              + "; runtime re-entry guard can leave the nested page blank")
            elif not colors.get(target):
                colors[target] = 1
                path.append(target)
                stack.append(iter(sorted(graph[target])))


def native_pipe_join_check(native, required=False):
    """Use native resolved endpoints, never infer positions from normalized tables."""
    details = native.get("details") if isinstance(native, dict) else None
    checks = details.get("checks") if isinstance(details, dict) else None
    entry = checks.get("pipeConnectionGeometry") if isinstance(checks, dict) else None
    evidence = entry.get("evidence") if isinstance(entry, dict) else None
    available = isinstance(evidence, dict) and type(evidence.get("complete")) is bool
    complete = evidence["complete"] if available else False
    passed = available and complete and entry.get("passed") is True
    result = {"required": required, "available": available, "complete": complete,
              "passed": passed if available else None,
              "scope": "Native resolved page/world endpoints; not animation, flow simulation or PLC verification."}
    if required and not passed:
        result["error"] = ("Designer did not provide resolved pipe geometry evidence; update the designer or omit the explicit join requirement."
                           if not available else "Declared pipe joins are not fully resolved/aligned; inspect pipeConnectionGeometry pages/diagnostics in the native report.")
    return result


def initialize_project(source, target, into_workspace=False):
    if not target.exists():
        shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        return
    if not into_workspace:
        raise ValueError("Target already exists; choose a new project directory or use --into-workspace for an empty AI workspace")
    if not target.is_dir():
        raise ValueError("Workspace must be a directory")
    entries = list(target.iterdir())
    if any(entry.name not in (".tn-ai", ".git") or not entry.is_dir() for entry in entries):
        raise ValueError("Workspace contains source/user files; use incremental editing instead of init")
    files = [file for file in source.rglob("*") if file.is_file()
             and "__pycache__" not in file.parts and file.suffix != ".pyc"]
    targets = [(file, target / file.relative_to(source)) for file in files]
    if any(destination.exists() for _, destination in targets):
        raise ValueError("Template would overwrite an existing workspace file")
    for file, destination in targets:
        destination.parent.mkdir(parents=True, exist_ok=True)
        if not destination.parent.resolve().is_relative_to(target):
            raise ValueError("Workspace path escapes project directory")
        # Exclusive creation preserves user files even if another writer races us.
        with file.open("rb") as original, destination.open("xb") as output:
            shutil.copyfileobj(original, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="Copy the bundled starter without TN software")
    init.add_argument("directory", type=Path)
    init.add_argument("--into-workspace", action="store_true",
                      help="Initialize an existing empty directory, preserving .tn-ai/.git metadata; refuse source/user files")
    templates = {"starter": SKILL / "assets/starter"}
    templates.update({path.name: path for path in (SKILL / "assets/examples").iterdir()
                      if path.is_dir() and (path / "project.tnp").is_file()})
    init.add_argument("--template", choices=sorted(templates), default="starter",
                      help="Copy a complete self-contained example, preserving its demo safety boundaries")
    commands.add_parser("list-templates", help="List the bundled complete project examples")
    offline = commands.add_parser("check", help="Deep portable checks; accepts project.tnp or its directory")
    offline.add_argument("project", type=Path, help="project.tnp file or a directory containing it")
    offline.add_argument("--basic", action="store_true", help="Skip catalog compatibility checks")
    verify = commands.add_parser("verify", help="Use the designer's native quality command")
    verify.add_argument("project", type=Path)
    verify.add_argument("--designer", type=Path,
                        default=Path(os.environ["TN_HMI_DESIGNER_PATH"]) if os.environ.get("TN_HMI_DESIGNER_PATH") else None)
    verify.add_argument("--output", type=Path, required=True)
    verify.add_argument("--build", action="store_true")
    verify.add_argument("--require-pipe-joins", action="store_true",
                        help="Require native resolved alignment of declared joins; old designers without evidence fail explicitly")
    verify.add_argument("--timeout", type=int, default=180)
    preview = commands.add_parser("preview", help="Wait for a headless native export; never open the normal designer")
    preview.add_argument("page", type=Path)
    preview.add_argument("--designer", type=Path, default=Path(os.environ["TN_HMI_DESIGNER_PATH"]) if os.environ.get("TN_HMI_DESIGNER_PATH") else None)
    preview.add_argument("--output", type=Path, required=True)
    preview.add_argument("--timeout", type=int, default=90)
    args = parser.parse_args()
    if args.command == "init":
        target = args.directory.resolve()
        initialize_project(templates[args.template], target, args.into_workspace)
        result = {"success": True, "project": str(target / "project.tnp"), "template": args.template,
                  "warning": "Example business parameters are demonstrations, not production settings. Review requested targets, IDs, addresses, permissions and enabled flags before delivery."}
    elif args.command == "list-templates":
        result = {"success": True, "templates": [{"name": name, "source": str(path.relative_to(SKILL)),
                   "readme": str((path / "README.md").relative_to(SKILL)) if (path / "README.md").is_file() else None}
                  for name, path in sorted(templates.items())]}
    elif args.command == "check":
        result = check(resolve_manifest_argument(args.project), deep=not args.basic)
    elif args.command == "preview":
        page = args.page.resolve(strict=True)
        if page.suffix.casefold() != ".tui" or args.designer is None:
            raise ValueError("preview requires a .tui and --designer or TN_HMI_DESIGNER_PATH")
        designer = args.designer.resolve(strict=True)
        output = args.output.resolve() / ("preview-" + uuid.uuid4().hex[:12])
        output.mkdir(parents=True, exist_ok=False)
        process = subprocess.run([str(designer), "--export-ui-image", str(page),
                                  "--export-ui-output", str(output)], cwd=page.parent,
                                 capture_output=True, timeout=args.timeout)
        (output / "stdout.log").write_bytes(process.stdout)
        (output / "stderr.log").write_bytes(process.stderr)
        native = {}
        for line in process.stdout.decode("utf-8-sig", errors="replace").splitlines():
            try:
                item = json.loads(line)
                if isinstance(item, dict) and "success" in item:
                    native = item
            except ValueError:
                pass
        image = Path(native.get("imagePath", "")) if native.get("imagePath") else None
        present = bool(image and image.is_file() and image.resolve().is_relative_to(output))
        result = {"success": process.returncode == 0 and native.get("success") is True and present,
                  "exitCode": process.returncode, "level": "designer-static-preview", "output": str(output),
                  "native": native, "imagePath": str(image) if present else None,
                  "imageSha256": hashlib.sha256(image.read_bytes()).hexdigest() if present else None,
                  "instruction": "Read imagePath with the image-capable read tool once. This is static rendering, not runtime/PLC verification."}
        (output / "preview-result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    else:
        project = resolve_manifest_argument(args.project)
        if args.designer is None:
            raise ValueError("verify requires --designer or TN_HMI_DESIGNER_PATH; offline generation/checking do not require a designer")
        designer = args.designer.resolve(strict=True)
        # A fresh directory prevents stale reports from producing false success.
        output = args.output.resolve() / ("run-" + uuid.uuid4().hex[:12])
        output.mkdir(parents=True)
        report = output / "report.json"
        command = [str(designer), "--agent-quality-project", str(project),
                   "--agent-quality-report", str(report),
                   "--agent-quality-render-output", str(output / "pages")]
        if args.build:
            command += ["--agent-quality-build-output", str(output / "project.xdp")]
        else:
            command += ["--agent-quality-no-build"]
        process = subprocess.run(command, cwd=project.parent, timeout=args.timeout,
                                 capture_output=True)
        (output / "stdout.log").write_bytes(process.stdout)
        (output / "stderr.log").write_bytes(process.stderr)
        native = read_json(report) if report.is_file() else {}
        pipe_geometry = native_pipe_join_check(native, args.require_pipe_joins)
        result = {"success": process.returncode == 0 and native.get("success") is True
                            and (not args.require_pipe_joins or pipe_geometry["passed"] is True),
                  "exitCode": process.returncode, "report": str(report),
                  "designerSha256": hashlib.sha256(designer.read_bytes()).hexdigest(),
                  "level": "designer-native", "details": native, "pipeGeometry": pipe_geometry}
        (output / "verification.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["success"] else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, AttributeError,
            subprocess.TimeoutExpired) as error:
        print(json.dumps({"success": False, "error": str(error)}, ensure_ascii=False))
        sys.exit(1)
