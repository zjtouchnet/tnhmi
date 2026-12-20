"""Offline custom_lua instance configuration. Never evaluate Lua or access a device."""
from collections import defaultdict
import ipaddress
import re

from device_defaults import FIXED, SENSITIVE_FIELD
import hmi_tasks as io
from project_references import point_access


def standard_candidates(model, interface):
    """Catch exact offline catalog hits. Only the host knows the full installed catalog."""
    from catalog import CATALOGS, device_summary

    matches = []
    for entry in io.read_json(CATALOGS / "devices/index.json")["drivers"]:
        if entry["driverId"] in ("custom_lua", "custom_tcp_lua"):
            continue
        driver = device_summary(entry["driverId"], entry["file"], entry.get("driverFile"))
        for row in driver["models"]:
            ports = {"TCP" if p.casefold() == "ethernet" else p.upper() for p in row["interfaces"]}
            if interface in ports and model.casefold() in {v.casefold() for v in row["values"]}:
                matches.append(entry["driverId"])
                break
    return matches


def require(ok, detail):
    if not ok:
        raise io.TaskError("invalid_custom_lua", detail)


def text(value):
    return (isinstance(value, str) and value and value == value.strip()
            and len(value.encode("utf-8")) < 128 and value.isprintable())


def decimal(value, key, low=0, high=2147483647):
    require(re.fullmatch("[0-9]{1,10}", str(value)) and low <= int(value) <= high,
            "Check " + key + " in the manual and site configuration")
    return int(value)


def profile(source, model, interface):
    """Resolve one exact model/port pair, not the plugin's generic VAR profile."""
    require(isinstance(source, str) and "\0" not in source and len(source.encode()) <= 131072,
            "Expected UTF-8 Lua source up to 131072 bytes without NUL")
    header, end, body = source.removeprefix("\ufeff").replace("\r\n", "\n").partition("]=]")
    require(header.startswith("--[=[\nversion,1\n") and header.endswith("\n") and end and body.startswith("\n"),
            "Expected a leading version,1 static metadata block")
    require(body.strip(), "Missing Lua source after metadata")
    require(text(model) and interface in ("TCP", "COM"), "Specify model and TCP or COM")
    sections = defaultdict(list)
    section = ""
    for line in header.splitlines()[1:]:
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
        elif line:
            sections[section].append([cell.strip() for cell in line.split(",")])
    for name, count in (("models", 4), ("defaults", 4), ("params", 5), ("model_segment_sets", 6),
                        ("segments", 7), ("segment_data_types", 3), ("address_grammars", 5)):
        require(all(len(row) == count for row in sections[name]), "Invalid metadata row in " + name)
    company = [r[2] for r in sections[""] if r[0] == "company" and len(r) == 5 and text(r[2])]
    models = [r for r in sections["models"] if r[:2] == ["model", model]]

    def port(name):
        return "TCP" if name == "Ethernet" else name

    require(len(company) == len(models) == 1 and interface in map(port, models[0][3].split(";")),
            "Unknown or ambiguous manufacturer, model or interface")
    sets = [r for r in sections["model_segment_sets"]
            if r[:2] == ["model_segment_set", model] and port(r[2]) == interface]
    require(len(sets) == 1 and text(sets[0][3]), "Expected one segment set for this model and interface")
    group = sets[0][3]

    def named(rows):
        result = {}
        for key, *values in rows:
            require(text(key) and key not in result, "Empty or duplicate metadata key")
            result[key] = values
        return result

    defaults = {k: v[0] for k, v in named(r[2:] for r in sections["defaults"]
                                        if r[0] == model and port(r[1]) == interface).items()}
    params = named(sections["params"])
    require(all(k != "lua_script" and not k.startswith("$") and len(k.encode()) < 64 for k in params),
            "Reserved or oversized parameter name")
    segments, types, grammar = [named(r[1:] for r in sections[key] if r[0] == group)
                                for key in ("segments", "segment_data_types", "address_grammars")]
    require(segments and types.keys() <= segments.keys() and grammar.keys() <= segments.keys(),
            "Missing segments or references to undeclared segments")
    for _, lo, hi, bits, mode in segments.values():
        require(not bits and mode in ("r", "w", "rw") and
                (not lo and not hi or decimal(lo, "minimum") <= decimal(hi, "maximum")), "Invalid segment")
    return dict(company=company[0], defaults=defaults, params=params, segments=segments, types=types,
                group=group, grammar=grammar, limits=[decimal(n, "block limit") for n in sets[0][4:]])


