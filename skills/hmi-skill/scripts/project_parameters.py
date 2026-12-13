"""Read-only .tnp checks matching SourceProjectDataDocument and PidLoopConfig."""
import math
import re


def _rows(parent, key, prefix, errors):
    path = prefix + key
    rows = parent.get(key, [])
    if not isinstance(rows, list):
        errors.append(f"{path} must be an array")
        return
    for i, row in enumerate(rows):
        if isinstance(row, dict):
            yield row, f"{path}[{i}]"
        else:
            errors.append(f"{path}[{i}] must be an object")


def _text(row, key, path, errors, seen=None):
    raw = row.get(key)
    if not isinstance(raw, str) or not raw.strip():
        errors.append(f"{path}.{key}: missing nonempty string")
        return ""
    value = raw.strip()
    if seen is not None:
        if value.casefold() in seen:
            errors.append(f"{path}.{key}: duplicate {key}")
        seen.add(value.casefold())
    return value


def _integer(value):
    return type(value) is int or (type(value) is float and value.is_integer())


def _positive(row, keys, path, errors):
    for key in keys:
        if key in row and not (_integer(row[key]) and 1 <= row[key] <= 2147483647):
            errors.append(f"{path}.{key}: expected a positive integer")


# Values are scalars, including when the PLC transfer width is greater than 1.
# The native editor stores empty cells as "". Unset cells are permitted.
def _recipe_value(kind, value):
    kind = kind.upper()
    text = value.strip() if isinstance(value, str) else None
    if text == "":
        return True
    if kind in ("STRING", "RAW", "ASCII", "UNICODE", "HIGHLOW"):
        return text is not None
    if kind == "BOOL":
        return text.casefold() in ("0", "1", "true", "false") if text else value in (0, 1)
    if kind in ("FLOAT", "REAL32", "REAL64"):
        if text and not re.fullmatch(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", text):
            return False
        if text is None and type(value) not in (int, float):
            return False
        try:
            number = float(value)
        except (ValueError, OverflowError):
            return False
        return math.isfinite(number) and (kind == "REAL64" or abs(number) <= 3.4028234663852886e38)
    match = re.fullmatch(r"(U?INT|BCD|HEX|BIN)(8|16|32|64)", kind)
    if not match:
        return False
    base, size = match[1], int(match[2])
    if base in ("HEX", "BIN"):
        if size not in (16, 32):
            return False
        if text is not None:
            pattern = rf"(?:0x)?[0-9a-f]{{1,{size//4}}}" if base == "HEX" else rf"(?:0b)?[01]{{1,{size}}}"
            return bool(re.fullmatch(pattern, text, re.IGNORECASE))
    if base == "BCD" and size == 8:
        return False
    if text is not None:
        if not re.fullmatch(r"-?[0-9]+" if base == "INT" else r"[0-9]+", text):
            return False
        digits = text.lstrip("-").lstrip("0")
        if len(digits) > 20:
            return False
        value = int(digits or "0") * (-1 if text.startswith("-") else 1)
    elif not _integer(value) or abs(value) > 2**53-1:
        return False
    if base == "INT":
        return -(2**(size-1)) <= value < 2**(size-1)
    return 0 <= value < (10**(size//4) if base == "BCD" else 2**size)


def _recipes(manifest, devices, errors):
    ids = set()
    for recipe, path in _rows(manifest, "recipes", "", errors):
        _text(recipe, "recipeId", path, errors, ids)
        fields, types = set(), {}
        for field, at in _rows(recipe, "parameters", path+".", errors):
            name = _text(field, "fieldName", at, errors, fields)
            types[name] = _text(field, "dataType", at, errors)
            _positive(field, ("dataLength", "displayWidth"), at, errors)
            places = field.get("decimalPlaces", 0)
            if not _integer(places) or places < 0:
                errors.append(f"{at}.decimalPlaces: expected a nonnegative integer")
        names, selected = set(), False
        for record, at in _rows(recipe, "records", path+".", errors):
            _text(record, "recordName", at, errors, names)
            if record.get("selected") is True:
                if selected:
                    errors.append(f"{at}.selected: only one record can be selected per recipe")
                selected = True
            values = record.get("values")
            if not isinstance(values, dict):
                errors.append(f"{at}.values: expected an object")
                continue
            for name, value in values.items():
                if name not in types:  # Record keys are exact even though declarations must be unique ignoring case.
                    errors.append(f"{at}.values.{name}: unknown recipe field")
                elif not _recipe_value(types[name], value):
                    errors.append(f"{at}.values.{name}: invalid {types[name]} value")
        target_ids = set()
        for target, at in _rows(recipe, "plcTargets", path+".", errors):
            device = _text(target, "deviceId", at, errors, target_ids)
            if device and device.casefold() not in devices:
                errors.append(f"{at}.deviceId: missing device {device}")
            _positive(target, ("addressUnitBytes", "timeoutSeconds"), at, errors)
            mode = target.get("addressMode", "continuous")
            if not isinstance(mode, str) or mode.casefold() not in ("continuous", "individual"):
                errors.append(at + ".addressMode must be continuous or individual; mapping is not an implemented address mode")
            transfer = target.get("transferMode", "direct")
            if not isinstance(transfer, str) or transfer.casefold() not in ("direct", "coordinated", "coordinated_sequence"):
                errors.append(at + ".transferMode must be direct/coordinated/coordinated_sequence")
            mapped = set()
            for mapping, where in _rows(target, "mappings", at+".", errors):
                name = _text(mapping, "fieldName", where, errors, mapped)
                if name and name.casefold() not in fields:
                    errors.append(f"{where}.fieldName: unknown recipe field")
                _positive(mapping, ("dataLength",), where, errors)


def _write_span(address):
    """Match PidLoopConfig::writeTarget, using exact coordinates for unknown protocols."""
    device = address["deviceId"].strip().casefold()
    segment = address["segment"].strip().upper()
    coordinate = address["address"].strip().casefold()
    kind = address["type"].strip().upper()
    length = address.get("length", 1)
    bit = address.get("bitStart", -1)
    bit = bit if _integer(bit) else -1
    unit = 0
    if device in ("0", "local", "local hmi"):
        device = "0"
        if segment in ("LW_BIT", "RW_BIT"):
            pair = coordinate.split(".")
            if len(pair) == 2 and re.fullmatch(r"[0-9]{1,2}", pair[1]) and int(pair[1]) < 16:
                segment, coordinate, bit, length = segment[:2], pair[0], int(pair[1]), 1
        unit = {"LW": 16, "RW": 16, "LB": 1}.get(segment, 0)
    elif segment in ("0X", "1X", "3X", "4X"):
        unit = 16 if segment in ("3X", "4X") else 1
        stripped = coordinate.removeprefix(segment.casefold()).strip()
        if re.fullmatch(r"\+?[0-9]{1,19}", stripped):
            coordinate = stripped
    area = device, segment
    if not unit or not re.fullmatch(r"\+?[0-9]{1,19}", coordinate):
        return area, coordinate, None
    if kind in ("FLOAT", "REAL", "DOUBLE"):
        kind = "REAL64" if kind == "DOUBLE" else "REAL32"
    sizes = {"BOOL": 1, "INT8": 8, "UINT8": 8, "REAL32": 32, "REAL64": 64}
    for width in (16, 32, 64):
        for prefix in ("INT", "UINT", "BCD"):
            sizes[prefix+str(width)] = width
    units = (sizes.get(kind, 0) + unit - 1) // unit
    width = length if bit >= 0 else max(length, units) * unit
    start = int(coordinate) * unit + max(0, bit)
    return area, coordinate, (start, start+width) if start+width < 2**63 else None


def _pid_loops(manifest, errors):
    ids, names, outputs = set(), set(), {}
    for loop, path in _rows(manifest, "pidLoops", "", errors):
        _text(loop, "id", path, errors, ids)
        _text(loop, "name", path, errors, names)
        if not isinstance(loop.get("enabled", False), bool):
            errors.append(f"{path}.enabled: expected a boolean")
        for key, choices in (("algorithm", ("position", "incremental")), ("direction", ("direct", "reverse")),
                             ("startupMode", ("auto", "manual")), ("failurePolicy", ("hold", "manual", "safe"))):
            if loop.get(key) not in choices:
                errors.append(f"{path}.{key}: expected one of {', '.join(choices)}")
        for key, limit in (("cycleMs", 60000), ("pvTimeoutMs", 600000)):
            if not _integer(loop.get(key)) or not 100 <= loop[key] <= limit:
                errors.append(f"{path}.{key}: expected 100..{limit} ms")
        for key in ("kp", "ti", "td", "derivativeFilter", "deadband"):
            if type(loop.get(key)) not in (int, float) or not loop[key] >= 0:
                errors.append(f"{path}.{key}: expected a nonnegative number")
        for low, high in (("spMin", "spMax"), ("outMin", "outMax")):
            a, b = loop.get(low, 0), loop.get(high, 0)
            if type(a) not in (int, float) or type(b) not in (int, float) or not a < b:
                errors.append(f"{path}.{low} must be below {high}")
        addresses = {"pv": loop.get("pv"), "out": loop.get("out")}
        sp = loop.get("sp")
        if not isinstance(sp, dict) or sp.get("source") not in ("constant", "device"):
            errors.append(f"{path}.sp.source: expected constant or device")
        elif sp["source"] == "device":
            addresses["sp.address"] = sp.get("address")
        for key in ("mode", "manualOutput", "statusOutput"):
            option = loop.get(key)
            if isinstance(option, dict) and option.get("enabled") is True:
                addresses[key+".address"] = option.get("address")
        for key, address in addresses.items():
            at = path+"."+key
            if not isinstance(address, dict):
                errors.append(f"{at}: expected an address object")
                continue
            old_count = len(errors)
            for field in ("deviceId", "segment", "address", "type"):
                _text(address, field, at, errors)
            _positive(address, ("length",), at, errors)
            if len(errors) != old_count or loop.get("enabled") is not True or key not in ("out", "statusOutput.address"):
                continue
            area, coord, span = _write_span(address)
            previous = outputs.setdefault(area, [])
            for other, prior, origin in previous:
                if span and prior:
                    overlap = span[0] < prior[1] and prior[0] < span[1]
                else:
                    overlap = coord == other
                if overlap:
                    errors.append(f"{at}: PID write address conflict with {origin}")
                    break
            previous.append((coord, span, at))


def validate_parameters(manifest, devices, errors):
    _recipes(manifest, devices, errors)
    _pid_loops(manifest, errors)
