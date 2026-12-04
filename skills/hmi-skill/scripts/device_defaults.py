"""Typed new-device knowledge queries; no TN process, source repo, DLL or I/O probes."""
from copy import deepcopy
import csv
import hashlib
import json
from pathlib import Path
import re

MODES = ("wizardInitial", "metadataPreset")
CAPABILITY = "catalogs/devices/wizard-initial.json"
PROVENANCE = "catalogs/devices/wizard-initial-provenance.json"
BUSINESS_FIELDS = ("deviceId", "location", "deviceCode", "displayName", "enabled", "featureFlags")
SENSITIVE_FIELD = re.compile(r"password|passwd|secret|token|api[_-]?key|credential", re.I)
FIXED = {"tcp_ip": "ipAddress", "tcp_port": "port", "com_port": "port",
         "baud_rate": "baudRate", "data_bits": "dataBits", "stop_bits": "stopBits", "parity": "parity"}


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key: " + key)
        result[key] = value
    return result


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=_pairs,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Nonfinite JSON: " + value)))


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _verified(skill, relative, manifest):
    path = (skill / relative).resolve()
    if not path.is_relative_to(skill.resolve()) or not path.is_file():
        raise ValueError("Missing/nonportable device knowledge: " + relative)
    expected = manifest.get("filesSha256", {}).get(relative)
    if not expected or digest(path) != expected:
        raise ValueError("Device knowledge hash mismatch or unsealed snapshot: " + relative)
    return path


def _metadata(path):
    sections = {"header": []}
    section = "header"
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith(("#", ";")):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].lower()
            sections.setdefault(section, [])
        else:
            sections[section].append([v.strip() for v in next(csv.reader([line]))])
    return sections


def _integer(value, label):
    if not isinstance(value, str) or not re.fullmatch(r"[+-]?\d+", value.strip()):
        raise ValueError("Invalid integer metadata: " + label)
    result = int(value)
    if not -(2 ** 31) <= result < 2 ** 31:
        raise ValueError("Integer metadata outside native int range: " + label)
    return result


def _validate_native(profile, driver_id, binary, model):
    draft = profile["deviceDefaults"]
    if not isinstance(draft, dict) or any(key in draft for key in BUSINESS_FIELDS):
        raise ValueError("Native draft shape or business-field leakage")
    if type(draft.get("schemaVersion")) is not int or draft["schemaVersion"] != 1:
        raise ValueError("Native draft schema mismatch")
    for name, keys in {"driver": {"name", "code", "file", "companyName", "companyAlias"},
                       "connection": {"ipAddress", "port", "stationNumber", "baudRate", "dataBits", "stopBits", "parity", "packInterval"},
                       "interface": {"mode", "code"}, "limits": {"maxReadCommandSize", "maxWriteCommandSize"}}.items():
        if not isinstance(draft.get(name), dict) or not keys <= set(draft[name]):
            raise ValueError("Native draft required fields missing: " + name)
    if draft.get("driverId") != driver_id or draft.get("interfaceId") != driver_id:
        raise ValueError("Native draft driver identity mismatch")
    if draft["driver"].get("file") != binary or any(type(v) is not str for v in draft["driver"].values()):
        raise ValueError("Native driver identity/type mismatch")
    for name, value in draft["connection"].items():
        wanted = str if name in ("ipAddress", "parity") else int
        if type(value) is not wanted:
            raise ValueError("Native connection type mismatch: " + name)
    if any(type(v) is not int for v in draft["limits"].values()) or any(type(v) is not int for v in draft["interface"].values()):
        raise ValueError("Native limits/interface integer type mismatch")
    if draft.get("points") != [] or draft.get("members") != []:
        raise ValueError("Native new-device defaults must not introduce points/members")
    properties = draft["driverProperties"]
    if any(type(properties.get("parameter" + str(i))) is not int for i in range(1, 6)):
        raise ValueError("Native legacy parameter type mismatch")
    ext = properties["extProperties"]
    types = profile["typedExtProperties"]
    if ext.get("model") != model or set(ext) != set(types):
        raise ValueError("Native model/typed parameter key mismatch")
    for key, value in ext.items():
        record = types[key]
        expected_type = {"QString": str, "int": int, "bool": bool, "double": float}.get(record.get("qtTypeName"))
        if expected_type is None or type(value) is not expected_type or type(record["value"]) is not type(value) or record["value"] != value:
            raise ValueError("Native typed parameter evidence mismatch: " + key)


