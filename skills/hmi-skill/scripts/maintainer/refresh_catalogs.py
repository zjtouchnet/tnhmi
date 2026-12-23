"""Refresh portable knowledge from reviewed source files; no TN executable is run."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import sys

SKILL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL / "scripts"))
from maintainer.package import consumer_files

FORBIDDEN_CONTROL_TYPES = {"pipeh", "pipev"}
SHARED_BINDING_CAPABILITIES = (
    ("supportsReadBinding", "readDevice", "designer-read-binding"),
    ("supportsWriteBinding", "writeDevice", "designer-write-binding"),
)
SHARED_BINDING_FIELD_TYPES = (("type", "string"), ("length", "integer"),
                              ("bitStart", "integer"))
# Native mutation checks cover these process displays, including their typed bindings.
PUBLISHED_SHARED_BINDING_WIDGET_TYPES = {"lcd", "bit_lamp", "numeric-indicator", "switch-gauge"}
PUBLISHED_OPTIONAL_CONTROL_PATHS = {
    "bit_lamp": {"fallbackImageEnabled", "indicatorMode", "outputReverse"},
    # Published authoring contracts absent from an unconfigured widget.
    # A full schema refresh must not turn them into dedicated-only fields.
    "chart": {"chartBindings", "realtimeMaxPoints", "realtimeSampleIntervalMs"},
    "combobox": {"editable", "inputSearchMode"},
    "container": {"imageStates"},
    "date": {"displayFormat"},
    "edit": {"minimum", "maximum"},
    "grid": {"gridRecipeId", "gridRecipeSelectedOnly"},
    "label": {"borderLineStyle", "borderRadius", "borderWidth", "captionLayout", "verticalAlign"},
    "lcd": {"readExpression"},
    "line_wait": {"min", "max", "value", "fillColor", "dimColor"},
    "rect": {"borderRadius"},
    "scene3d": {"scene3d.camera.targetOffset", "scene3d.defaultView", "scene3d.modelCatalog",
                "scene3d.runtimeEditMode", "scene3d.views"},
    "slider": {"orientation", "step", "invertedAppearance"},
    "switch-gauge": {"write.algorithm"},
    "tab": {"clipHostedPage"},
    "time-gauge": {"durationHours", "frameWidth", "intervals", "majorStep", "maximum",
                   "minimum", "minorStep", "scaleLabels", "startPosition", "startTime"},
    "web": {"webBridge.allowedKeys", "webBridge.allowedOrigins", "webBridge.requireReady"},
}


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def unique_source_contracts(entries):
    """Collapse identical snapshot identities; refuse conflicting provenance."""
    contracts_by_file = {}
    for entry in entries:
        previous = contracts_by_file.get(entry["file"])
        if previous is not None and previous != entry:
            raise ValueError("Conflicting source-contract identity: " + entry["file"])
        contracts_by_file[entry["file"]] = entry
    return list(contracts_by_file.values())


def apply_control_generation_policy(catalogs):
    """Remove forbidden legacy controls from every AI generation surface."""
    forbidden = FORBIDDEN_CONTROL_TYPES
    controls = catalogs / "controls"
    for name in forbidden:
        for relative in (f"controls/{name}.schema.json", f"authoritative/{name}.json",
                         f"fields/{name}.json"):
            target = controls / relative
            if target.is_file():
                target.unlink()

    widget_types = load(catalogs / "widget-types.json")
    widget_types["types"] = [entry for entry in widget_types.get("types", [])
                             if str(entry.get("widgetType", "")).casefold() not in forbidden]
    widget_types["commands"] = [entry for entry in widget_types.get("commands", [])
                                if str(entry.get("commandKey", "")).casefold() not in forbidden
                                and str(entry.get("widgetType", "")).casefold() not in forbidden]
    save(catalogs / "widget-types.json", widget_types)

    index_file = controls / "index.json"
    index = load(index_file)
    index["controls"] = [entry for entry in index.get("controls", [])
                         if str(entry.get("type", "")).casefold() not in forbidden]
    save(index_file, index)

    coverage_file = controls / "semantic-coverage.json"
    coverage = load(coverage_file)
    coverage["controls"] = [entry for entry in coverage.get("controls", [])
                            if str(entry.get("widgetType", "")).casefold() not in forbidden]
    save(coverage_file, coverage)

    defaults_file = catalogs / "config/widget_default_props.json"
    defaults = load(defaults_file)
    type_props = defaults.get("typeProps", {})
    for name in forbidden:
        type_props.pop(name, None)
    save(defaults_file, defaults)


def refresh_picture_file_names(catalogs):
    """Build a compact exact-name index so offline checks need not parse 208 large groups."""
    pictures = catalogs / "pictures"
    names = set()

    def collect(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if key in {"imageSource", "fallbackImageSource", "startImageSource", "endImageSource"} \
                        and isinstance(child, str) and child.strip():
                    names.add(child.strip())
                collect(child)
        elif isinstance(value, list):
            for child in value:
                collect(child)

    for group in load(pictures / "index.json").get("groups", []):
        group_file = pictures / group.get("file", "")
        if not group_file.is_file():
            raise ValueError("Missing Common Pic group: " + str(group.get("file", "")))
        for item in load(group_file).get("pictures", []):
            picture = item.get("picture")
            if isinstance(picture, str) and picture.strip():
                names.add(picture.strip())
            collect(item.get("preset", {}))
    save(pictures / "file-names.json", {
        "schemaVersion": 1,
        "scope": "Exact registered Common Pic basenames accepted in TUI picture reference fields.",
        "fileNames": sorted(names, key=str.casefold)
    })


def field_evidence(source, relative, catalogs):
    """Search aids, NOT inferred JSON schemas. Keep literal keys and source context."""
    lines = source.read_text(encoding="utf-8-sig").splitlines()
    evidence = []
    # Captures literal map keys including initializer entries. Non-key literals can
    # occur in initializers, so consumers must read the saved source context.
    key_pattern = re.compile(r'(?:QStringLiteral|QLatin1String)\("((?:\\.|[^"\\])*)"\)\s*[,)]')
    plain_pattern = re.compile(r'\b(?:insert|value|contains|setProperty|property|setStringProp|setIntProp|setBoolProp)\s*\(\s*"([^"]+)"')
    dynamic_pattern = re.compile(r'\b(?:insert|value|setProperty|setStringProp|setIntProp|setBoolProp)\s*\(\s*([A-Za-z_][\w.]*)(?=\s*[,)]).*')
    for number, line in enumerate(lines, 1):
        keys = sorted(set(key_pattern.findall(line)) | set(plain_pattern.findall(line)))
        dynamic = dynamic_pattern.findall(line)
        if keys or dynamic:
            evidence.append({"line": number, "literalCandidates": keys,
                "dynamicKeyExpressions": dynamic,
                "contextStart": max(1, number - 2),
                "context": "\n".join(lines[max(0, number - 3):number + 3])})
    if not evidence:
        return None
    filename = relative + ".json"
    save(catalogs / "field-evidence" / filename, {
        "source": relative, "sha256": digest(source),
        "scope": "Literal/dynamic key search evidence, not a validated field schema; inspect full source snapshot and feature documentation.",
        "entries": evidence})
    return {"source": relative, "file": filename, "entries": len(evidence)}


def canonical_widget_type_names(source):
    """Include registered types even when the localized display-name map omits one."""
    marker = "const QStringList &canonicalTypes()"
    if marker not in source:
        raise ValueError("Canonical widget catalog structure changed; review the exporter")
    block = source.split(marker, 1)[1].split("return values;", 1)[0]
    names = set(re.findall(r'QStringLiteral\("([^"]+)"\)', block))
    if not names:
        raise ValueError("Canonical widget catalog is empty; review the exporter")
    return names


def designer_insertable_canonical_types(canonical_source, defaults_source):
    """Do not promote runtime-only compatibility types such as frame into AI creation."""
    marker = "static const QHash<QString, QString> prefixes = {"
    if marker not in defaults_source:
        raise ValueError("Designer widget prefix catalog structure changed; review the exporter")
    block = defaults_source.split(marker, 1)[1].split("};", 1)[0]
    prefixes = set(re.findall(r'\{QStringLiteral\("([^"]+)"\),\s*QStringLiteral\("[^"]+"\)\}', block))
    if not prefixes:
        raise ValueError("Designer widget prefix catalog is empty; review the exporter")
    return canonical_widget_type_names(canonical_source) & prefixes


def default_property_fields(data):
    """Flatten defaults, preferring QVariant types captured before JSON conversion."""
    json_types = {"null", "boolean", "integer", "number", "string", "array", "object"}
    native_types = {}
    ambiguous_paths = set()
    records = data.get("defaultPropertyTypes", [])
    if isinstance(records, list):
        for record in records:
            if not isinstance(record, dict):
                continue
            path = record.get("pathComponents")
            kind = record.get("type")
            if (not isinstance(path, list)
                    or any(type(part) is not str and (type(part) is not int or part < 0)
                           for part in path)
                    or not isinstance(kind, str) or kind not in json_types):
                continue
            key = tuple(path)
            if key in native_types and native_types[key] != record:
                ambiguous_paths.add(key)
            else:
                native_types[key] = record
    for key in ambiguous_paths:
        native_types.pop(key, None)

    requested_type = data.get("requestedType")
    fields = []

    def visit(value, path):
        record = native_types.get(tuple(path))
        kind = record.get("type") if record else None
        if kind not in json_types:
            kind = ("null" if value is None else "boolean" if isinstance(value, bool)
                    else "integer" if isinstance(value, int) else "number" if isinstance(value, float)
                    else "string" if isinstance(value, str) else "array" if isinstance(value, list) else "object")
        field = {"pathComponents": path, "type": kind, "default": value}
        if record and isinstance(record.get("qtType"), str):
            field["qtType"] = record["qtType"]
        if requested_type == "container" and path == ["props", "phase"] and kind == "integer":
            field["type"] = "number"
            field["typeEvidence"] = "src/editor/ContainerControlUtils.h and runtime/src/runtime/runtime_container_picture_utils.h pass phase as a double. The renderer normalizes it to [0, 1]."
        if requested_type == "pipe" and path == ["props", "pipe.flow_particle_size_scale"]:
            field["type"] = "number"
            field["typeEvidence"] = "Designer PipeControl.cpp and runtime pipe_control.cpp both read this scale via realValue into qreal."
        if requested_type == "numeric-indicator" and path == ["props", "value"]:
            field["type"] = "number"  # configureNumeric uses doubleProp/SetValue, not an integer-only value.
            field["typeEvidence"] = "runtime/src/widget_factory/controls/gauge_control.cpp::configureNumeric uses doubleProp and SetValue(double); an integer default does not restrict fractional values."
        linear_double = (requested_type == "linear-gauge" and len(path) == 2
                         and path[0] == "props" and path[1] in
                         {"minValue", "maxValue", "value", "step", "majorTickStep", "scaleOffsetFromFrame"})
        if linear_double:
            field["type"] = "number"
            field["typeEvidence"] = "runtime/src/widget_factory/controls/gauge_control.cpp::configureLinearGauge uses doubleProp/SetRange/SetStep/SetValue(double); BCGGaugePropertyDialog uses QDoubleSpinBox. An integer default does not restrict fractional values."
        fields.append(field)
        if isinstance(value, dict):
            for key, child in value.items():
                visit(child, path + [key])
        elif isinstance(value, list):
            for i, child in enumerate(value):
                visit(child, path + [i])

    visit(data["defaultProperties"], ["props"])
    return fields


def structured_catalogs(catalogs, repo):
    # Flatten exact defaults with arrays of path components: dotted literal keys
    # must never be confused with nested property paths.
    defaults_index = []
    for source in sorted((catalogs / "controls/authoritative").glob("*.json")):
        data = load(source)
        if (str(data.get("requestedType", "")).casefold() in FORBIDDEN_CONTROL_TYPES
                or str(data.get("widgetType", "")).casefold() in FORBIDDEN_CONTROL_TYPES):
            continue
        fields = default_property_fields(data)
        save(catalogs / "controls/fields" / source.name, {
            "requestedType": data["requestedType"], "widgetType": data["widgetType"],
            "scope": "Exact default values only; empty arrays do not describe allowed element fields.", "fields": fields})
        defaults_index.append({"requestedType": data["requestedType"],
            "widgetType": data["widgetType"], "defaults": "authoritative/" + source.name,
            "fields": "fields/" + source.name, "fieldCount": len(fields)})
    if not defaults_index:
        raise ValueError("Run the source defaults maintenance exporter first")
    save(catalogs / "controls/authoritative-index.json", {"controls": defaults_index})

    settings = load(catalogs / "site-settings.json")
    groups = {}
    for field in settings["fields"]:
        groups.setdefault(field["groupId"], []).append(field)
    group_index = []
    for group_id, fields in sorted(groups.items()):
        name = str(group_id) + ".json"
        save(catalogs / "settings" / name, {"groupId": group_id,
            "groupName": fields[0]["groupName"], "fields": fields})
        group_index.append({"groupId": group_id, "groupName": fields[0]["groupName"],
                            "file": name, "fieldCount": len(fields)})
    save(catalogs / "settings/index.json", {"groups": group_index})

    lua = repo / "src/editor/lua/LuaApiCatalogData.inc"
    namespaces = {}
    count = 0
    for line in lua.read_text(encoding="utf-8-sig").splitlines():
        raw = line.strip().rstrip(",")
        if not raw.startswith("{"): continue
        values = json.loads("[" + raw[1:-1] + "]")
        if len(values) != 7: raise ValueError("Lua catalog entry changed")
        namespace, name, signature, result, kind, owner, origin = values
        namespaces.setdefault(namespace, []).append({"name": name, "signature": signature,
            "returnType": result, "kindCode": kind, "owner": owner, "origin": origin})
        count += 1
    expected = re.search(r"// Entries: (\d+)", lua.read_text(encoding="utf-8-sig"))
    if not expected or int(expected[1]) != count: raise ValueError("Incomplete Lua catalog extraction")
    lua_index = []
    for index, (namespace, entries) in enumerate(sorted(namespaces.items())):
        filename = f"namespace-{index:03d}.json"
        save(catalogs / "lua-api" / filename, {"namespace": namespace, "entries": entries})
        lua_index.append({"namespace": namespace, "file": filename, "entryCount": len(entries)})
    save(catalogs / "lua-api/index.json", {"source": lua.relative_to(repo).as_posix(),
        "entryCount": count, "scope": "Published signatures; runtime registration/capability restrictions still apply.",
        "namespaces": lua_index})


CONTROL_SCALAR_TYPES = {"boolean", "integer", "number", "string", "null"}


def _control_path(components):
    if (not isinstance(components, list) or not components
            or components[0] != "props" or len(components) < 2
            or any(type(part) is not str or not part for part in components[1:])):
        return None
    return ".".join(components[1:])


def _value_at_path(root, components):
    value = root
    for component in components:
        if isinstance(value, dict) and type(component) is str and component in value:
            value = value[component]
        elif isinstance(value, list) and type(component) is int and 0 <= component < len(value):
            value = value[component]
        else:
            return False, None
    return True, value


def _matches_json_type(kind, value):
    if isinstance(kind, list):
        return bool(kind) and all(isinstance(item, str) for item in kind) and any(
            _matches_json_type(item, value) for item in kind)
    if kind == "boolean":
        return type(value) is bool
    if kind == "integer":
        return type(value) is int
    if kind == "number":
        return type(value) in (int, float) and math.isfinite(value)
    if kind == "string":
        return type(value) is str
    if kind == "array":
        return type(value) is list
    if kind == "object":
        return type(value) is dict
    if kind == "null":
        return value is None
    return False


def _preserve_native_translation_marker(old_value, native_value):
    """Retain @trs:X only when the current native literal is exactly X."""
    if (isinstance(old_value, str) and old_value.startswith("@trs:")
            and isinstance(native_value, str)
            and old_value[len("@trs:"):] == native_value):
        return old_value
    if isinstance(old_value, dict) and isinstance(native_value, dict):
        return {key: _preserve_native_translation_marker(old_value.get(key), value)
                for key, value in native_value.items()}
    if isinstance(old_value, list) and isinstance(native_value, list):
        return [_preserve_native_translation_marker(
            old_value[index] if index < len(old_value) else None, value)
            for index, value in enumerate(native_value)]
    return native_value


def _merge_authoritative_defaults(old_value, native_value, known_paths, prefix=()):
    """Use source defaults while retaining dedicated fields absent from snapshots."""
    if isinstance(old_value, dict) and isinstance(native_value, dict):
        result = {key: _merge_authoritative_defaults(old_value.get(key), value,
                                                     known_paths, prefix + (key,))
                  for key, value in native_value.items()}
        for key, old_child in old_value.items():
            if key in native_value:
                continue
            candidate = ".".join(prefix + (key,))
            has_known_descendant = any(path.startswith(candidate + ".") for path in known_paths)
            if candidate in known_paths or has_known_descendant:
                result[key] = _merge_authoritative_defaults(old_child, old_child,
                                                            known_paths, prefix + (key,))
        return result
    return _preserve_native_translation_marker(old_value, native_value)


def _value_at_flat_control_path(defaults, path):
    if path in defaults:
        return True, defaults[path]
    value = defaults
    for component in path.split("."):
        if not isinstance(value, dict) or component not in value:
            return False, None
        value = value[component]
    return True, value


def _definition_path_map(schema):
    result = {}
    for list_name in ("propertyDefs", "optionalPropertyDefs"):
        definitions = schema.get(list_name, [])
        if not isinstance(definitions, list):
            raise ValueError(f"{list_name} must be an array")
        for index, definition in enumerate(definitions):
            if not isinstance(definition, dict):
                raise ValueError(f"{list_name}[{index}] is not an object")
            path = definition.get("path")
            if not isinstance(path, str) or not path:
                raise ValueError(f"{list_name}[{index}] has no property path")
            if path in result:
                raise ValueError(f"Duplicate control property definition: {path}")
            result[path] = (list_name, index)
    return result


def _array_item_schema_is_exact(default_value, item_schema):
    if not isinstance(item_schema, dict) or not item_schema:
        return False
    if item_schema.get("type") == "object" and isinstance(item_schema.get("properties"), dict):
        properties = item_schema["properties"]
        required = item_schema.get("required", [])
        if not isinstance(required, list) or any(not isinstance(key, str) or key not in properties for key in required):
            return False
        for item in default_value:
            if not isinstance(item, dict) or any(key not in item for key in required):
                return False
            for key, value in item.items():
                definition = properties.get(key)
                if definition is None:
                    if item_schema.get("additionalProperties") is False:
                        return False
                    continue
                if not isinstance(definition, dict) or not _matches_json_type(definition.get("type"), value):
                    return False
        return True
    if "properties" in item_schema or item_schema.get("type") in {"object", "array"}:
        return False
    if "type" in item_schema:
        return all(_matches_json_type(item_schema["type"], item) for item in default_value)
    if not all(isinstance(item, dict) for item in default_value):
        return False
    schema_keys = set(item_schema)
    for item in default_value:
        if set(item) != schema_keys:
            return False
        for key, value in item.items():
            kind = item_schema.get(key)
            # This flat item schema cannot validate nested opaque objects or arrays.
            if kind in {"object", "array"} or not _matches_json_type(kind, value):
                return False
    return True


def _timeline_item_schema(widget_type):
    if widget_type not in {"event_timeline", "state_timeline", "mileston"}:
        return None
    # TimelinePropertiesWidget::dataRow and the shared designer/runtime
    # TimelineRenderer parsers consume these canonical keys and aliases.
    # Rows have native fallbacks; no sample-derived required fields.
    properties = {key: {"type": "string"} for key in
                  ("lane", "name", "title", "state", "content", "description", "color")}
    properties.update({key: {"type": ["string", "integer"],
                            "format": "tn-timeline-time"}
                       for key in ("start", "end", "time")})
    return {"type": "object", "properties": properties,
            "additionalProperties": False}


def _shared_binding_optional_property_definitions(authoritative):
    """Describe typed binding-editor fields absent from widget defaults."""
    definitions = []
    for capability, binding_name, source_layer in SHARED_BINDING_CAPABILITIES:
        if authoritative.get(capability) is not True:
            continue
        for field_name, field_type in SHARED_BINDING_FIELD_TYPES:
            definitions.append({
                "path": binding_name + "." + field_name,
                "type": field_type,
                "presentByDefault": False,
                "sourceLayer": source_layer,
            })
    return definitions


def _sync_shared_binding_schema(widget_type, authoritative, schema):
    """Append only shared binding-editor fields, preserving all other schema data."""
    if authoritative.get("widgetType") != widget_type:
        raise ValueError(f"Authoritative identity mismatch for {widget_type}")
    if not isinstance(schema, dict) or schema.get("type", widget_type) != widget_type:
        raise ValueError(f"Dedicated schema identity mismatch for {widget_type}")

    property_lists = {}
    for list_name in ("propertyDefs", "optionalPropertyDefs"):
        definitions = schema.get(list_name, [])
        if not isinstance(definitions, list):
            raise ValueError(f"{widget_type}:{list_name} must be an array")
        property_lists[list_name] = definitions

    shared_definitions = _shared_binding_optional_property_definitions(authoritative)
    shared_paths = []
    optional_definitions = property_lists["optionalPropertyDefs"]
    for definition in shared_definitions:
        path = definition["path"]
        matches = [(list_name, item)
                   for list_name, items in property_lists.items()
                   for item in items
                   if isinstance(item, dict) and item.get("path") == path]
        if len(matches) > 1:
            raise ValueError(f"Duplicate shared binding property definition at {widget_type}:{path}")
        if matches:
            if matches[0][1].get("type") != definition["type"]:
                raise ValueError(
                    f"Shared binding property type conflict at {widget_type}:{path}: "
                    f"expected {definition['type']}, found {matches[0][1].get('type')}"
                )
        else:
            if "optionalPropertyDefs" not in schema:
                schema["optionalPropertyDefs"] = optional_definitions
            optional_definitions.append(definition)
        shared_paths.append(path)

    for list_name in ("flatPropertyPaths", "nonAuthoritativeDedicatedPaths"):
        paths = schema.get(list_name, [])
        if not isinstance(paths, list):
            raise ValueError(f"{widget_type}:{list_name} must be an array")
        if (list_name == "nonAuthoritativeDedicatedPaths"
                and widget_type in PUBLISHED_SHARED_BINDING_WIDGET_TYPES):
            paths[:] = [path for path in paths if path not in shared_paths]
            continue
        additions = [path for path in shared_paths if path not in paths]
        if additions:
            if list_name not in schema:
                schema[list_name] = paths
            paths.extend(additions)
    return schema


def _sync_one_control_schema(widget_type, authoritative, field_catalog, schema):
    if authoritative.get("widgetType") != widget_type or field_catalog.get("widgetType") != widget_type:
        raise ValueError(f"Authoritative identity mismatch for {widget_type}")
    defaults = authoritative.get("defaultProperties")
    fields = field_catalog.get("fields")
    if not isinstance(defaults, dict) or not defaults or not isinstance(fields, list) or not fields:
        raise ValueError(f"Native defaults/fields are incomplete for {widget_type}")
    if schema and schema.get("type", widget_type) != widget_type:
        raise ValueError(f"Dedicated schema identity mismatch for {widget_type}")

    if not schema:
        schema = {
            "schemaVersion": "native-derived-1",
            "type": widget_type,
            "defaultProps": {},
            "propertyDefs": [],
            "optionalPropertyDefs": [],
            "schemaSource": "authoritative-index+authoritative-defaults+field-types",
        }
        if "defaultSize" in authoritative:
            schema["defaultLayout"] = authoritative["defaultSize"]
        for capability in ("supportsReadBinding", "supportsWriteBinding", "supportsAction"):
            if capability in authoritative:
                schema[capability] = authoritative[capability]

    definition_locations = _definition_path_map(schema)
    dedicated_paths = set(definition_locations)
    old_defaults = schema.get("defaultProps", {})
    schema["defaultProps"] = _merge_authoritative_defaults(
        old_defaults, defaults, dedicated_paths)
    schema["type"] = widget_type
    if "defaultSize" in authoritative:
        schema["defaultLayout"] = authoritative["defaultSize"]
    for capability in ("supportsReadBinding", "supportsWriteBinding", "supportsAction"):
        if capability in authoritative:
            schema[capability] = authoritative[capability]

    array_fields = {}
    direct_fields = []
    native_paths = set()
    for field in fields:
        if not isinstance(field, dict):
            continue
        components = field.get("pathComponents")
        if not isinstance(components, list) or len(components) < 2 or components[0] != "props":
            continue
        field_type = field.get("type")
        found, native_default = _value_at_path(defaults, components[1:])
        if not found or native_default != field.get("default"):
            raise ValueError(f"Field value differs from authoritative native defaults at {widget_type}:{components!r}")
        if not _matches_json_type(field_type, native_default):
            raise ValueError(f"Field type/default mismatch at {widget_type}:{components!r}")

        path = _control_path(components)
        if path is not None:
            native_paths.add(path)
            if field_type == "array":
                array_fields[path] = {"components": components,
                                      "default": native_default,
                                      "itemFields": {}}
            elif field_type in CONTROL_SCALAR_TYPES:
                direct_fields.append((path, field_type, native_default))
            elif field_type == "object" and path in definition_locations:
                list_name, index = definition_locations[path]
                definition = schema[list_name][index]
                definition["defaultValue"] = _preserve_native_translation_marker(
                    definition.get("defaultValue"), native_default)
            continue

        # Only exact direct scalar fields of array elements can be merged into
        # a published flat itemSchema. Nested maps remain an explicit gap.
        if ("type" in field and field_type in CONTROL_SCALAR_TYPES
                and any(type(component) is int for component in components[1:])):
            numeric_index = next(index for index, component in enumerate(components)
                                 if type(component) is int)
            if (numeric_index >= 2 and numeric_index + 2 == len(components)
                    and all(type(component) is str for component in components[:numeric_index])
                    and type(components[numeric_index + 1]) is str):
                array_path = _control_path(components[:numeric_index])
                if array_path in array_fields:
                    array_fields[array_path]["itemFields"][components[numeric_index + 1]] = field_type

    for path, native_type, native_default in direct_fields:
        location = definition_locations.get(path)
        if location is None:
            definition = {"path": path, "type": native_type,
                          "defaultValue": native_default,
                          "sourceLayer": "authoritative-default-types"}
            schema.setdefault("propertyDefs", []).append(definition)
            definition_locations[path] = ("propertyDefs", len(schema["propertyDefs"]) - 1)
            continue
        list_name, index = location
        definition = schema[list_name][index]
        prior_type = definition.get("type")
        # Preserve a dedicated number contract when the exact native default
        # happens to be integer-valued; it admits the UI's supported fractions.
        if not (prior_type == "number" and native_type == "integer"):
            definition["type"] = native_type
        definition["defaultValue"] = _preserve_native_translation_marker(
            definition.get("defaultValue"), native_default)

    existing_gaps = schema.get("unsupportedArrayMutationPaths", [])
    unsupported_arrays = set(existing_gaps if isinstance(existing_gaps, list) else [])
    for path, array_record in array_fields.items():
        native_default = array_record["default"]
        location = definition_locations.get(path)
        if location is None:
            definition = {"path": path, "type": "array", "defaultValue": native_default,
                          "sourceLayer": "authoritative-default-types", "itemSchema": {}}
            schema.setdefault("propertyDefs", []).append(definition)
            definition_locations[path] = ("propertyDefs", len(schema["propertyDefs"]) - 1)
            location = definition_locations[path]
        list_name, index = location
        definition = schema[list_name][index]
        prior_type = definition.get("type")
        if prior_type != "array":
            definition["type"] = "array"
        definition["defaultValue"] = _preserve_native_translation_marker(
            definition.get("defaultValue"), native_default)
        if definition.get("valueSchema"):
            # Some controls support distinct typed values beyond their array default.
            # The full schema owns those mutations, including its array alternatives.
            definition.pop("itemSchema", None)
            unsupported_arrays.discard(path)
            continue
        item_schema = definition.get("itemSchema")
        if not isinstance(item_schema, dict):
            item_schema = {}
            definition["itemSchema"] = item_schema
        if path == "value" and not item_schema:
            timeline_schema = _timeline_item_schema(widget_type)
            if timeline_schema is not None:
                item_schema = timeline_schema
                definition["itemSchema"] = item_schema
                definition["sourceLayer"] = "native-timeline-row-contract"
        if path == "rows" and widget_type in {"ui_list", "list_view"} and not item_schema:
            # The runtime maps matching keys to template CIDs and passes
            # the entire row to the template's Lua context.
            item_schema = {"type": "object", "properties": {}, "additionalProperties": True}
            definition["itemSchema"] = item_schema
            definition["sourceLayer"] = "native-template-list-row-contract"
        if item_schema and "type" not in item_schema:
            for item_field, item_type in array_record["itemFields"].items():
                if item_type not in CONTROL_SCALAR_TYPES or item_field in item_schema:
                    continue
                if not native_default or any(not isinstance(item, dict) or item_field not in item
                                             for item in native_default):
                    continue
                item_schema[item_field] = item_type
        if not _array_item_schema_is_exact(native_default, item_schema):
            unsupported_arrays.add(path)
        else:
            unsupported_arrays.discard(path)

    shared_binding_definitions = _shared_binding_optional_property_definitions(authoritative)
    shared_binding_paths = set()
    for definition in shared_binding_definitions:
        path = definition["path"]
        shared_binding_paths.add(path)
        location = definition_locations.get(path)
        if location is None:
            optional_definitions = schema.setdefault("optionalPropertyDefs", [])
            optional_definitions.append(definition)
            definition_locations[path] = ("optionalPropertyDefs", len(optional_definitions) - 1)
        else:
            list_name, index = location
            existing = schema[list_name][index]
            if existing.get("type") != definition["type"]:
                raise ValueError(
                    f"Shared binding property type conflict at {widget_type}:{path}: "
                    f"expected {definition['type']}, found {existing.get('type')}")
        dedicated_paths.add(path)

    # Keep supplemental dedicated paths (for example, recently added UI fields)
    # visible, but label the ones absent from the authoritative native snapshot.
    non_authoritative_paths = set(schema.get("nonAuthoritativeDedicatedPaths", []))
    non_authoritative_paths.update(dedicated_paths - native_paths)
    if widget_type in PUBLISHED_SHARED_BINDING_WIDGET_TYPES:
        non_authoritative_paths.difference_update(shared_binding_paths)
    # These fields have a verified native authoring and rendering contract.
    # They are optional and therefore absent from the initial native defaults.
    published_optional_paths = (PUBLISHED_OPTIONAL_CONTROL_PATHS.get(widget_type, set())
                                & definition_locations.keys())
    non_authoritative_paths.difference_update(published_optional_paths)
    for path, location in definition_locations.items():
        list_name, index = location
        definition = schema[list_name][index]
        if definition.get("type") != "array":
            continue
        found, value = _value_at_flat_control_path(schema["defaultProps"], path)
        if found and isinstance(value, list) and not _array_item_schema_is_exact(
                value, definition.get("itemSchema")):
            unsupported_arrays.add(path)

    schema["unsupportedArrayMutationPaths"] = sorted(unsupported_arrays)
    schema["nonAuthoritativeDedicatedPaths"] = sorted(non_authoritative_paths)
    # This index describes discovery, not write permission. Rebuild it from
    # all definitions so pre-existing optional paths cannot silently disappear.
    schema["flatPropertyPaths"] = sorted(_definition_path_map(schema), key=str.casefold)
    return schema


def synchronize_control_schemas(catalogs, runtime_schema_source,
                                runtime_schema_output=None,
                                packaged_schema_output=None,
                                widget_types=None):
    """Overlay exact native defaults/types onto dedicated schemas, keeping their semantic rules.

    `runtime_schema_source` is read-only input; by default transformed files are
    written back there and into the portable hmi-skill catalog. Tests can supply
    temporary output directories while reading the real authoritative inputs.
    """
    catalogs = Path(catalogs)
    controls = catalogs / "controls"
    runtime_schema_source = Path(runtime_schema_source)
    runtime_schema_output = Path(runtime_schema_output or runtime_schema_source)
    packaged_schema_output = Path(packaged_schema_output or controls / "controls")
    index = load(controls / "authoritative-index.json")
    types = sorted({str(entry.get("widgetType", "")).strip()
                    for entry in index.get("controls", [])
                    if isinstance(entry, dict)
                    and str(entry.get("widgetType", "")).strip().casefold() not in FORBIDDEN_CONTROL_TYPES},
                   key=str.casefold)
    requested_types = None
    if widget_types is not None:
        requested_types = {str(value).strip().casefold() for value in widget_types
                           if str(value).strip()}
        known_types = {widget_type.casefold() for widget_type in types}
        unknown_types = sorted(requested_types - known_types)
        if not requested_types or unknown_types:
            raise ValueError("Unknown or empty native control filter: "
                             + ", ".join(unknown_types or sorted(requested_types)))
        types = [widget_type for widget_type in types
                 if widget_type.casefold() in requested_types]
    if not types:
        raise ValueError("Authoritative control index is empty")
    written_runtime = []
    written_package = []
    generated = []
    for widget_type in types:
        authoritative_path = controls / "authoritative" / f"{widget_type}.json"
        fields_path = controls / "fields" / f"{widget_type}.json"
        if not authoritative_path.is_file() or not fields_path.is_file():
            raise ValueError(f"Missing authoritative defaults or fields for {widget_type}")
        source_path = runtime_schema_source / f"{widget_type}.schema.json"
        source_schema = load(source_path) if source_path.is_file() else {}
        if not source_schema:
            generated.append(widget_type)
        normalized = _sync_one_control_schema(
            widget_type, load(authoritative_path), load(fields_path), source_schema)
        runtime_path = runtime_schema_output / f"{widget_type}.schema.json"
        package_path = packaged_schema_output / f"{widget_type}.schema.json"
        for path, destination_list in ((runtime_path, written_runtime),
                                       (package_path, written_package)):
            previous = load(path) if path.is_file() else None
            if previous != normalized:
                save(path, normalized)
                destination_list.append(widget_type)

    widget_types_path = catalogs / "widget-types.json"
    if (requested_types is None and widget_types_path.is_file()
            and packaged_schema_output == controls / "controls"):
        widget_types = load(widget_types_path)
        for entry in widget_types.get("types", []):
            widget_type = str(entry.get("widgetType", ""))
            detail_path = packaged_schema_output / f"{widget_type}.schema.json"
            if detail_path.is_file():
                entry["detailedReference"] = f"controls/controls/{widget_type}.schema.json"
        save(widget_types_path, widget_types)
    return {"nativeTypes": len(types), "selectedTypes": types,
            "writtenRuntime": written_runtime,
            "writtenPackage": written_package, "generated": generated,
            "unsupportedArrayMutationPaths": {
                widget_type: load(packaged_schema_output / f"{widget_type}.schema.json")
                    .get("unsupportedArrayMutationPaths", []) for widget_type in types
            }}


def synchronize_shared_binding_schemas(catalogs, schema_source, schema_output,
                                       widget_types=None):
    """Preview/write shared binding fields without overlaying native defaults.

    The source is an existing schema baseline. Only the three shared binding
    field indexes are appended; all defaults, dedicated properties, and other
    schema metadata remain byte-for-value data from that baseline.
    """
    catalogs = Path(catalogs)
    controls = catalogs / "controls"
    schema_source = Path(schema_source).resolve(strict=True)
    schema_output = Path(schema_output)
    if schema_output.is_symlink():
        raise ValueError("Shared binding schema output may not be a symlink")
    output_resolved = schema_output.resolve(strict=False)
    if output_resolved == schema_source:
        raise ValueError("Shared binding schema output must differ from its source baseline")

    index = load(controls / "authoritative-index.json")
    types = sorted({str(entry.get("widgetType", "")).strip()
                    for entry in index.get("controls", [])
                    if isinstance(entry, dict)
                    and str(entry.get("widgetType", "")).strip().casefold() not in FORBIDDEN_CONTROL_TYPES},
                   key=str.casefold)
    requested_types = None
    if widget_types is not None:
        requested_types = {str(value).strip().casefold() for value in widget_types
                           if str(value).strip()}
        known_types = {widget_type.casefold() for widget_type in types}
        unknown_types = sorted(requested_types - known_types)
        if not requested_types or unknown_types:
            raise ValueError("Unknown or empty native control filter: "
                             + ", ".join(unknown_types or sorted(requested_types)))
        types = [widget_type for widget_type in types
                 if widget_type.casefold() in requested_types]
    if not types:
        raise ValueError("Authoritative control index is empty")

    written = []
    added_optional_definitions = 0
    added_flat_paths = 0
    added_non_authoritative_paths = 0
    read_types = 0
    write_types = 0
    for widget_type in types:
        authoritative_path = controls / "authoritative" / f"{widget_type}.json"
        source_path = schema_source / f"{widget_type}.schema.json"
        if not authoritative_path.is_file():
            raise ValueError(f"Missing authoritative capabilities for {widget_type}")
        if not source_path.is_file():
            raise ValueError(f"Missing existing schema baseline for {widget_type}: {source_path}")
        authoritative = load(authoritative_path)
        if authoritative.get("widgetType") != widget_type:
            raise ValueError(f"Authoritative identity mismatch for {widget_type}")
        read_types += authoritative.get("supportsReadBinding") is True
        write_types += authoritative.get("supportsWriteBinding") is True

        source_schema = load(source_path)
        prior_optional = len(source_schema.get("optionalPropertyDefs", []))
        prior_flat = len(source_schema.get("flatPropertyPaths", []))
        prior_non_authoritative = len(source_schema.get("nonAuthoritativeDedicatedPaths", []))
        normalized = _sync_shared_binding_schema(widget_type, authoritative, source_schema)
        added_optional_definitions += len(normalized.get("optionalPropertyDefs", [])) - prior_optional
        added_flat_paths += len(normalized.get("flatPropertyPaths", [])) - prior_flat
        added_non_authoritative_paths += (
            len(normalized.get("nonAuthoritativeDedicatedPaths", [])) - prior_non_authoritative)

        output_path = schema_output / f"{widget_type}.schema.json"
        if output_path.is_symlink():
            raise ValueError(f"Shared binding schema output file may not be a symlink: {output_path}")
        previous = load(output_path) if output_path.is_file() else None
        if previous != normalized:
            save(output_path, normalized)
            written.append(widget_type)

    return {"nativeTypes": len(types), "selectedTypes": types,
            "readEnabledTypes": read_types, "writeEnabledTypes": write_types,
            "writtenSchemas": written,
            "addedOptionalDefinitions": added_optional_definitions,
            "addedFlatPropertyPaths": added_flat_paths,
            "addedNonAuthoritativeDedicatedPaths": added_non_authoritative_paths}


def export_widget_prefixes(defaults, catalogs):
    """Keep portable allocation aligned with widgetIdPrefix in WidgetDefaults.cpp."""
    function = defaults.split("QString widgetIdPrefix(", 1)[1].split("\n}", 1)[0]
    table = function.split("prefixes = {", 1)[1].split("};", 1)[0]
    pairs = re.findall(r'\{QStringLiteral\("([^"]+)"\),\s*QStringLiteral\("([a-z_0-9]+)"\)\}', table)
    fallback = re.search(r'prefixes\.value\(normalizedType, QStringLiteral\("([a-z_0-9]+)"\)\)', function)
    if not fallback or not pairs or len(dict(pairs)) != len(pairs) or len(pairs) != table.count("{"):
        raise ValueError("Designer widgetIdPrefix structure changed. Review the exporter")
    save(catalogs / "controls/widget-id-prefixes.json",
         {"default": fallback[1], "prefixes": dict(pairs)})


def export_binding_properties(runtime, catalogs):
    """Read exactly the default readDevice properties selected by the paired loader."""
    text = (runtime/"src/database/project_db.cpp").read_text(encoding="utf-8-sig")
    body = text.split("QString bindingPropertyForWidgetType(",1)[1].split("\n}",1)[0]
    mapping = {}
    for tests, prop in re.findall(r'if\s*\(([^{}]+)\)\s*\{\s*return QStringLiteral\("([^"]+)"\);',body):
        for kind in re.findall(r'type\s*==\s*QStringLiteral\("([^"]+)"\)',tests):
            if kind in mapping:
                raise ValueError("Duplicate runtime binding property rule: "+kind)
            mapping[kind] = prop
    if (not mapping or body.count("QStringLiteral(")!=len(mapping)+body.count("return QStringLiteral(")
            or not body.rstrip().endswith("return QString();")):
        raise ValueError("Review the updated bindingPropertyForWidgetType contract")
    save(catalogs/"controls/runtime-binding-properties.json",dict(sorted(mapping.items())))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--device-catalog", type=Path)
    parser.add_argument("--runtime-schema-output", type=Path,
                        help="Write synchronized schemas to this isolated directory instead of updating repository schemas")
    parser.add_argument("--types-only", action="store_true", help="Bootstrap current type/command table before native default export")
    parser.add_argument("--policy-only", action="store_true",
                        help="Apply AI generation exclusions to the existing packaged catalogs and exit")
    parser.add_argument("--sync-control-schemas-only", action="store_true",
                        help="Synchronize only native widget schemas/defaults from the existing authoritative catalogs; do not export native snapshots or refresh the package manifest")
    parser.add_argument("--control-type", action="append", dest="control_types",
                        help="With --sync-control-schemas-only, synchronize only this exact canonical widget type. May be repeated.")
    parser.add_argument("--skill-version", type=int,
                        help="Set the portable skill version explicitly; otherwise preserve the existing package version")
    args = parser.parse_args()
    repo = args.repo.resolve(strict=True)
    runtime = repo.parent / "tn_ai_app"
    catalogs = SKILL / "catalogs"
    runtime_widget_schemas = repo / "doc/runtime_widget_schemas_actual/controls"
    if args.sync_control_schemas_only:
        report = synchronize_control_schemas(catalogs, runtime_widget_schemas,
                                             runtime_schema_output=args.runtime_schema_output,
                                             widget_types=args.control_types)
        print(json.dumps({"success": True, "controlSchemaSync": report}, ensure_ascii=False))
        return
    if args.control_types:
        raise ValueError("--control-type is valid only with --sync-control-schemas-only")
    if args.policy_only:
        apply_control_generation_policy(catalogs)
        structured_catalogs(catalogs, repo)
        report = synchronize_control_schemas(catalogs, runtime_widget_schemas,
                                             runtime_schema_output=args.runtime_schema_output)
        print(json.dumps({"success": True, "forbiddenControlTypes": sorted(FORBIDDEN_CONTROL_TYPES),
                          "controlSchemaSync": report}, ensure_ascii=False))
        return
    cache = load(args.device_catalog) if args.device_catalog else {}
    if not args.types_only and not cache.get("plugins"):
        raise ValueError("Device metadata is missing")
    source_hashes = {}
    for source, target in (("assets/schemas", "project-schemas"),
                           ("doc/runtime_widget_schemas_actual", "controls"),
                           ("assets/config", "config"), ("assets/help/lua", "lua")):
        for file in sorted((repo / source).rglob("*")):
            if file.is_file():
                destination = catalogs / target / file.relative_to(repo / source)
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(file, destination)
                source_hashes[file.relative_to(repo).as_posix()] = digest(file)
    defaults_source = repo / "src/editor/WidgetDefaults.cpp"
    defaults = defaults_source.read_text(encoding="utf-8-sig")
    export_widget_prefixes(defaults, catalogs)
    export_binding_properties(runtime, catalogs)
    name_table = defaults.split("static const QHash<QString, const char *> names = {", 1)[1].split("};", 1)[0]
    names = re.findall(r'\{QStringLiteral\("([^"]+)"\),\s*"([^"]+)"\}', name_table)
    bcg_source = repo / "src/editor/bcg_chart_gauge/BCGChartGaugeCatalog.cpp"
    bcg = bcg_source.read_text(encoding="utf-8-sig")
    specs = bcg.split("static const QList<CommandSpec> specs = {", 1)[1].split("};", 1)[0]
    commands = re.findall(r'\{"([^"]+)",\s*"([^"]+)",\s*"([^"]+)",\s*"([^"]*)",\s*(true|false)\}', specs)
    if not names or not commands:
        raise ValueError("Source catalog structure changed; review the exporter")
    canonical_source = repo / "src/ai/PlatformCapabilityCatalog.cpp"
    canonical_types = designer_insertable_canonical_types(
        canonical_source.read_text(encoding="utf-8-sig"), defaults)
    actual_types = sorted(({name for name, _ in names} | {entry[2] for entry in commands} | canonical_types)
                          - FORBIDDEN_CONTROL_TYPES)
    commands = [entry for entry in commands
                if entry[0].casefold() not in FORBIDDEN_CONTROL_TYPES
                and entry[2].casefold() not in FORBIDDEN_CONTROL_TYPES]
    detail_types = {p.name.removesuffix(".schema.json") for p in (catalogs / "controls/controls").glob("*.schema.json")}
    save(catalogs / "widget-types.json", {
        "sourceFiles": ["src/editor/WidgetDefaults.cpp", "src/editor/bcg_chart_gauge/BCGChartGaugeCatalog.cpp", "src/ai/PlatformCapabilityCatalog.cpp"],
        "types": [{"widgetType": name, "detailedReference":
                    "controls/controls/" + name + ".schema.json" if name in detail_types else None}
                   for name in actual_types],
        "commands": [{"commandKey": key, "displayName": title, "widgetType": kind,
                      "previewPreset": preset, "isGauge": gauge == "true"}
                      for key, title, kind, preset, gauge in commands]})
    apply_control_generation_policy(catalogs)
    if args.types_only:
        print(json.dumps({"success": True, "types": len(actual_types), "commands": len(commands)}))
        return
    provenance = load(catalogs / "native-export-provenance.json")
    for relative, expected in provenance["sourceHashes"].items():
        if digest(repo / relative) != expected:
            raise ValueError("Native source snapshot stale; rerun export_native_catalogs.py: " + relative)
    for relative, expected in provenance["snapshotHashes"].items():
        if Path(relative).stem.casefold() in FORBIDDEN_CONTROL_TYPES:
            continue
        if digest(SKILL / relative) != expected:
            raise ValueError("Native snapshot modified; rerun native exporter: " + relative)
    expected_defaults = set(actual_types) | {entry[0] for entry in commands}
    actual_defaults = {p.stem for p in (catalogs / "controls/authoritative").glob("*.json")
                       if p.stem.casefold() not in FORBIDDEN_CONTROL_TYPES}
    if actual_defaults != expected_defaults:
        raise ValueError("Native defaults must match current type/command set; regenerate and review obsolete snapshots")
    drivers = []
    for plugin in cache["plugins"]:
        name = plugin["driverName"]
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            raise ValueError("Invalid driver name")
        path = catalogs / "devices" / (name + ".meta.txt")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(plugin["meta"], encoding="utf-8")
        # Cache fileName is the real plugin binary basename. The .meta.txt
        # knowledge filename is not the device's persisted driver.file.
        driver_file = plugin.get("fileName")
        if not isinstance(driver_file, str) or not driver_file or "/" in driver_file or "\\" in driver_file:
            raise ValueError("Missing or nonportable native driver fileName: " + name)
        drivers.append({"driverId": name, "file": path.name, "driverFile": driver_file})
    save(catalogs / "devices/index.json", {"applicationVersion": cache.get("applicationVersion"), "drivers": drivers})

    # A portable reader can inspect disputed contract details without the repository.
    explicit = ["src/app/main.cpp", "src/editor/WidgetDefaults.cpp", "src/editor/bcg_chart_gauge/BCGChartGaugeCatalog.cpp",
                "src/workspace/SiteSettingsTypes.h", "src/ai/workspace/HmiAgentQualityGateService.cpp",
                "src/document/RuntimeArtifactValidator.cpp", "src/device/DevicePluginMetadata.cpp",
                "src/workspace/ControlDcValueSelectDialog.cpp", "src/workspace/AddressBindingPayloadUtils.h",
                "src/editor/lua/LuaApiCatalogData.inc", "src/ai/PlatformCapabilityCatalog.cpp",
                "src/ai/ProjectDataCapabilityCatalog.cpp", "src/workspace/TimerPropertyPage.cpp",
                "src/workspace/HttpActionEditorWidget.cpp", "src/workspace/GraphicalQueryActionEditorWidget.cpp",
                "src/workspace/GraphicalMutationActionEditorWidget.cpp", "src/workspace/RemoteDatabaseActionEditorWidget.cpp",
                "tn_ai_app/src/runtime/runtime_lua_util.pkg"]
    explicit += [p.relative_to(repo).as_posix() for folder in ("src/document", "src/interaction", "src/workspace", "src/editor", "src/common", "src/resource")
                 for p in (repo / folder).rglob("*") if p.suffix in (".cpp", ".h", ".inc")]
    discovered = set()
    for document in (SKILL / "references").rglob("*.md"):
        text = document.read_text(encoding="utf-8")
        discovered.update(re.findall(r"(?:tn_ai_app/)?src/[A-Za-z0-9_/-]+\.(?:cpp|h|inc|pkg)\b", text))
    entries = []
    evidence = []
    for relative in sorted(set(explicit) | discovered):
        is_runtime = relative.startswith("tn_ai_app/")
        is_picture = False
        clean = relative.removeprefix("tn_ai_app/")
        source = (runtime if is_runtime else repo) / clean
        if not source.is_file():
            # Some documentation mentions a runtime src/ path with its repo named separately.
            alternative = runtime / clean
            if not alternative.is_file():
                alternative = repo.parent / "draw_meta/fulldraw" / clean
                if not alternative.is_file():
                    raise ValueError("Documented source file is missing: " + relative)
                source, is_picture = alternative, True
            else:
                source, is_runtime = alternative, True
        domain = "picture-library" if is_picture else "runtime" if is_runtime else "designer"
        target = catalogs / "source-contracts" / domain / (clean + ".txt")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        if not is_runtime:
            found = field_evidence(source, clean, catalogs)
            if found: evidence.append(found)
        entries.append({"repository": domain, "source": clean,
                        "file": target.relative_to(catalogs / "source-contracts").as_posix(), "sha256": digest(source)})
    # Documentation may name the same runtime source with and without its
    # repository prefix. Keep one exact snapshot identity, not duplicate rows.
    # The general exporter does not own separately reviewed baselib snapshots.
    # Preserve them verbatim; an explicit provenance plan updates their origin.
    previous_index = catalogs / "source-contracts/index.json"
    if previous_index.is_file():
        for entry in load(previous_index).get("files", []):
            if entry.get("repository") != "baselib":
                continue
            relative = entry.get("file", "")
            target = (catalogs / "source-contracts" / relative).resolve()
            if (not target.is_relative_to((catalogs / "source-contracts").resolve()) or not target.is_file()
                    or digest(target) != entry.get("sha256")):
                raise ValueError("Reviewed baselib snapshot is missing or changed: " + relative)
            entries.append(entry)
    save(catalogs / "source-contracts/index.json", {"files": unique_source_contracts(entries)})
    save(catalogs / "field-evidence/index.json", {"scope": "Source-key search index; not a validation allowlist", "files": evidence})
    structured_catalogs(catalogs, repo)
    schema_sync = synchronize_control_schemas(catalogs, runtime_widget_schemas,
                                             runtime_schema_output=args.runtime_schema_output)
    # Schema synchronization may add native types that had no dedicated schema
    # snapshot. Keep the consumer source hashes tied to the actual canonical files.
    for source in sorted(runtime_widget_schemas.glob("*.schema.json")):
        source_hashes[source.relative_to(repo).as_posix()] = digest(source)
    # Gallery inventory is queried live, never regenerated into the skill.
    version_text = (repo / "src/app/designer_version.h").read_text(encoding="utf-8-sig")
    version = re.search(r'#define\s+TN_HMI_DESIGNER_VERSION\s+"([^"]+)"', version_text)
    hashes = {p.relative_to(SKILL).as_posix(): digest(p) for p in consumer_files(SKILL)
              if p != catalogs / "package.json"}
    existing_package = load(catalogs / "package.json") if (catalogs / "package.json").is_file() else {}
    skill_version = args.skill_version if args.skill_version is not None else existing_package.get("skillVersion", 1)
    if type(skill_version) is not int or skill_version < 1:
        raise ValueError("--skill-version must be a positive integer")
    save(catalogs / "package.json", {"skillVersion": skill_version, "sourceSchemaVersion": 1,
        "designerSourceVersion": version.group(1) if version else "unknown",
        "deviceCatalogVersion": cache.get("applicationVersion"),
        "createdUtc": datetime.now(timezone.utc).isoformat(), "generationRequiresDesigner": False,
        "consumerExcludedPaths": ["catalogs/pictures", "assets/picture-previews"],
        "previewPolicy": "No gallery inventory or semantic snapshots. Query the actual hmi_picture database through the native tool; preserve assets/examples screenshots.",
        "sourceHashes": source_hashes, "filesSha256": hashes})
    print(json.dumps({"success": True, "types": len(actual_types), "commands": len(commands),
                      "drivers": len(drivers), "sourceContracts": len(entries),
                      "controlSchemaSync": {"nativeTypes": schema_sync["nativeTypes"],
                                            "generated": schema_sync["generated"],
                                            "writtenRuntime": len(schema_sync["writtenRuntime"]),
                                            "writtenPackage": len(schema_sync["writtenPackage"])}}))


if __name__ == "__main__":
    main()
