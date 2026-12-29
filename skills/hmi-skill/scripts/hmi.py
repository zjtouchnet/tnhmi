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


class _PageStrings(dict):
    """Share only short immutable strings for the lifetime of one page scan."""
    def __missing__(self, text):
        if len(self) < 512 and len(text) <= 64:
            self[text] = text
        return text


def strict_json_loads(text, *, strings=None):
    def reject_constant(value):
        raise ValueError("Non-JSON numeric constant: " + value)
    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key: " + key)
            if strings is not None:
                key = strings[key]
                if type(value) is str and len(value) <= 64:
                    value = strings[value]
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


def readable_background(root, source):
    """Only page backgrounds may refer to a project asset instead of the gallery."""
    relative = source.replace("\\", "/")
    if not relative.startswith("assets/") or ".." in relative.split("/"):
        return False
    try:
        target = project_path(root, relative)
        if (not target.is_relative_to(root / "assets") or (root / relative).is_symlink()
                or not target.is_file() or not 0 < target.stat().st_size <= 16 * 1024 * 1024):
            return False
        with target.open("rb") as stream:
            return bool(stream.read(1))
    except (ValueError, OSError, RuntimeError):
        return False


def resolve_manifest_argument(path):
    resolved = path.resolve(strict=True)
    if resolved.is_dir():
        from hmi_tasks import manifest_candidates
        candidates = manifest_candidates(resolved)
        if len(candidates) != 1:
            raise ValueError("Specify exactly one .tnp file for this workspace")
        return candidates[0]
    return resolved


def project_sources(argument, *, staged=None):
    if argument.is_symlink():
        raise ValueError("Specify the actual project directory or manifest, not a link")
    manifest_path = resolve_manifest_argument(argument)
    if manifest_path.suffix.lower() != ".tnp" or manifest_path.is_symlink():
        raise ValueError("Expected one regular .tnp file")
    root = manifest_path.parent
    observed = {}

    def source(path, *, checked_raw=None):
        if checked_raw is None and (path.is_symlink() or path.resolve() != path or not path.is_file()):
            raise ValueError("Expected a regular project file: " + str(path))
        # During request undo, inspect callers after their own inverse edits.
        # Keep removed page definitions available for page-scoped lookup.
        raw = staged.get(path) if staged else checked_raw
        if raw is None:
            raw = b"" if staged and path in staged and path.suffix.lower()==".lua" else path.read_bytes()
        if path.suffix.lower() == ".lua":
            document, digest = raw, hashlib.sha256(raw).hexdigest()
        else:
            from sequence_cache import decode_json
            document, digest = decode_json(raw, strict_json_loads)
        if observed.setdefault(path, digest) != digest:
            raise ValueError("Source changed during inspection. Read the target again")
        return {"path": path.relative_to(root).as_posix(), "sha256": digest}, document

    entry, manifest = source(manifest_path)
    from hmi_tasks import project_key
    entry["projectKey"] = project_key(manifest_path)
    if type(manifest.get("schemaVersion")) is not int or manifest["schemaVersion"] != 1:
        raise ValueError("Unsupported project schemaVersion")
    pages = project_path(root, manifest["paths"]["pages"])
    devices = project_path(root, manifest["paths"]["devices"])
    if not pages.is_dir() or not devices.is_dir():
        raise ValueError("Missing pages or devices directory")
    return root, entry, manifest, pages, devices, source


def _weintek_report(path, manifest_path, entry, project_id, offset, limit):
    """Read the native conversion summary. Never follow paths embedded in a report."""
    from hmi_tasks import MAX_BYTES, regular
    with regular(path).open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Import report exceeds 8 MiB")
    try:
        report = strict_json_loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError) as exc:
        raise ValueError("Invalid import report JSON") from exc
    if not isinstance(report, dict) or report.get("evidenceLevel") != "rea-guided-source-project-reader":
        raise ValueError("Expected a native Weintek conversion report")
    if report.get("projectCreated") is not True or report.get("success") is not True:
        raise ValueError("Import report does not confirm project creation")
    if report.get("losslessVerified") is not False or type(report.get("partialSourceCatalog")) is not bool:
        raise ValueError("Invalid Weintek report fidelity flags")
    status = "created-partial-source" if report["partialSourceCatalog"] else "created-with-unverified-semantics"
    if report.get("conversionStatus") != status:
        raise ValueError("Inconsistent Weintek conversion status")
    if not isinstance(report.get("outputPath"), str) or not report["outputPath"].strip():
        raise ValueError("Missing import report outputPath")
    same_path = Path(report["outputPath"]) == manifest_path
    # sourceSha256 identifies the original .emtp/.cmtp, not the resulting TN project.
    if "outputProjectId" in report or "outputManifestSha256" in report:
        digest = report.get("outputManifestSha256")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("Invalid import report outputManifestSha256")
        if not isinstance(project_id, str) or not project_id.strip() or report.get("outputProjectId") != project_id:
            raise ValueError("Import report project ID mismatch")
        if digest == entry["sha256"]:
            match = "manifestMatched"
        elif same_path:
            match = "manifestChanged"
        else:
            raise ValueError("Import report target path and manifest hash both differ")
    elif same_path:
        match = "pathOnly"
    else:
        raise ValueError("Cannot associate this import report with the selected project")

    counts = {}
    for key in ("skippedObjectCount", "partialObjectCount", "unverifiedObjectCount"):
        count = report.get(key)
        if key in report and (type(count) is not int or count < 0):
            raise ValueError("Invalid import report " + key)
        counts[key] = count
    # The converter forwards only selected diagnostics. Their number is not
    # an object count, and an unverified object may have no exported location.
    categories = {
        "SOURCE_CONTROL_VISUAL_UNMAPPED": "skipped",
        "SOURCE_PROJECT_PARTIAL": "skipped",
        "SOURCE_CONTROL_VISUAL_PARTIAL": "partial",
        "SOURCE_PICTURE_VISUAL_INCOMPLETE": "partial",
        "SOURCE_HOME_UNREAD": "needsReview",
        "SOURCE_PAGE_UNDERLAY_UNREAD": "needsReview",
        "SOURCE_DEFERRED_PICTURE_SAVE_FAILED": "needsReview",
    }
    diagnostics = report.get("diagnostics")
    if not isinstance(diagnostics, list):
        raise ValueError("Expected an import report diagnostics array")
    rows = []
    for index, item in enumerate(diagnostics):
        code = item.get("code") if isinstance(item, dict) else None
        if not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,96}", code):
            raise ValueError("Invalid import diagnostic at index %d" % index)
        row = dict(index=index, code=code, category=categories.get(code, "unknown"))
        for key in ("pageId", "sourceRecordIndex", "nativeType", "sourcePageId", "fallbackPageId",
                    "targetPageId", "sourceOffset", "payloadOffset"):
            if key in item:
                if type(item[key]) is not int:
                    raise ValueError("Invalid import diagnostic %d field %s" % (index, key))
                if item[key] >= 0:
                    row[key] = item[key]
        for key in ("gifInitialFrameOnly", "jpegColorKeyMayDiffer", "statePreviewVariantsUnmapped"):
            if key in item:
                if type(item[key]) is not bool:
                    raise ValueError("Invalid import diagnostic %d field %s" % (index, key))
                row[key] = item[key]
        if offset <= index < offset + limit:
            rows.append(row)
    end = offset + len(rows)
    return dict(format="weintek", sha256=hashlib.sha256(raw).hexdigest(), association=match,
                outputPathMatches=same_path, losslessVerified=False, partialSourceCatalog=report["partialSourceCatalog"],
                counts=counts, diagnostics=rows, total=len(diagnostics), nextOffset=end if end < len(diagnostics) else None,
                coverage="Historical conversion diagnostics only. Locations may be incomplete. Current pages, scripts and devices are unverified.")