def capability(device, errors):
    """Use the saved instance metadata for deep checks, even without an installed plugin."""
    ext = device["driverProperties"]["extProperties"]
    try:
        require(device.get("driver", {}).get("file") == "custom_lua.dll", "Incorrect logical driver name")
        meta = profile(ext["lua_script"], ext.get("model"), {1: "COM", 2: "TCP"}.get(device["interface"]["mode"]))
        for point in device.get("points", []):
            check_point(meta, point)
    except (io.TaskError, AttributeError, KeyError, TypeError) as error:
        errors.append("custom_lua: " + str(error))
        return None
    return dict(entry={"driverFile": "custom_lua.dll"}, modelKnown=True, interfaceKnown=True,
                declaredProperties=list(meta["params"]),
                segments=[[meta["group"], key, *values] for key, values in meta["segments"].items()])


def check_point(meta, point):
    segment, address = point.get("segment"), point.get("address")
    require(text(segment) and segment in meta["segments"] and text(address), "Check segment and address")
    _, lo, hi, _, mode = meta["segments"][segment]
    access = point_access(point)
    require({"read": "r", "write": "w", "readWrite": "rw"}.get(access, "?") in mode,
            "Point access exceeds segment permissions")
    if lo:
        decimal(address, "address", int(lo), int(hi))
    if segment in meta["grammar"]:
        kind, pattern, options = meta["grammar"][segment]
        require(options == "allowArray=false" and (kind == "enum" and address in pattern.split("|")
                or kind == "regex" and pattern == "^.+$"), "Address outside the declared grammar")
    dtype = point.get("dataType")
    require(dtype in ("BOOL", "INT8", "INT16", "INT32", "INT64", "UINT8", "UINT16", "UINT32",
                      "UINT64", "BCD16", "BCD32", "BCD64", "REAL32", "REAL64", "STRING", "RAW"),
            "Unknown custom_lua point type")
    if segment in meta["types"]:
        declared = meta["types"][segment][0].upper()
        require(dtype == {"FLOAT": "REAL32", "DOUBLE": "REAL64"}.get(declared, declared),
                "Point type disagrees with the script")
    length = point.get("length")
    require(type(length) is int and 1 <= length <= (65536 if dtype in ("STRING", "RAW") else 1),
            "Expected scalar length 1 or an explicit STRING/RAW byte capacity")


def connection(meta, op):
    overrides = op.get("parameters", {})
    network = op["interface"] == "TCP"
    keys = {"tcp_ip", "tcp_port"} if network else {"com_port", "baud_rate", "data_bits", "stop_bits", "parity"}
    require(isinstance(overrides, dict) and overrides.keys() <= keys | meta["params"].keys(),
            "Use interface parameters declared by the script")
    values = dict(meta["defaults"], **overrides)
    ext = {}
    for k, v in values.items():
        require(type(v) in (str, int) and len(str(v).encode()) < 256 and "\0" not in str(v)
                and not (v and SENSITIVE_FIELD.search(k)), "Invalid, sensitive or oversized parameter: " + k)
        if k not in FIXED:
            require(k in meta["params"] and k not in ("model", "protocol", "max_read", "max_write"),
                    "Declare parameter in [params]: " + k)
            choices = meta["params"][k][2]
            require(not choices or str(v) in choices.split(";"), "Invalid choice for " + k)
            ext[k] = str(v)
    transport = ext.get("transport")
    allowed = ("tcp", "udp", "listen", "http", "https", "mb_tcp", "mb_rtutcp") if network else ("com", "mb_rtu", "mb_ascii")
    require(transport in allowed, "Transport does not match the selected interface")
    decimal(ext.get("timeout"), "timeout", 1)
    station = decimal(ext.get("dev_addr", "0"), "dev_addr")
    if transport.startswith("mb_"):
        require(1 <= station <= 247, "Confirm the Modbus station")
    if network:
        for key in (["tcp_ip", "peer_ip"] if transport == "listen" else ["tcp_ip"]):
            try:
                ipaddress.ip_address(str(overrides.get(key, "")))
            except ValueError:
                raise io.TaskError("invalid_custom_lua", "Confirm site address: " + key) from None
        conn = dict(ipAddress=overrides["tcp_ip"], port=decimal(values.get("tcp_port"), "tcp_port", 1, 65535))
    else:
        parity = str(values.get("parity"))
        require(parity in ("0", "1", "2"), "Confirm serial parity (0/1/2)")
        conn = dict(port=decimal(overrides.get("com_port"), "com_port", 1, 65535),
                    baudRate=decimal(values.get("baud_rate"), "baud_rate", 1),
                    dataBits=decimal(values.get("data_bits"), "data_bits", 5, 8),
                    stopBits=decimal(values.get("stop_bits"), "stop_bits", 1, 2), parity="NOE"[int(parity)])
    conn["stationNumber"] = station
    ext.update(model=op["model"], protocol=("udp" if transport == "udp" else "tcp") if network else "com",
               lua_script=op["luaScript"], max_read=meta["limits"][0], max_write=meta["limits"][1])
    return conn, ext