def _selection(sections, requested_model, requested_interface):
    models = [r for r in sections.get("models", []) if len(r) >= 4 and r[0] == "model"
              and r[1].casefold() == requested_model.casefold()]
    if len(models) != 1:
        raise ValueError("Typed defaults require one exact model CODE, not an ambiguous display name")
    row = models[0]
    interfaces = [v.strip() for cell in row[3:] for v in re.split(r"[;,]", cell) if v.strip()]
    matches = [v for v in interfaces if v.casefold() == requested_interface.casefold()]
    if len(matches) != 1 or matches[0].casefold() not in ("ethernet", "com"):
        raise ValueError("Typed defaults require one exact metadata interface (Ethernet or COM)")
    model, interface = row[1], matches[0]
    defaults = {}
    for r in sections.get("defaults", []):
        if len(r) >= 4 and r[0] == model and r[1] == interface:
            if r[2] in defaults:
                raise ValueError("Ambiguous duplicate default: " + r[2])
            defaults[r[2]] = r[3]
    if not defaults:
        raise ValueError("Selected interface has no declared defaults")
    limits = [r for r in sections.get("model_segment_sets", [])
              if len(r) >= 4 and r[1] == model and r[2] == interface]
    if len(limits) != 1:
        raise ValueError("Missing/ambiguous exact interface limits declaration")
    row = limits[0]
    sizes, limit_origins = [], []
    for index, key in ((4, "max_read"), (5, "max_write")):
        declared = len(row) > index
        value = _integer(row[index], "transfer limit " + key) if declared else 0
        if value < 0:
            raise ValueError("Negative transfer limit metadata: " + key)
        sizes.append(value)
        limit_origins.append({"metadataField": key, "declared": declared, "rawValue": row[index] if declared else None,
                              "projectedValue": value,
                              "kind": "declaredMetadataInteger" if declared else "nativeParserDefault",
                              "source": "model_segment_sets column " + str(index + 1) if declared else
                              "src/device/DevicePluginMetadata.cpp::parsePluginMetaDefinition: missing columns.value(...).trimmed().toInt() yields 0"})
    return model, interface, "tcp" if interface.casefold() == "ethernet" else "com", defaults, sizes, limit_origins


def _sensitive_default_evidence(ext_properties, mode, defaults, params, skill, metadata_path):
    """Describe nonempty credential-like defaults without duplicating their values."""
    parameter_defaults = {row[0]: row[2] for row in params if len(row) >= 3}
    metadata_file = metadata_path.relative_to(skill.resolve()).as_posix()
    metadata_sha256 = digest(metadata_path)
    entries, warnings = [], []
    for key, value in sorted(ext_properties.items(), key=lambda item: item[0].casefold()):
        if not SENSITIVE_FIELD.search(key) or value is None or value == "":
            continue
        if key in defaults and str(value) == defaults[key]:
            origin = "selectedInterfaceDefault"
        elif key in parameter_defaults and str(value) == parameter_defaults[key]:
            origin = "globalParameterDefault"
        elif mode == "wizardInitial":
            origin = "nativeWizardInitialValue"
        else:
            origin = "metadataProjectionValue"
        field_path = "driverProperties.extProperties." + key
        entry = {"fieldName": key, "path": field_path, "origin": origin,
                 "sourceMetadataFile": metadata_file,
                 "sourceMetadataSha256": metadata_sha256,
                 "nonEmptyDefault": True, "userProvided": False,
                 "requiresOperatorReviewBeforeCommunication": True}
        entries.append(entry)
        metadata_default = origin in ("selectedInterfaceDefault", "globalParameterDefault")
        warnings.append({
            "code": "metadata_default_not_user_credential" if metadata_default
                else "native_initial_not_user_credential",
            "path": field_path,
            "origin": origin,
            "sourceMetadataFile": metadata_file,
            "sourceMetadataSha256": metadata_sha256,
            "message": "This nonempty sensitive default is not a user-provided credential or authorization. Confirm it with the operator before enabling or communicating; a disabled static draft may retain the exact typed default."})
    return entries, warnings