def inspect_project(argument, offset=0, limit=24, *, import_report=None):
    """Locate source files without returning scripts, point tables or connection values."""
    if offset < 0 or not 1 <= limit <= 100:
        raise ValueError("Require offset >= 0 and limit between 1 and 100")
    root, entry, manifest, pages, devices, source = project_sources(argument)
    # Discover empty move targets in the same walk as the page files. Folder
    # pagination must not shift source offsets used by existing inspections.
    folders, page_files = [], []
    def fail_walk(error):
        raise error
    for directory, names, filenames in os.walk(pages, onerror=fail_walk):
        parent = Path(directory)
        children = [parent / name for name in names]
        children = [p for p in children if not p.is_symlink() and p.resolve() == p]
        names[:] = [p.name for p in children]
        folders.extend(p.relative_to(root).as_posix() for p in children)
        page_files.extend(parent / name for name in filenames if Path(name).match("*.tui"))
    folders.sort()
    folder_end = offset + limit
    files = sorted(page_files) + sorted(devices.glob("*.json"))
    items = []
    for path in files[offset:offset + limit]:
        item, data = source(path)
        if path.suffix.lower() == ".tui":
            lua = path.with_suffix(".lua")
            item.update(pageId=data["ui_code"], widgets=len(data.get("widgets", [])),
                        lua=source(lua)[0] if lua.exists() else None)
            state_path = root / ".tn-ai" / "templates" / (path.stem.casefold()+".json")
            if state_path.is_file():
                meta, state = source(state_path)
                if state.get("projectId") == manifest["projectId"] and state.get("pageId") == data["ui_code"]:
                    snapshot = state.get("snapshot")
                    changed = None
                    if (isinstance(snapshot, dict) and snapshot.get("pagePath") == path.relative_to(pages).as_posix()
                            and all(re.fullmatch(r"[a-f0-9]{64}", str(snapshot.get(k))) for k in ("pageSha256", "luaSha256"))):
                        changed = [name for name, current in (("page", item), ("lua", item["lua"]))
                                   if not current or current["sha256"] != snapshot[name + "Sha256"]]
                    item["inheritance"] = dict(template=state["template"], version=state["version"],
                                               overrides=len(state["overrides"]), changedSinceSync=changed, metadata=meta)
        else:
            item.update(deviceId=data["deviceId"], points=len(data.get("points", [])))
        item["displayName"] = data.get("displayName", "")
        items.append(item)
    end = offset + len(items)
    result = {"success": True, "manifest": entry, "projectId": manifest["projectId"],
              "schemaVersion": manifest["schemaVersion"],
              "paths": {"pages": pages.relative_to(root).as_posix(),
                        "devices": devices.relative_to(root).as_posix()},
              "pageFolders": folders[offset:folder_end],
              "nextFolderOffset": folder_end if folder_end < len(folders) else None,
              "homePageId": manifest["homePageId"], "sources": items, "total": len(files),
              "nextOffset": end if end < len(files) else None}
    if import_report is not None:
        path = root / entry["path"]
        result["importReport"] = _weintek_report(import_report, path, entry, manifest["projectId"], offset, limit)
        source(path)  # Reject a manifest replaced while inspecting the report.
    return result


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


# Reuse predicates across fields. Always test the current value, including
# staged changes and numeric camera exceptions, without caching widget data.
_CATALOG_TYPES = {
    "string": lambda v: isinstance(v, str),
    "boolean": lambda v: isinstance(v, bool),
    "integer": lambda v: type(v) is int,
    "number": finite_number,
    "array": lambda v: isinstance(v, list),
    "object": lambda v: isinstance(v, dict),
    "null": lambda v: v is None,
}


def matches_catalog_type(value, expected):
    predicate = _CATALOG_TYPES.get(expected)
    return predicate is None or predicate(value)


def catalog_type_differences(widget, fields):
    for field in fields:
        components = field.get("pathComponents", [])
        exists, actual = value_at_path(widget, components)
        expected = field.get("type")
        # Scene3DData::readCamera reads floats even for whole-number defaults.
        if (expected == "integer" and widget.get("widgetType") == "scene3d"
                and len(components) == 4 and components[:3] == ["props", "scene3d", "camera"]
                and components[3] in ("yaw", "pitch", "zoom", "minZoom", "maxZoom")):
            expected = "number"
        if exists and not matches_catalog_type(actual, expected):
            yield ".".join(components), expected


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


def _picture_fields(value, path, *keys):
    if isinstance(value, dict):
        for key in keys:
            source = value.get(key)
            if isinstance(source, str) and source.strip():
                yield f"{path}.{key}", source.strip()


def _picture_rows(rows, path, key):
    if isinstance(rows, list):
        for index, row in enumerate(rows):
            if isinstance(row, dict):
                item = f"{path}[{index}]"
                yield from _picture_fields(row, item, key)
                if key == "img":
                    yield from _picture_rows(row.get("children"), item + ".children", key)


def picture_references(value, path="props", widget_type=""):
    """Mirror ProjectStorage::collectWidgetCompiledResources, including embedded icons."""
    if not isinstance(value, dict):
        return
    if widget_type not in ("pdf", "cad", "web", "map_view", "video", "inference"):
        yield from _picture_fields(value, path, "imageSource")
        yield from _picture_rows(value.get("imageStates"), path + ".imageStates", "imageSource")
    yield from _picture_fields(value, path, "fallbackImageSource", "iconSource")
    icon = value.get("iconSource")
    if isinstance(icon, dict):
        yield from _picture_fields(icon, path + ".iconSource", "image", "imageSource", "fallbackImageSource")
        yield from _picture_rows(icon.get("imageStates"), path + ".iconSource.imageStates", "imageSource")
    yield from _picture_fields(value.get("treeIcons"), path + ".treeIcons", "folder", "child")
    yield from _picture_rows(value.get("nodes"), path + ".nodes", "img")
    yield from _picture_rows(value.get("buttons"), path + ".buttons", "image")
    animations = value.get("animations")
    switch = animations.get("image_switch") if isinstance(animations, dict) else None
    if isinstance(switch, dict):
        enabled = switch.get("enabled")
        if isinstance(enabled, str):  # QVariant::toBool for persisted string values
            enabled = enabled.lower() not in ("", "0", "false")
        params = switch.get("params")
        if enabled and isinstance(params, dict):
            end_key = "endImageSource" if "endImageSource" in params else "imageSource"
            yield from _picture_fields(params, path + ".animations.image_switch.params", "startImageSource", end_key)