def create_disabled(snapshot, op):
    from file_round import _check_lua

    require(op.keys() <= {"op", "id", "deviceCode", "displayName", "model", "interface",
                          "luaScript", "parameters", "points"} and text(op.get("deviceCode"))
            and text(op.get("displayName")), "Specify one new device code, display name and script")
    require(text(op.get("model")) and op.get("interface") in ("TCP", "COM"), "Confirm model and interface")
    matches = standard_candidates(op["model"], op["interface"])
    if matches:
        raise io.TaskError("standard_driver_candidate",
                           "Check the built-in protocol first. Use add-device-and-points for " + ", ".join(matches))
    meta = profile(op.get("luaScript"), op.get("model"), op.get("interface"))
    conn, ext = connection(meta, op)
    devices = [doc for path, doc in snapshot.documents.items() if path.parent == snapshot.devices]
    for other in devices:
        if other.get("driverId") != "custom_lua":
            continue
        endpoint = other.get("connection", {})
        if (other.get("interface", {}).get("mode") == (2 if op["interface"] == "TCP" else 1)
                and all(endpoint.get(k) == conn.get(k) for k in ("ipAddress", "port", "stationNumber"))):
            raise io.TaskError("endpoint_exists", "Review the existing custom_lua device before creating another")

    def last(ids):
        return max([1000] + [decimal(i, "existing ID") for i in ids if re.fullmatch("[0-9]+", str(i))])

    device_id = str(last(d["deviceId"] for d in devices) + 1)
    point_id = last(p["pointId"] for d in devices for p in d.get("points", []))
    rows = op.get("points")
    require(isinstance(rows, list) and 1 <= len(rows) <= 1000 and point_id + len(rows) <= 2147483647
            and int(device_id) <= 2147483647, "Expected 1..1000 points and available IDs")
    points, names, addresses = [], set(), set()
    for row in rows:
        require(isinstance(row, dict) and row.keys() <= {"name", "segment", "address", "dataType",
                "length", "unit", "cycleMs", "description"} and text(row.get("name"))
                and (row.get("unit", "") == "" or text(row["unit"])) and isinstance(row.get("description", ""), str),
                "Use named read points with native address and type")
        cycle = row.get("cycleMs")
        require(type(cycle) is int and 1 <= cycle <= 2147483647, "Confirm point cycleMs")
        point_id += 1
        name = row["name"]
        p = dict(row, pointId=str(point_id), displayName=name, accessMode="read",
                 sampling=dict(enabled=True, periodMilliseconds=cycle), reporting=dict(change=False, cycleSeconds=0))
        p.pop("cycleMs")
        p.setdefault("length", None if p.get("dataType") in ("STRING", "RAW") else 1)
        p["fields"] = dict(var_name=name, var_unit=p.pop("unit", ""), data_len=p["length"], bit_start=-1,
                           read_write_type=0, get_cycle=cycle, is_collect=1)
        check_point(meta, p)
        key = (p["segment"], p["address"])
        require(name.casefold() not in names and key not in addresses, "Duplicate name or address")
        names.add(name.casefold())
        addresses.add(key)
        points.append(p)
    try:
        require(_check_lua("custom_lua.lua", op["luaScript"].encode()) == "passed",
                "Use the packaged Lua 5.1 host (TN_HMI_LUA_PATH) for syntax checking")
    except ValueError as error:
        raise io.TaskError("invalid_custom_lua", str(error)) from error
    network = op["interface"] == "TCP"
    return dict(schemaVersion=1, deviceId=device_id, driverId="custom_lua", interfaceId="custom_lua",
                deviceCode=op["deviceCode"], displayName=op["displayName"], enabled=False, featureFlags=0,
                location=dict(locationId="default", displayName="Default", locationCode="default"),
                driver=dict(name="custom_lua", code="custom_lua", file="custom_lua.dll",
                            companyName=meta["company"], companyAlias=meta["company"]),
                interface=dict(mode=2, code=3) if network else dict(mode=1, code=1), connection=conn,
                limits=dict(maxReadCommandSize=meta["limits"][0], maxWriteCommandSize=meta["limits"][1]),
                driverProperties=dict(extProperties=ext), points=points, members=[])