def create_defaults(skill, driver_id, model, interface, mode):
    """Return a fragment, never allocate IDs/paths or write/enable a device."""
    if mode not in MODES or not model or not interface:
        raise ValueError("--draft-mode requires an explicit mode, exact --model and --interface")
    skill = Path(skill)
    manifest = read_json(skill / "catalogs/package.json")
    index = read_json(_verified(skill, "catalogs/devices/index.json", manifest))
    drivers = [d for d in index["drivers"] if d["driverId"].casefold() == driver_id.casefold()]
    if len(drivers) != 1:
        raise ValueError("Unknown/ambiguous driverId")
    entry = drivers[0]
    driver_id = entry["driverId"]
    binary = entry.get("driverFile")
    if not isinstance(binary, str) or not binary or any(c in binary for c in "/\\:"):
        raise ValueError("Missing/nonportable native driverFile; never infer it from metadataFile")
    metadata_path = _verified(skill, "catalogs/devices/" + entry["file"], manifest)
    sections = _metadata(metadata_path)
    model, interface, protocol, defaults, sizes, limit_origins = _selection(sections, model, interface)
    provenance = read_json(_verified(skill, PROVENANCE, manifest))
    capability_path = _verified(skill, CAPABILITY, manifest)
    if provenance.get("capabilitySha256") != digest(capability_path):
        raise ValueError("Native device capability provenance mismatch")
    capability = read_json(capability_path)
    if capability.get("kind") != "tn-hmi-device-wizard-initial-capabilities" or capability.get("schemaVersion") != 1:
        raise ValueError("Unsupported native device capability schema")
    if capability.get("sourceSha256") != provenance.get("sourceSha256") or capability.get("cacheSha256") != provenance.get("cacheSha256"):
        raise ValueError("Native device source/cache provenance drift")
    profiles = [p for p in capability["profiles"] if
                (p["driverId"], p["modelCode"], p["protocol"]) == (driver_id, model, protocol)]
    metadata_text_hash = hashlib.sha256(metadata_path.read_text(encoding="utf-8-sig").replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")).hexdigest()
    if len(profiles) != 1 or profiles[0]["metadataFileSha256"] != digest(metadata_path) or profiles[0]["metadataTextSha256"] != metadata_text_hash:
        raise ValueError("Native device profile missing, ambiguous or stale for current metadata")
    _validate_native(profiles[0], driver_id, binary, model)
    native = deepcopy(profiles[0]["deviceDefaults"])
    warnings, conflicts, required_values = [], [], []
    for origin in limit_origins:
        if not origin["declared"]:
            warnings.append({"code": "transfer_limit_not_declared", **origin,
                             "message": "0 is the native parser fallback for an absent limit column, not a declared or measured protocol capacity."})
    origins = {"driver": "native cached identity + AddDeviceDialog::applyToDevice",
               "interface": "explicit selected protocol + AddDeviceDialog::applyToDevice",
               "connection": "AddDeviceDialog::loadEntryConfiguration/applyToDevice; TCP IP resolveDefaultTcpIp, actual spin-box clamp and selected COM text",
               "connection.stationNumber": "DeviceDefinition initial 0; wizard does not copy dev_addr/station_no",
               "limits": "DeviceDefinition initial 0/0; wizard applyToDevice does not assign limits",
               "driver.companyAlias": "AddDeviceDialog::applyToDevice writes native companyName, not implementationName",
               "driverProperties.parameter1..parameter5": "DeviceDefinition initial integers 0",
               "driverProperties": "native initial parameter table/advanced defaults; advanced dialog NOT confirmed"}
    params = sections.get("params", [])
    param_names = [r[0] for r in params if len(r) >= 5]
    if len(param_names) != len(set(param_names)) or any(len(r) < 5 for r in params):
        raise ValueError("Invalid/ambiguous parameter definitions")
    draft = native
    if mode == "metadataPreset":
        draft = {"schemaVersion": 1, "driverId": driver_id, "driver": deepcopy(native["driver"]),
                 "interfaceId": driver_id, "interface": {"mode": 2, "code": 3} if protocol == "tcp" else {"mode": 1, "code": 1},
                 "connection": {"ipAddress": "", "port": 0, "stationNumber": 0, "baudRate": 9600,
                                "dataBits": 8, "stopBits": 1, "parity": "N", "packInterval": 5},
                 "limits": dict(zip(("maxReadCommandSize", "maxWriteCommandSize"), sizes)),
                 "driverProperties": {"parameter" + str(i): 0 for i in range(1, 6)}, "points": [], "members": []}
        connection = draft["connection"]
        active = ("tcp_ip", "tcp_port") if protocol == "tcp" else ("com_port", "baud_rate", "data_bits", "stop_bits", "parity")
        for key in active:
            if key not in defaults:
                required_values.append("connection." + FIXED[key])
                continue
            connection[FIXED[key]] = defaults[key] if key in ("tcp_ip", "parity") else _integer(defaults[key], key)
        if "station_number" in defaults:
            connection["stationNumber"] = _integer(defaults["station_number"], "station_number")
        ext = {"model": model, "protocol": protocol}
        for row in params:
            key = row[0]
            if key.casefold() == "model" or key.casefold() in FIXED or key.casefold() in ("max_read", "max_write"):
                continue
            value = defaults.get(key, row[2])
            options = [v.strip() for v in row[3].split(";") if v.strip()]
            ext[key] = value
            origins["driverProperties.extProperties." + key] = "selected interface defaults" if key in defaults else "global params default"
            if options and value not in options:
                conflicts.append({"code": "metadata_default_outside_options", "path": "driverProperties.extProperties." + key,
                                  "value": value, "options": options})
        for key, value in defaults.items():
            if "timeout" in key.casefold():
                ext[key] = value
        ext.update(max_read=sizes[0], max_write=sizes[1])
        draft["driverProperties"]["extProperties"] = ext
        origins.update({"connection": "selected interface fixed defaults; other fields retain DeviceDefinition core initial values",
                        "limits": "see transferLimitOrigins: declared selected-interface integers or explicitly labeled native parser defaults",
                        "driverProperties": "global declared parameter strings overridden by selected interface defaults; no UI-global override",
                        "driverProperties.extProperties.max_read/max_write": "see transferLimitOrigins; do not label an absent limit as explicitly declared"})
        if protocol == "tcp" and not connection["ipAddress"].strip():
            required_values.append("connection.ipAddress")
        port_range = (1, 65535) if protocol == "tcp" else (1, 256)
        if not port_range[0] <= connection["port"] <= port_range[1]:
            required_values.append("connection.port")
            conflicts.append({"code": "metadata_port_needs_user_value", "path": "connection.port", "value": connection["port"], "range": port_range})
    ext = draft["driverProperties"]["extProperties"]
    sensitive_default_fields, sensitive_warnings = _sensitive_default_evidence(
        ext, mode, defaults, params, skill, metadata_path)
    warnings.extend(sensitive_warnings)
    if ext.get("protocol") != protocol:
        conflicts.append({"code": "protocol_key_semantic_collision", "path": "driverProperties.extProperties.protocol",
                          "transportProtocol": protocol, "savedParameter": ext.get("protocol"),
                          "message": "One persisted key contains driver protocol semantics; do not invent protocol_mode or treat UI output as communication proof."})
    for key, value in defaults.items():
        if key in ext and ext[key] != value and key not in ("max_read", "max_write"):
            warnings.append({"code": "selected_metadata_differs_from_projection", "path": "driverProperties.extProperties." + key,
                             "metadataValue": value, "projectedValue": ext[key]})
    if mode == "wizardInitial" and draft["connection"]["ipAddress"] == "127.0.0.1":
        warnings.append({"code": "ui_loopback_initial_value", "message": "UI initial value, not discovered hardware and not permission to connect."})
    if mode == "wizardInitial":
        port_range = (1, 65535) if protocol == "tcp" else (1, 256)
        port = draft["connection"]["port"]
        if not port_range[0] <= port <= port_range[1]:
            required_values.append("connection.port")
            warnings.append({"code": "wizard_port_requires_user_value", "path": "connection.port", "value": port,
                             "range": port_range, "message": "Actual wizard value retained; this fragment is not ready as a complete configured device until the port is resolved."})
    metadata_hash = digest(metadata_path)
    return {"schemaVersion": 1, "projectionMode": mode,
            "selection": {"driverId": driver_id, "modelCode": model, "interfaceName": interface, "transportProtocol": protocol},
            "deviceDefaults": draft, "fieldOrigins": origins, "warnings": warnings, "conflicts": conflicts,
            "sensitiveDefaultFields": sensitive_default_fields,
            "transferLimitOrigins": limit_origins,
            "parameterDefinitions": [{"name": r[0], "displayName": r[1], "globalDefault": r[2],
                                      "selectedInterfaceDefault": defaults.get(r[0]),
                                      "options": [v.strip() for v in r[3].split(";") if v.strip()],
                                      "description": r[4]} for r in params],
            "readiness": {"typedFragmentAvailable": True, "completeDevice": False,
                          "requiresUserValues": sorted(set(required_values)),
                          "requiresSemanticConfirmation": bool(conflicts or warnings or sensitive_default_fields),
                          "requiresSensitiveDefaultReview": bool(sensitive_default_fields),
                          "confirmationScope": "Before relying on configuration semantics or enabling communication; a requested disabled static wizard snapshot may still be assembled with warnings disclosed",
                          "runtimeOrCommunicationValidated": False},
            "requiredAssemblyFields": list(BUSINESS_FIELDS), "preserveExistingTypedValues": True,
            "identity": {"skillVersion": manifest.get("skillVersion"), "metadataSha256": metadata_hash,
                         "nativeCapabilitySha256": provenance["capabilitySha256"], "projectionSchemaVersion": 1,
                         "metadataTextLanguage": capability.get("metadataTextLanguage")}}