def _toolbar_picture_aliases(toolbar_images, catalog):
    """Only toolbar buttons can use a reserved alias, after an exact miss in all libraries."""
    from picture_db import database_path, registered_names
    aliases = {}
    for _, source in toolbar_images:
        name = source.lstrip("@").strip()
        if catalog.get(name, (None,))[0] != "missing" or not re.fullmatch(r"com_tool_[a-z0-9_]+[.]png", name.casefold()):
            continue
        stem = name[:-4].casefold()
        aliases[name] = {"com_tool_debug": "debug_base.svg", "com_tool_save": "legacy_user_om_tool_save_static.svg"}.get(
            stem, f"legacy_user_{stem}_static.svg")
    if not aliases:
        return {}
    system = database_path()
    if not system:
        return {}
    exact = set()
    registered_names(aliases.values(), system, exact_names=exact)
    return {key: ("system", system) for key, alias in aliases.items() if alias in exact}


def common_picture_file_names(references, root):
    from picture_db import resolve_references
    return resolve_references(root, references)


def validate_picture_reference(reference, location, catalog_names, errors, warnings):
    """Enforce the source-project contract: DB basename, never an assets/path value."""
    value = reference.strip()
    database_name = value.lstrip("@").strip()
    if (not database_name or database_name in (".", "..") or ":" in database_name
            or "/" in database_name or "\\" in database_name):
        errors.append(location + ": picture reference must be a common_pic short file name, not a path")
        return
    key = database_name
    if catalog_names is None:
        origin = "unverified"
    elif isinstance(catalog_names, dict):
        origin = catalog_names.get(key, ("missing", None))[0]
    else:
        origin = "system" if key in catalog_names else "missing"
    if origin == "unverified":
        warnings.append(location + ": picture existence was not verified; configure the actual hmi_picture database")
    elif origin == "missing":
        errors.append(location + ": picture short file name is not registered in the actual hmi_picture database: " + database_name)
    elif origin == "caseMismatch":
        errors.append(location + ": picture file name case does not match the registered name: " + database_name)
    elif origin == "conflict":
        errors.append(location + ": different images share this name in the system and user galleries: " + database_name)
    elif origin == "userOnly":
        warnings.append(location + ": only in the local user gallery. Save with the designer to include it in "
                        "resources/hmi_picture_custom.db before transfer: " + database_name)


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


def effective_device_enabled(device):
    """Match SourceDeviceStorage featureFlags.toInt(enabled.toBool(true))."""
    flags = device.get("featureFlags")
    if (type(flags) in (int, float) and integral_numeric_value(flags) is not None
            and -2147483648 <= flags <= 2147483647):
        return flags != 0
    return device.get("enabled") is not False


def staged_page_paths(pages_dir, staged):
    paths = set(pages_dir.rglob("*.tui"))
    for path, content in (staged or {}).items():
        if path.suffix.lower() == ".tui" and path.is_relative_to(pages_dir):
            if content is None:
                paths.discard(path)
            else:
                paths.add(path)
    return paths


def page_order_targets(order, pages_dir, paths):
    """Match SourceProjectStorage's relative filenames, including the .tui suffix."""
    if not isinstance(order, list):
        raise ValueError("settings.pageOrder must be an array of relative .tui paths")
    available = {p.relative_to(pages_dir).as_posix().casefold(): p for p in paths}
    selected = set()
    for index, item in enumerate(order):
        key = item.replace("\\", "/").casefold() if isinstance(item, str) else ""
        if not key.endswith(".tui") or ":" in key or key not in available:
            raise ValueError(f"settings.pageOrder[{index}] must name an existing .tui relative to paths.pages")
        if available[key] in selected:
            raise ValueError(f"settings.pageOrder[{index}] repeats a page")
        selected.add(available[key])
    return selected


def check(manifest_path, deep=True, staged=None, *, new_design=None, summarize_pages=None):
    import sequence_cache

    reuse = sequence_cache.active()
    source_keys = {}

    def decode_source(path, content):
        document, source_keys[path] = sequence_cache.decode_json(content, strict_json_loads)
        return document

    def read_source(path, strings=None):
        if staged is not None and path in staged:
            if reuse:
                return decode_source(path, staged[path])
            return strict_json_loads(staged[path].decode("utf-8-sig"))
        if reuse:
            return decode_source(path, path.read_bytes())
        if strings is not None:
            return strict_json_loads(path.read_text(encoding="utf-8-sig"), strings=strings)
        return read_json(path)

    errors = []
    warnings = []
    root = manifest_path.parent
    manifest = read_source(manifest_path)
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
    if isinstance(build, dict) and "buildOutput" in build:
        warnings.append("build.buildOutput is ignored and may be removed on save. "
                        "Check paths.buildOutput before changing the output target.")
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
    # Read each used field catalog once per check, including after refresh.
    fields_by_file = {}
    if not known_types:
        errors.append("Skill control catalog missing; use the complete packaged skill")
    from project_references import point_access
    devices = {}
    device_capabilities = {}
    project_point_owners = {}
    staged_local = None
    device_paths = set(devices_dir.glob("*.json"))
    for path, content in (staged or {}).items():
        if path.parent == devices_dir and path.suffix.lower() == ".json":
            if content is None:
                device_paths.discard(path)
            else:
                device_paths.add(path)
    for file in sorted(device_paths):
        device = read_source(file)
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
        if device_key == "0" and staged and file in staged:
            staged_local = file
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
                if driver_id == "custom_lua" and "lua_script" in ext:
                    from custom_lua_device import capability as script_capability
                    capability = script_capability(device, errors)
                else:
                    capability = device_capability(driver_id, model, interface_name)
                device_capabilities[device_key] = capability
                if capability is None:
                    if driver_id != "custom_lua" or "lua_script" not in ext:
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
                if not isinstance(connection, dict):
                    errors.append(f"{file.name}: connection must be an object")
                    connection = {}
                port = connection.get("port")
                if type(port) is not int or not 1 <= port <= 65535:
                    errors.append(f"{file.name}: TCP port must be an integer from 1 to 65535")
                enabled = effective_device_enabled(device)
                # ipAddress.toString(host) keeps an explicit empty string.
                address = connection.get("ipAddress")
                if not isinstance(address, str):
                    address = connection.get("host")
                if not nonempty_string(address):
                    if enabled:
                        errors.append(f"{file.name}: enabled Ethernet device requires connection.ipAddress")
                    else:
                        warnings.append(f"{file.name}: device_endpoint_pending: disabled draft needs connection.ipAddress before activation. No communication tested.")
                elif (isinstance(ext, dict) and nonempty_string(ext.get("tcp_ip"))
                      and ext["tcp_ip"] != address):
                    errors.append(f"{file.name}: connection.ipAddress and extProperties.tcp_ip must match")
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
                elif point_access(point) in ("write", "readWrite") and "w" not in segment_row[6].casefold():
                    errors.append(f"{file.name}/{point_id}: accessMode writes to a read-only segment")
                elif generic_modbus_tcp and generic_modbus_tcp_base is not None:
                    address_error = generic_modbus_tcp_address_error(
                        point.get("address"), segment_row, generic_modbus_tcp_base)
                    if address_error:
                        errors.append(f"{file.name}/{point_id}: {address_error}")
            if point.get("accessMode") not in ("read", "write", "readWrite"):
                errors.append(f"{file.name}/{point_id}: invalid accessMode")
            elif not point_access(point):
                errors.append(f"{file.name}/{point_id}: unknown fields.read_write_type")
            elif point_access(point) != point.get("accessMode"):
                warnings.append(f"{file.name}/{point_id}: fields.read_write_type overrides accessMode, effective access is {point_access(point)}")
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
    from project_monitoring import history_source_warnings, validate_monitoring
    validate_monitoring(manifest, devices, errors, validate_integer_bitfield)
    if staged_local and not errors and history.get("groups"):
        try:
            before = read_json(manifest_path) if manifest_path in staged else manifest
            previous = read_json(staged_local)
        except (OSError, ValueError):
            pass  # Repairing an unreadable original cannot establish a previous address.
        else:
            warnings.extend(history_source_warnings(before, previous, manifest, devices["0"]))
    from project_parameters import validate_parameters
    validate_parameters(manifest, devices, errors)
    simulation = root / "simulation.json"
    if simulation.exists():
        config = read_source(simulation)
        if config.get("schemaVersion") != 1 or not isinstance(config.get("simulations"), list):
            errors.append("Invalid simulation.json")
    page_ids = set()
    hosted_pages = {}
    widget_count = 0
    page_paths = staged_page_paths(pages_dir, staged)
    strings = _PageStrings() if len(page_paths) > 1 and not reuse and staged is None else None
    page_items = [(file, read_source(file, strings)) for file in sorted(page_paths)]
    settings = manifest.get("settings")
    if isinstance(settings, dict) and "pageOrder" in settings:
        try:
            page_order_targets(settings["pageOrder"], pages_dir, page_paths)
        except ValueError as error:
            warnings.append(str(error))
    site = settings.get("site") if isinstance(settings, dict) else None
    images = list(_picture_fields(site, "settings.site", "sys_logo", "sys_logo_icon"))
    toolbar_images = []
    for file, page in page_items:
        if not isinstance(page, dict):
            continue
        background = page.get("backgroundImage")
        if isinstance(background, str) and background.strip() and not readable_background(root, background.strip()):
            images.append((f"{file.name}: backgroundImage", background.strip()))
        if not isinstance(page.get("widgets"), list):
            continue
        for widget in page["widgets"]:
            if not isinstance(widget, dict):
                continue
            kind = str(widget.get("widgetType", "")).strip()
            for path, source in picture_references(widget.get("props"), widget_type=kind):
                target = toolbar_images if kind == "toolbar" and path.startswith("props.buttons[") else images
                target.append((f"{file.name}/{widget.get('widgetId')}: {path}", source))
    references = {source for _, source in images}
    references.update(source for _, source in toolbar_images)
    aliases = {}
    try:
        catalog_picture_names = common_picture_file_names(references, root) if references else {}
        if toolbar_images:
            aliases = _toolbar_picture_aliases(toolbar_images, catalog_picture_names)
    except (OSError, ValueError, sqlite3.Error) as error:
        catalog_picture_names = None
        errors.append("Cannot verify picture references in the configured gallery: " + str(error))
    for path, source in images:
        validate_picture_reference(source, path, catalog_picture_names, errors, warnings)
    if aliases:
        # A non-toolbar reference to the very same PNG still needs its own exact match.
        ordinary = {source.lstrip("@").strip() for _, source in images}
        catalog_picture_names.update((key, entry) for key, entry in aliases.items() if key not in ordinary)
    for path, source in toolbar_images:
        if source.lstrip("@").strip() not in aliases:
            validate_picture_reference(source, path, catalog_picture_names, errors, warnings)
    pipe_endpoint_types, pipe_endpoint_catalog_issue = (
        load_pipe_endpoint_catalog() if deep else (None, None)
    )
    picture_checks = []
    if deep:
        from project_picture_data import validate_picture_data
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
        if not isinstance(page.get("widgets"), list):
            errors.append(f"{file.name}: widgets must be an array")
            continue
        hosted_pages[normalized_page_id] = (file.name, page)
        page_key = source_keys[file] if reuse else None
        check_images = deep and (staged is None or file in staged)
        previous_widgets = {}
        if check_images and staged is not None and file.is_file():
            previous = read_json(file)
            if isinstance(previous, dict) and isinstance(previous.get("widgets"), list):
                previous_widgets = {
                    str(item.get("widgetId")).lower(): item for item in previous["widgets"]
                    if isinstance(item, dict)
                }
        widget_ids = set()
        for widget_index, widget in enumerate(page.get("widgets", [])):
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
            action_target_paths = set()
            if check_images:
                validate_picture_data(widget, previous_widgets.get(normalized_id), context, errors, warnings,
                                      picture_checks, catalog_picture_names)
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
                    fields_file = entry["fields"]
                    if fields_file not in fields_by_file:
                        fields_path = SKILL / "catalogs/controls" / fields_file
                        catalog = (decode_source(fields_path, fields_path.read_bytes()) if reuse
                                   else read_json(fields_path))
                        fields_by_file[fields_file] = (catalog.get("fields", []),
                                                       source_keys[fields_path] if reuse else None)
                    fields, fields_key = fields_by_file[fields_file]
                    if reuse:
                        differences = sequence_cache.memo(
                            "check_widget_catalog_types", (page_key, widget_index, fields_key),
                            lambda: tuple(catalog_type_differences(widget, fields)), limit=8192,
                        )
                    else:
                        differences = catalog_type_differences(widget, fields)
                    for dotted, expected in differences:
                        warnings.append(context + f": {dotted} differs from the catalog default type {expected}; "
                                        "the runtime may accept conversion, so preserve existing values and verify native behavior")
                # Reuse extraction only. Resolve the target against the current
                # device catalog and project on every check.
                if reuse:
                    targets = sequence_cache.memo(
                        "check_widget_address_targets", (page_key, widget_index),
                        lambda: tuple(address_targets(props)), limit=8192,
                    )
                else:
                    targets = address_targets(props)
                for target_path, target in targets:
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
        if deep and bindings and not errors:
            from project_bindings import page_reads
            resolved = page_reads(page, include_scene=True)
            by_path = {r["pathComponents"]:r for r in resolved}
            for row in resolved:
                if row["sourceKind"]=="invalidDescriptor":
                    warnings.append(f"{file.name}/{row['controlId']}: check EXTERNAL variableId at {row['pathComponents']}")
                if "supersededBy" not in row:
                    continue
                replacement = by_path[row["supersededBy"]]
                if replacement["sourceKind"]=="typedAlias" and replacement["node"]==row["node"]:
                    continue
                warnings.append(f"{file.name}/{row['controlId']}/{row['propertyName']}: "
                                f"read at {row['pathComponents']} superseded by {row['supersededBy']}. "
                                "Check the effective read and independent write before editing.")
    picture_summary = {}
    if references and isinstance(catalog_picture_names, dict):
        origins = {}
        for origin, _ in catalog_picture_names.values():
            origins[origin] = origins.get(origin, 0) + 1
        picture_summary["pictureReferenceCounts"] = origins
        picture_summary["pictureReferencesPortable"] = all(
            catalog_picture_names.get(s.strip().lstrip("@").strip(), ("missing",))[0]
            in ("project", "system") for s in references)
    if picture_checks:
        from project_picture_data import validate_pending
        picture_summary["pictureDataNativeChecks"] = validate_pending(picture_checks, errors, warnings)
    from project_security import validate_security
    validate_security(manifest, hosted_pages, errors, warnings)
    if deep:
        validate_hosted_page_graph(hosted_pages, errors, warnings)
        if staged:
            # event.invoke addresses a project-wide ID. Only reject newly
            # orphaned references, including callers on unchanged pages.
            from project_references import event_invocations, widget_events
            removed = set()
            for path in staged:
                if path.suffix.lower() == ".tui" and path.is_file():
                    removed.update(widget_events(read_json(path)))
            if removed:
                for _,page in hosted_pages.values():
                    removed.difference_update(widget_events(page))
            if removed:
                for filename,page in hosted_pages.values():
                    for location,event in event_invocations(page):
                        if event in removed:
                            errors.append(f"{filename}/{'.'.join(map(str,location))}: event.invoke refers to removed event {event}")
    if str(manifest.get("homePageId", "")).casefold() not in page_ids:
        errors.append("homePageId does not resolve to a page")
    if new_design is not None and not errors:
        from example_layout import join_review, port_review, review
        if new_design:
            from example_layout import rect_fill_review
            rects = rect_fill_review(page_items)
            if rects:
                picture_summary["rectFillReview"] = rects
                warnings.append("rect 保留了默认浅色填充，backgroundColor 不会改变矩形画刷。核对 rectFillReview，纯色面板请显式设置 props.fill.color 并检查文字对比度。")
            joins = join_review(page_items)
            if joins:
                picture_summary["joinReview"] = joins
                errors.append("直管互连端点相距超过 4 px。按实际接口重排，隔着阀门、过滤器或其他设备的管段应各自接到设备，不要跨设备直连。")
            gaps = port_review(page_items)
            if gaps:
                picture_summary["portReview"] = gaps
                warnings.append("请核对 portReview 中的图库管口与直管或弯头端点，修复悬空和错位。三通直连、自定义变换或预留口需结合运行截图确认。")
        matches = review(page_items)
        if matches:
            picture_summary["layoutReview"] = matches
            if new_design:
                errors.append("新建画面与技能范例布局高度相似。保留工艺约束，重新分区、布置设备和布管，勿仅改色、改名或缩放。")
    if summarize_pages is not None and not errors:
        picture_summary["staticReceipt"] = summarize_pages(page_items, manifest.get("homePageId"))
    return {**picture_summary, "success": not errors, "level": "offline-deep" if deep else "offline-basic",
            "pages": len(page_ids), "widgets": widget_count, "devices": len(devices),
            "errors": errors, "warnings": warnings, "nativeValidationExecuted": False,
            "pictureReferencesVerified": catalog_picture_names is not None and all(
                catalog_picture_names.get(s.strip().lstrip("@").strip(), ("missing",))[0]
                in ("project", "system", "userOnly") for s in references)}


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


def file_sha256(path):
    """Read large native executables and preview files without copying them into RAM."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(256 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def brief_verification(result):
    """Summarize only unambiguous passes. Keep the complete verification.json on disk."""
    if not result.get("success"):
        return result
    try:
        native = result["details"]
        details = native["details"]
        checks = details["checks"]
        if (details.get("errors") or native.get("errorCode") or result["pipeGeometry"]["passed"] is not True
                or any(c["passed"] is not True or c["satisfied"] is not True for c in checks.values())):
            return result
        evidence = {name: check["evidence"] for name, check in checks.items()}
        source = evidence["sourceValidation"]
        pages = evidence["renderAllPages"]["pages"]
        layouts = evidence["layoutBounds"]["pages"]
        pipes = evidence["pipeConnectionGeometry"]["pages"]
        if (source["diagnostics"] or not pages or len(pages) != source["pageCount"]
                or len(layouts) != len(pages) or len(pipes) != len(pages)
                or any(p["passed"] is not True or p["error"] or not p["imagePath"] for p in pages)
                or any(p["invalidWidgets"] or p["preservedSourceClippedHitAreas"] for p in layouts)
                or any(p["analysis"]["diagnostics"] or p["analysis"]["warningCount"]
                       or p["analysis"]["blockingCount"] for p in pipes)):
            return result
        summary = dict(result)
        del summary["details"]
        summary.update(summaryOnly=True, source=source,
                       requiredPassed=[k for k, c in checks.items() if c["required"] is True],
                       renderedPages=len(pages), images=[p["imagePath"] for p in pages[:3]],
                       imagesOmitted=max(0, len(pages) - 3))
        if checks["releaseBuild"]["required"] is True:
            summary["build"] = evidence["releaseBuild"]
        return summary
    except (KeyError, TypeError, AttributeError):
        # Older or partial reports need their original diagnostics.
        return result


def export_page(source, executable, destination, timeout=90, expected=None):
    page = source.resolve(strict=True)
    if page.suffix.casefold() != ".tui" or executable is None:
        raise ValueError("preview requires a .tui and --designer or TN_HMI_DESIGNER_PATH")
    designer = executable.resolve(strict=True)
    digest = file_sha256(page)
    if expected is not None and digest != expected:
        raise ValueError("Page changed after commit. Preview skipped")
    output = destination.resolve() / ("preview-" + uuid.uuid4().hex[:12])
    output.mkdir(parents=True, exist_ok=False)
    process = subprocess.run([str(designer), "--export-ui-image", str(page),
                              "--export-ui-output", str(output)], cwd=page.parent,
                             capture_output=True, timeout=timeout)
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
    unchanged = file_sha256(page) == digest
    present = bool(unchanged and image and image.is_file() and image.resolve().is_relative_to(output))
    result = {"success": process.returncode == 0 and native.get("success") is True and present,
              "pageSha256": digest, "sourceUnchanged": unchanged,
              "exitCode": process.returncode, "level": "designer-static-preview", "output": str(output),
              "native": native, "imagePath": str(image) if present else None,
              "imageSha256": file_sha256(image) if present else None,
              "instruction": "Read imagePath with the image-capable read tool once. This is static rendering, not runtime/PLC verification."}
    (output / "preview-result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def verify_project(args):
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
              "designerSha256": file_sha256(designer),
              "level": "designer-native", "details": native, "pipeGeometry": pipe_geometry}
    (output / "verification.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def preview_edits(args, receipt):
    """Preview failures do not change the outcome of an already saved round."""
    if args.designer is None:
        return {"status": "designer_unavailable"}
    expected = {Path(item["path"]):item["after"] for item in receipt["files"]}
    scripts = {Path(item["path"]).with_suffix(".tui"):item for item in receipt["files"]
               if Path(item["path"]).suffix.lower()==".lua"}

    # Switching the startup page may only edit the manifest. Include the
    # resulting page once, even when undo removed the previously visible TUI.
    homes = {}
    for row in receipt["files"]:
        if row.get("homePageSha256") and Path(row["path"]).suffix.lower()==".tnp":
            path = Path(row["homePagePaths"][row["homePageId"]])
            expected.setdefault(path,row["homePageSha256"])
            homes[path] = row

    def check_context(root, path, item):
        if path in homes:
            manifest = resolve_manifest_argument(args.project)
            if file_sha256(manifest) != homes[path]["after"]:
                raise ValueError("Project changed after the startup page was saved. Preview skipped")
        if item:
            from hmi_tasks import regular
            script = regular(root/item["path"], exists=False)
            digest = file_sha256(script) if script.exists() else None
            if digest != item["after"]:
                raise ValueError("Lua changed after commit. Preview skipped")

    pages = sorted({p.with_suffix(".tui") for p in expected if p.suffix.lower() in (".lua", ".tui")
                    and expected.get(p.with_suffix(".tui"), True) is not None})
    images = []
    for path in pages:
        try:
            root = resolve_manifest_argument(args.project).parent
            page = project_path(root, path.as_posix())
            if page != root / path:
                raise ValueError("Page path changed")
            script = scripts.get(path)
            digest = expected.get(path, script.get("pairedPageSha256") if script else None)
            check_context(root, path, script)
            result = export_page(page, args.designer, args.receipt.parent, expected=digest)
            check_context(root, path, script)
            # Older or aggregated receipts may describe a script only. The
            # static image then establishes the current page, not its revision at save.
            scope = "receiptStaticPage" if digest else "currentStaticPage"
            images.append(dict(path=path.as_posix(), success=result["success"], scope=scope, pageSha256=result["pageSha256"],
                               imagePath=result["imagePath"] if result["success"] else None, output=result["output"]))
        except (OSError, ValueError, subprocess.TimeoutExpired) as error:
            images.append(dict(path=path.as_posix(), success=False, error=str(error)))
    if not pages:
        return {"status": "no_edited_pages"}
    return {"status": "ready" if all(row["success"] for row in images) else "incomplete", "pages": images}


def pending_file_edit(args):
    """A partially published batch cannot be used as a verified project snapshot."""
    if (not hasattr(args, "project") or args.command == "recover"
            or (args.command in ("workflow", "sequence") and getattr(args, "action", None) == "recover")):
        return None
    # Qt keys its journal by the absolute spelling used to open the project.
    # Resolving a Windows SUBST drive first loses the designer's transaction.
    root = Path(os.path.abspath(args.project))
    if not root.is_dir():
        root = root.parent
    if not os.path.lexists(root / ".hmi-task.lock"):
        from file_recovery import native_busy
        if any(native_busy(path) for path in dict.fromkeys((root, root.resolve()))):
            return dict(success=False, code="project_busy", state="designerWritePending", nextPlan=None,
                        automaticReplay=False, error="Designer transaction in progress or interrupted.",
                        nextAction="Wait for the designer. If interrupted, reopen the project in the designer for recovery.")
        return None
    result = dict(success=False, code="project_busy", state="writePending", nextPlan=None,
                  automaticReplay=False, error="Project save in progress or interrupted. Preserve the lock.",
                  nextAction="Wait for the writer. If interrupted, inspect with hmi.py recover <project> --receipt <output receipt>.")
    if getattr(args, "request_dir", None):
        # Suggest only grouped output names. Never display journal contents or infer ownership.
        from hmi_tasks import regular
        folder = regular(args.request_dir, exists=False)
        if folder.is_dir() and not folder.is_relative_to(root.resolve()) and not folder.is_relative_to(SKILL):
            result["candidateReceipts"] = sorted(
                p.name.removesuffix(".recovery.json") for p in folder.glob("*.recovery.json")
                if re.fullmatch(r"(?:[0-9]{4}\.receipt|request\.undone|handoff-[0-9a-f]{32})\.json\.recovery\.json",p.name)
            )[:8]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    # Avoid loading workbook and mesh parsers for ordinary 2D operations.
    scene_command = None
    for name, description in (
        ("scene-kit", "Assemble industrial parts and a modeling draft for Blender review"),
        ("scene-kit-review", "Inspect native Blender jobs and compare four reimported views"),
        ("scene-sources", "Reconcile visual observations and asset lists"),
        ("scene-create", "Build a new editable scene from a spreadsheet, layout and site photographs"),
        ("scene-iteration", "Render, compare and refine photo assemblies with resumable visual decisions"),
        ("scene-photo", "Recognize a photo silhouette and build an editable local GLB"),
        ("scene-compose", "Build a new native scene project from an inventory and GLB models"),
        ("scene-review", "Review scene resources and compare a saved project with its baseline"),
        ("scene-replay", "Review a snapshot or replay recorded inputs, commands and controls offline"),
    ):
        sub = commands.add_parser(name, help=description)
        if sys.argv[1:2] == [name]:
            scene_command = __import__(name.replace("-", "_"))
            scene_command.add_arguments(sub)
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
    inspect = commands.add_parser("inspect", help="List page/device IDs, paths and source hashes, without a designer")
    inspect.add_argument("--import-report", type=Path, help="Check a saved Weintek conversion report against this project")
    refs = commands.add_parser("refs", help="Find point, device, page or page-scoped widget usages")
    trace_cmd = commands.add_parser("trace", help="Trace one control to actions, Lua, points and possible feedback")
    trace_cmd.add_argument("--page", required=True, help="Page ui_code")
    trace_cmd.add_argument("--widget", required=True, help="Exact widgetId on that page")
    project_help = "Explicit .tnp file or a directory containing exactly one .tnp file"
    impact = commands.add_parser("impact", help="Summarize a saved project or assess a change across files")
    impact.add_argument("--device", help="Device ID, optionally qualify a point")
    impact.add_argument("--point", help="Point ID or unique name")
    impact.add_argument("--page", help="Page ui_code")
    impact.add_argument("--widget", help="Exact widgetId on --page")
    impact.add_argument("--revision", help="Require the same saved snapshot as a previous query")
    audit = commands.add_parser("audit", help="Check project-wide static links and flag ambiguous references")
    audit.add_argument("--code", help="Show only this issue code while retaining the global summary")
    audit.add_argument("--severity", choices=("error","review"), help="Limit matches, not the audit result")
    relink = commands.add_parser("relink", help="Plan a reversible batch of point reference changes without editing sources")
    relink.add_argument("--mapping-file", type=Path, required=True, help="JSON object mapping existing point IDs")
    relink.add_argument("--plan-out", type=Path, help="Write a new private apply plan outside the project")
    objects = commands.add_parser("objects", help="Find project objects and inspect typed editable fields by ID")
    objects.add_argument("project", type=Path, help=project_help)
    objects.add_argument("--kind", help="Object kind such as widget, point, history or alarm")
    objects.add_argument("--id", help="Exact object ID. Include --kind and any required scope")
    objects.add_argument("--page", help="Page ID for widgets")
    objects.add_argument("--device", help="Device ID for points")
    objects.add_argument("--search", help="Find partial names, identifiers and static caption previews")
    objects.add_argument("--impact", action="store_true",
                         help="Summarize dependencies and review items for exact targets without changing the project")
    objects.add_argument("--targets-file", type=Path, help="Inspect a JSON array of up to 16 exact targets")
    objects.add_argument("--revision", help="Pin a previous result, required when paging")
    objects.add_argument("--limit", type=int, default=12)
    objects.add_argument("--offset", type=int, default=0)
    sequence = commands.add_parser("sequence", help="Stage dependent object workflows, save or undo as one edit")
    sequence.add_argument("project", type=Path, help=project_help)
    sequence.add_argument("action", choices=("plan","advance","status","undo","recover","verify-saved"))
    sequence.add_argument("--work-dir", type=Path, required=True, help="Dedicated private folder outside the project")
    sequence.add_argument("--steps-file", type=Path, help="JSON with revision and operations or steps for plan/advance/verify-saved")
    sequence.add_argument("--plan-hash", help="Require the exact reviewed sequence")
    sequence.add_argument("--repair", action="store_true", help="Only with recover after reviewing the journal")
    sequence.add_argument("--designer", type=Path, default=Path(os.environ["TN_HMI_DESIGNER_PATH"]) if os.environ.get("TN_HMI_DESIGNER_PATH") else None)
    workflow = commands.add_parser("workflow", help="Plan, validate and commit independent task results as one round")
    workflow.add_argument("project", type=Path, help=project_help)
    workflow.add_argument("action", choices=("prepare","plan","apply","status","undo","recover","advance","verify-saved"))
    workflow.add_argument("--repair",action="store_true",help="Explicitly restore or finalize a verified interrupted workflow")
    workflow.add_argument("--work-dir", type=Path, required=True, help="Private request folder outside project and skill")
    requests = workflow.add_mutually_exclusive_group()
    requests.add_argument("--operations-file", type=Path, help="Properties, page/widget edits, read bindings or a device-only round pinned to objects revision")
    requests.add_argument("--goal", help="One objective, optionally with independent numbered steps")
    requests.add_argument("--request", action="append", help="One short subtask per flag")
    requests.add_argument("--requests-file", type=Path, help="Private JSON array of named requests with dependsOn")
    workflow.add_argument("--work-hash", help="Pin the coordinator's workflow.json for advance or verify-saved")
    workflow.add_argument("--plan-hash", help="Require this exact merged plan digest")
    workflow.add_argument("--designer",type=Path,default=Path(os.environ["TN_HMI_DESIGNER_PATH"]) if os.environ.get("TN_HMI_DESIGNER_PATH") else None)
    focus = commands.add_parser("focus", help="Find project entities and cross-page dependencies, without editing sources")
    selector = focus.add_mutually_exclusive_group()
    selector.add_argument("--request", help="Short natural-language request, used only locally")
    selector.add_argument("--device", help="Device ID, optionally qualifying --point")
    selector.add_argument("--page", help="Page code, optionally qualifying --widget")
    selector.add_argument("--list-kind", help="Page through saved definitions of one entity kind")
    selector.add_argument("--review-code", help="Page through grouped Lua review locations by code")
    focus.add_argument("--point", help="Existing point ID")
    focus.add_argument("--widget", help="Widget ID on --page")
    focus.add_argument("--depth", type=int, choices=(1,2,3), default=2)
    focus.add_argument("--cache-dir", type=Path, help="Existing private directory outside the project for incremental indexing")
    for query in (audit, relink, focus):
        query.add_argument("--revision", help="Require the exact saved revision from impact or audit")
    for query in (inspect, refs, trace_cmd, impact, audit, relink, focus):
        query.add_argument("project", type=Path, help=project_help)
        query.add_argument("--offset", type=int, default=0)
        query.add_argument("--limit", type=int, default=24)
    target = refs.add_mutually_exclusive_group(required=True)
    target.add_argument("--point", help="Point ID or unique exact name")
    target.add_argument("--device", help="Device ID")
    target.add_argument("--page", help="Page ui_code")
    refs.add_argument("--widget", help="Exact widgetId on --page")
    sync = commands.add_parser("sync", help="Synchronize shared pages, retaining local overrides")
    sync.add_argument("project", type=Path)
    recipe = sync.add_mutually_exclusive_group(required=True)
    recipe.add_argument("--changes-file", type=Path)
    recipe.add_argument("--template", help="Reapply the saved mappings of one template page")
    outputs = sync.add_mutually_exclusive_group()
    outputs.add_argument("--receipt", type=Path)
    outputs.add_argument("--request-dir", type=Path, help="Join a private request history outside the project")
    sync.add_argument("--dry-run", action="store_true")
    sync.add_argument("--checkpoint", action="store_true",
                      help="Record an already applied shared edit using --template. Never change pages or Lua")
    sync.add_argument("--designer", type=Path,
                      default=Path(os.environ["TN_HMI_DESIGNER_PATH"]) if os.environ.get("TN_HMI_DESIGNER_PATH") else None)
    history = commands.add_parser("history",help="Read the saved batches of one request without applying changes")
    history.add_argument("project",type=Path)
    history.add_argument("--request-dir",type=Path,required=True)
    history.add_argument("--details",action="store_true",help="Include per-file revisions and changed control IDs")
    recover = commands.add_parser("recover", help="Inspect an interrupted portable save or undo without replay")
    recover.add_argument("project", type=Path)
    recover.add_argument("--receipt", type=Path, required=True,
                         help="Expected output receipt, even if unfinished. Do not pass the .recovery.json file.")
    recover.add_argument("--repair", action="store_true",
                         help="Roll back an unfinished write or finalize a verified saved receipt")
    handoff = commands.add_parser("handoff",help="Share file revisions of one request with the project assistant")
    handoff.add_argument("project",type=Path)
    handoff.add_argument("--request-dir",type=Path,required=True)
    for command in ("apply", "undo"):
        edit = commands.add_parser(command, help="Apply or undo a guarded round of native file edits")
        edit.add_argument("--brief", action="store_true",
                          help="Summarize successful changes on stdout only. Keep the full saved receipt.")
        edit.add_argument("project", type=Path)
        edit.add_argument("--changes-file", type=Path, required=command == "apply",
                          help="Original plan for apply/undo. Omit for template undo.")
        outputs = edit.add_mutually_exclusive_group(required=True)
        outputs.add_argument("--receipt",type=Path)
        outputs.add_argument("--request-dir",type=Path,help="One private folder per request, plans named 0001.plan.json etc.")
        edit.add_argument("--designer", type=Path, help="Automatically preview changed pages after saving",
                          default=Path(os.environ["TN_HMI_DESIGNER_PATH"]) if os.environ.get("TN_HMI_DESIGNER_PATH") else None)
    offline = commands.add_parser("check", help="Deep portable checks for one project")
    offline.add_argument("project", type=Path, help=project_help)
    offline.add_argument("--new-design", action="store_true",
                         help="Flag near-copies of example layouts for independently designed new projects")
    offline.add_argument("--basic", action="store_true", help="Skip catalog compatibility checks")
    verify = commands.add_parser("verify", help="Use the designer's native quality command")
    verify.add_argument("project", type=Path, help=project_help)
    verify.add_argument("--designer", type=Path,
                        default=Path(os.environ["TN_HMI_DESIGNER_PATH"]) if os.environ.get("TN_HMI_DESIGNER_PATH") else None)
    verify.add_argument("--output", type=Path, required=True)
    verify.add_argument("--build", action="store_true")
    verify.add_argument("--brief", action="store_true",
                        help="Summarize clean native passes on stdout. Keep full verification.json and diagnostics")
    verify.add_argument("--require-pipe-joins", action="store_true",
                        help="Require native resolved alignment of declared joins; old designers without evidence fail explicitly")
    verify.add_argument("--timeout", type=int, default=180)
    preview = commands.add_parser("preview", help="Wait for a headless native export; never open the normal designer")
    preview.add_argument("page", type=Path)
    preview.add_argument("--designer", type=Path, default=Path(os.environ["TN_HMI_DESIGNER_PATH"]) if os.environ.get("TN_HMI_DESIGNER_PATH") else None)
    preview.add_argument("--output", type=Path, required=True)
    preview.add_argument("--timeout", type=int, default=90)
    from response_budget import add_budget_args, brief_receipt, compact, render
    for operation in (workflow, sequence):
        operation.add_argument("--brief", action="store_true",
                               help="Omit repetitive object/reference samples and transient ID lists from stdout only")
    resume = commands.add_parser("resume", help="Inspect a workflow, sequence or shared Lua checkpoint without replaying writes")
    resume.add_argument("project", type=Path, help=project_help)
    resume.add_argument("--work-dir", type=Path, required=True)
    resume.add_argument("--brief", action="store_true",
                        help="Only return bounded checkpoint facts for a read-only answer, without private identifiers")
    resume.add_argument("--shared-lua", action="store_true",
                        help="Verify the private spec.json, before.lua, after.lua, plan.json and optional receipt.json")
    resume.add_argument("--steps-file", type=Path, help="Original steps for a sequence interrupted before save")
    resume.add_argument("--work-hash", help="Expected hash of the original plan or prepared work")
    for query in (inspect, refs, trace_cmd, impact, audit, objects, focus, history, offline,
                  commands.choices["list-templates"]):
        add_budget_args(query, default_bytes=16384)
    args = parser.parse_args()
    if scene_command is not None:
        result = scene_command.run(args)
        print(compact(result))
        return 0 if result["success"] else 1
    if args.command == "resume":
        import project_resume
        report, code = project_resume.run(args.project, args.work_dir, steps_file=args.steps_file,
                                          work_hash=args.work_hash, shared_lua=args.shared_lua)
        if args.brief:
            report = project_resume.brief(report)
        print(compact(report))
        return code
    pending = pending_file_edit(args)
    if pending:
        print(render(pending, getattr(args, "max_bytes", 0), getattr(args, "cursor", None)))
        return 1
    if getattr(args,"request_dir",None):
        from request_history import RequestHistory
        journal = RequestHistory(args.project,args.request_dir)
        if args.command in ("apply","sync"):
            journal.enroll(args)
    if args.command == "init":
        target = args.directory.resolve()
        initialize_project(templates[args.template], target, args.into_workspace)
        result = {"success": True, "project": str(target / "project.tnp"), "template": args.template,
                  "warning": "Example business parameters are demonstrations, not production settings. Review requested targets, IDs, addresses, permissions and enabled flags before delivery."}
    elif args.command == "list-templates":
        result = {"success": True, "templates": [{"name": name, "source": str(path.relative_to(SKILL)),
                   "readme": str((path / "README.md").relative_to(SKILL)) if (path / "README.md").is_file() else None}
                  for name, path in sorted(templates.items())]}
    elif args.command == "inspect":
        result = inspect_project(args.project, args.offset, args.limit, import_report=args.import_report)
    elif args.command == "objects":
        from project_objects import query as object_query
        result = object_query(args)
    elif args.command == "sequence":
        from project_sequence import run
        result = run(args)
    elif args.command == "workflow":
        from project_workflow import run
        result = run(args)
    elif args.command == "focus":
        from project_focus import query as focus_query
        result = focus_query(args)
        # Warm-cache counters describe this invocation, not the engineering content.
        # A re-read must not invalidate a page solely because its index was reused.
        if args.cache_dir and args.max_bytes and isinstance(result.get("index"), dict):
            if args.cursor is not None or len(compact(result).encode("utf-8")) + 2 > args.max_bytes:
                for key in ("reused", "extracted", "removed"):
                    result["index"].pop(key, None)
    elif args.command in ("audit", "relink"):
        from project_changes import query as project_query
        result = project_query(args)
    elif args.command == "impact":
        from project_impact import analyze
        result = analyze(project_sources(args.project), args)
    elif args.command == "refs":
        from project_references import references
        result = references(project_sources(args.project), args)
    elif args.command == "trace":
        from project_trace import trace
        result = trace(project_sources(args.project), args)
    elif args.command == "history":
        result = journal.describe(args.details)
    elif args.command == "recover":
        from hmi_tasks import recover_files
        result = recover_files(args.project, args.receipt, repair=args.repair)
    elif args.command == "handoff":
        result = journal.handoff()
    elif args.command == "undo" and args.request_dir:
        if args.changes_file:
            raise ValueError("Grouped undo uses all saved plans in --request-dir")
        from request_history import undo_request
        args.receipt = journal.output
        result = undo_request(journal,check)
        if result["success"]:
            result["preview"] = preview_edits(args,result)
    elif args.command == "sync":
        from template_sync import sync
        result = sync(args, check)
        if result["success"] and result["files"] and not args.dry_run:
            result["preview"] = preview_edits(args, result)
    elif args.command == "undo" and args.changes_file is None:
        from template_sync import undo_sync
        result = undo_sync(args, check)
        if result["success"]:
            result["preview"] = preview_edits(args, result)
    elif args.command in ("apply", "undo"):
        from file_round import edit_round
        result = edit_round(args, check)
        if result["success"]:
            result["preview"] = preview_edits(args, result)
    elif args.command == "check":
        result = check(resolve_manifest_argument(args.project), deep=not args.basic,
                       new_design=args.new_design if args.new_design or not args.basic else None)
    elif args.command == "preview":
        result = export_page(args.page, args.designer, args.output, args.timeout)
    else:
        result = verify_project(args)
    if args.command in ("objects", "inspect", "impact", "focus", "audit", "check", "refs", "trace", "history", "verify"):
        result = pending_file_edit(args) or result
    if getattr(args, "brief", False):
        result = brief_verification(result) if args.command == "verify" else brief_receipt(result)
    # Only repeatable reads accept a cursor. Never replay a mutation to read its receipt.
    print(render(result, args.max_bytes, args.cursor) if hasattr(args, "max_bytes") else compact(result))
    return 0 if result["success"] else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, AttributeError,
            subprocess.TimeoutExpired) as error:
        print(json.dumps({"success": False, "error": str(error)}, ensure_ascii=False))
        sys.exit(1)
