"""Plan point binding replacements in an in-memory native project snapshot."""
from collections import Counter, defaultdict
from pathlib import PurePosixPath
import re

from project_bindings import _offset, _read_device, page_reads
from project_references import (_action_fields, _disjoint_bits, _key, _layout, _objects,
                                _valid_bit_layout, configured_action_refs, point_access)
from project_trace import _writes_to_read_address


_IDS = ("pointId", "point_id", "variableId")
_ADDRESS_FIELDS = ("deviceId", "segment", "address")
_READ = frozenset(("read",))
_WRITE = frozenset(("write",))
_BOTH = _READ | _WRITE
_ACCESS = {"read": _READ, "write": _WRITE, "readWrite": _BOTH}
_READ_MODIFY_WRITE = frozenset(("toggleBit", "toggle", "toggle01", "toggle2", "cycleState", "stepAdd",
    "stepSub", "jogPlus", "jogMinus", "holdJogPlus", "holdJogMinus", "autoIncrease", "autoDecrease",
    "cycleZeroToMax", "cycleCustom", "periodicIncrease", "periodicDecrease", "stepWrapAdd", "stepWrapSub",
    "loopJogPlus", "loopJogMinus", "holdLoopJogPlus", "holdLoopJogMinus"))


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def _object(value):
    return value if isinstance(value, dict) else {}


def _rows(value):
    return enumerate(value) if isinstance(value, list) else ()


def _address(node):
    device, segment, address = (_text(node.get(key)).casefold() for key in _ADDRESS_FIELDS)
    if device == "0":
        offset = _offset(segment, address)
        if offset:
            address = offset[1]
        elif segment in ("lb", "lw_bit", "rw_bit") and re.fullmatch(r"[0-9]{1,20}(?:\.[0-9]{1,2})?", address):
            address = ".".join(str(int(part)) for part in address.split("."))
    return device, segment, address


def _checked_layout(node):
    if not isinstance(node.get("fields", {}), dict):
        return None
    try:
        layout = _layout(node)
    except ValueError:
        return None
    kind, length, _ = layout
    if not kind or not length.isascii() or not length.isdecimal() or not 1 <= int(length) <= 2147483647:
        return None
    return layout if _valid_bit_layout(node) else None


def _identity(node):
    return {_key(node.get(key)) for key in _IDS if _text(node.get(key))}


class _Points:
    def __init__(self, documents, devices_dir, mapping):
        from hmi import device_enable_state_error, effective_device_enabled

        self.by_id = defaultdict(list)
        self.by_address = defaultdict(list)
        self.address_choices = {}
        devices = Counter()
        for path, device in documents.items():
            if path.parent != devices_dir or path.suffix.lower() != ".json" or not isinstance(device, dict):
                continue
            owner = _text(device.get("deviceId"))
            devices[owner.casefold()] += 1
            for _, point in _rows(device.get("points")):
                if not isinstance(point, dict):
                    continue
                fields = _object(point.get("fields"))
                endpoint = dict(point, deviceId=owner, bitStart=fields.get("bit_start", point.get("bitStart", -1)))
                endpoint["_access"] = _ACCESS.get(point_access(point), frozenset())
                enabled = ((device.get("enabled") is not False) if owner == "0" else
                           effective_device_enabled(device) and not device_enable_state_error(device))
                endpoint["_enabled"] = enabled and point.get("enabled") is not False
                self.by_id[_text(point.get("pointId")).casefold()].append(endpoint)
                self.by_address[_address(endpoint)].append(endpoint)
        self.mapping = {}
        self.by_mapped_address = defaultdict(list)
        self.mapped_partial = set()
        self.mapped_devices = set()
        if not isinstance(mapping, dict) or not mapping:
            raise ValueError("invalid_point_mapping")
        for old, new in mapping.items():
            if not _text(old) or not _text(new) or _key(old) == _key(new) or _key(old) in self.mapping:
                raise ValueError("invalid_point_mapping")
            endpoints = []
            for ident in (old, new):
                matches = self.by_id.get(_key(ident), ())
                if len(matches) != 1 or matches[0].get("pointId") != ident:
                    raise ValueError("unresolved_mapping_point")
                endpoint = matches[0]
                base = _address(endpoint)
                if not all(base) or not _checked_layout(endpoint) or devices[base[0]] != 1:
                    raise ValueError("invalid_mapping_point")
                if not endpoint["_enabled"]:
                    raise ValueError("disabled_mapping_device")
                endpoints.append(endpoint)
            source, target = endpoints
            if _checked_layout(source) != _checked_layout(target):
                raise ValueError("incompatible_point_layout")
            if not source["_access"] or not source["_access"] <= target["_access"]:
                raise ValueError("incompatible_point_access")
            self.mapping[_key(old)] = source, target
            base = _address(source)
            self.by_mapped_address[base].append(source)
            self.mapped_devices.add(base[0])
            self.mapped_partial.update(base[:i]+("",)+base[i+1:] for i in range(3))

    def choices(self, base, layout):
        if layout is None:
            return self.by_address.get(base, ())
        key = base, layout
        if key not in self.address_choices:
            dtype, length, bit = layout
            node = dict(type=dtype, length=length, bitStart=bit)
            self.address_choices[key] = tuple(point for point in self.by_address.get(base, ())
                                              if not _disjoint_bits(node, point))
        return self.address_choices[key]

    def resolve(self, node, required):
        """Return a pair or a reason; unrelated selectors yield neither."""
        ids = _identity(node)
        id_hits = ids & self.mapping.keys()
        base = _address(node)
        address_hits = self.by_mapped_address.get(base, ())
        if not id_hits and not address_hits:
            return None, "incomplete_reference" if base in self.mapped_partial else None
        layout = _checked_layout(node)
        if address_hits and layout and not id_hits:
            address_hits = [p for p in address_hits if not _disjoint_bits(node, p)]
        if not id_hits and not address_hits:
            return None, None
        if _text(node.get("type")) and _text(node.get("dataType")) and _key(node["type"]) != _key(node["dataType"]):
            return None, "point_layout_mismatch"
        if len(ids) > 1 or any(key in node and node[key] not in (None, "") and not _text(node[key]) for key in _IDS):
            return None, "conflicting_point_ids"
        if ids and not id_hits:
            return None, "point_address_conflict"
        source, target = self.mapping[next(iter(id_hits))] if id_hits else (None, None)
        if source and any(value and value != expected for value, expected in zip(base, _address(source))):
            return None, "point_address_conflict"
        addressed = bool(base[1] or base[2] or any(key in node for key in ("segment", "address")))
        if addressed or not source:
            if not all(base) or not layout:
                return None, "incomplete_reference"
            choices = self.choices(base, layout)
            if len(choices) != 1:
                return None, "ambiguous_address" if choices else "point_layout_mismatch"
            if (source is not None and source is not choices[0]) or layout != _checked_layout(choices[0]):
                return None, "point_layout_mismatch"
            source = choices[0]
            pair = self.mapping.get(_key(source.get("pointId")))
            if pair is None:
                return None, None
            target = pair[1]
            if len(self.choices(_address(target), layout)) != 1:
                return None, "ambiguous_destination_address"
        elif any(key in node for key in ("dataType", "type", "length", "bitStart")):
            if "length" in node and _layout(node)[1] != _layout(source)[1]:
                return None, "point_layout_mismatch"
            if "bitStart" in node and _layout(node)[2] != _layout(source)[2]:
                return None, "point_layout_mismatch"
            if ("dataType" in node or "type" in node) and _layout(node)[0] != _layout(source)[0]:
                return None, "point_layout_mismatch"
        if not required <= source["_access"] or not required <= target["_access"]:
            return None, "point_access_mismatch"
        return (source, target), None


def _edit(path, old, new):
    return dict(op="replace", pathComponents=list(path), oldValue=old, newValue=new)


def _leaves(path, raw, target):
    result = []
    for field in _IDS + _ADDRESS_FIELDS:
        new = target.get("pointId" if field in _IDS else field)
        if _text(raw.get(field)) and raw[field] != new:
            result.append(_edit(path+(field,), raw[field], new))
    return result


def _at(document, loc):
    for component in loc:
        if isinstance(document, dict):
            document = document.get(component)
        elif isinstance(document, list) and isinstance(component, int) and component < len(document):
            document = document[component]
        else:
            return None
    return document


def _descriptor(target, source_kind):
    device, segment, address = _address(target)
    kind, length, bit = _layout(target)
    if source_kind == "variableId":
        return target["pointId"]
    if source_kind != "descriptor" and device == "0" and length == "1" and bit == "-1":
        if segment in ("lw", "rw") and kind == "uint16" and re.fullmatch(r"[0-9]{1,20}", address):
            return segment.upper()+address
        if segment == "lb" and kind == "bool" and re.fullmatch(r"[0-9]{1,10}", address):
            return segment.upper()+address
        if segment in ("lw_bit", "rw_bit") and kind == "bool" and re.fullmatch(r"[0-9]{1,10}\.(?:[0-9]|1[0-5])", address):
            return segment.upper()+address
    values = [target["deviceId"], target["segment"], address if device == "0" else target["address"],
              target.get("dataType") or target["type"], length]
    if bit != "-1":
        values.append(bit)
    return None if any("|" in value for value in values) else "EXTERNAL:"+"|".join(values)


def _manifest_direction(document, loc, raw):
    if len(loc) >= 4 and loc[:2] == ("events", "events") and isinstance(loc[2], int):
        event = _object(_at(document, loc[:3]))
        if loc[3:] == ("source",) and raw.get("sourceKind") in ("point", "directAddress"):
            return _READ
        if loc[3:] == ("trigger", "source") and _key(_object(event.get("trigger")).get("valueMode")) == "dynamic_address":
            return _READ
        if loc[3:] == ("notification",) and raw.get("enabled") is True:
            return _WRITE
    if len(loc) == 5 and loc[:2] == ("history", "groups") and loc[3] == "points":
        return _READ
    if len(loc) >= 3 and loc[0] == "pidLoops" and isinstance(loc[1], int):
        tail = loc[2:]
        if tail in (("pv",), ("out",)):
            return _READ if tail[0] == "pv" else _WRITE
        option = _object(_at(document, loc[:3]))
        if tail == ("sp", "address") and option.get("source") == "device":
            return _READ
        if tail in (("mode", "address"), ("manualOutput", "address"), ("statusOutput", "address")) and option.get("enabled") is True:
            return _WRITE if tail[0] == "statusOutput" else _READ
    return None


def _is_template(path, root):
    return path.parent == root / ".tn-ai" / "templates" and path.suffix.lower() == ".json"


def _action_direction(page, loc):
    if len(loc) < 7 or loc[0] != "widgets" or loc[2:4] != ("props", "interactions") or "parameters" not in loc:
        return None
    parameter_loc = loc.index("parameters")
    step = _object(_at(page, loc[:parameter_loc]))
    action_type = _text(step.get("actionType"))
    action_fields = _action_fields().get(action_type)
    if action_fields is None or parameter_loc+1 >= len(loc) or loc[parameter_loc+1] not in action_fields:
        return None
    if loc[parameter_loc+1] == "config" and (action_type == "system.action" or action_type.startswith("remote.")):
        return None  # Only the selected, typed inputs and outputs are eligible.
    parent = _object(_at(page, loc[:-1]))
    if loc[-1] == "deviceVariable":
        if parent.get("sourceType") == "deviceVariable":
            return _READ
        if parent.get("targetType") == "deviceVariable":
            return _WRITE
        if parent.get("type") == "deviceVariable" and loc[-2] == "target":
            return _WRITE
    if loc[parameter_loc+1:] == ("target",) and action_type == "variable.write":
        algorithm = _object(parent.get("write.algorithm"))
        return _BOTH if _text(algorithm.get("type")) in _READ_MODIFY_WRITE else _WRITE
    return None


def _under_override(page, loc, state):
    if len(loc) < 3 or loc[0] != "widgets" or not isinstance(loc[1], int):
        return False
    widget = _object(_at(page, loc[:2]))
    logical = ("page", "widgets", widget.get("widgetId"), *loc[2:])
    if len(logical) >= 6 and logical[4] in ("chartBindings", "gridBindings"):
        series = _object(_at(page, loc[:5]))
        logical = logical[:5]+(series.get("id"),)+logical[6:]
    return any(isinstance(row, list) and tuple(row) == logical[:len(row)] for _, row in _rows(state.get("overrides")))


def _other_page_selectors(loc, node):
    """Expose saved native selectors with special layouts for review only."""
    if len(loc) < 4 or loc[0] != "widgets" or loc[2] != "props":
        return
    if loc[3:] == ("security",) and node.get("enableByValue") is True:
        yield loc+("enableAddress",), dict(deviceId=node.get("enableDeviceId"), segment=node.get("enableSegment"),
            address=node.get("enableAddress"), type=node.get("enableType", "BOOL"),
            length=node.get("enableLength", 1), bitStart=node.get("enableBitStart", -1))
    if loc[3] == "events":
        if loc[-2:-1] == ("items",) and _key(node.get("vType")) == "dc":
            yield loc, dict(deviceId=node.get("value1"), segment=node.get("value2"),
                            address=node.get("value3"), type=node.get("value4"))
        if loc[-2:-1] == ("actions",) and node.get("type") in ("writeWord", "writeBit"):
            params = _object(node.get("params"))
            value = re.fullmatch(r"(LB|LW|RW)\s*([0-9]{1,20})", _text(params.get("address")), re.I)
            if value:
                yield loc+("params", "address"), dict(deviceId="0", segment=value[1], address=str(int(value[2])))
    if len(loc) == 5 and loc[3] == "animations" and loc[4] in ("translate", "rotate") and node.get("enabled") is True:
        params = _object(node.get("params"))
        binding = _object(node.get("binding"))
        layout = _checked_layout(binding)
        coordinate = _address(binding)[2]
        drive = params.get("driveMode")
        if layout and re.fullmatch(r"[0-9]{1,18}", coordinate) and _key(drive) == "continuous":
            if loc[4] == "translate" and params.get("animationCategory") in ("position", "cycle"):
                return
            kind, length, bit = layout
            words = 4 if "64" in kind else 2 if "32" in kind or "float" in kind else 1
            span = words * (int(length) if bit == "-1" else 1)
            channels = 1 if loc[4] == "rotate" or params.get("motionMode") == "pathProgress" else 2
            for channel in range(1, channels+1):
                yield loc+("binding", "address"), dict(binding, address=str(int(coordinate)+span*channel))


def _page(page, points, emit, review, template):
    covered = set()
    rows = page_reads(page)
    effective = {row["pathComponents"]: row for row in rows}
    by_cid = {_text(w.get("widgetId")): w for _, w in _rows(page.get("widgets")) if isinstance(w, dict)}

    def apply(loc, raw, direction, *, node=None, mirror=None, entry=None):
        covered.add(loc)
        if mirror is not None:
            covered.add(mirror[0])
        probe = raw if node is None else node
        pair, issue = points.resolve(dict(probe, **{key: raw[key] for key in _IDS if key in raw}), direction)
        if mirror and (not pair or issue):
            mirror_pair, mirror_issue = points.resolve(mirror[1], direction)
            if mirror_pair or mirror_issue:
                issue = issue or "binding_mirror_conflict"
        if not (issue or pair):
            return
        if template:
            if not _under_override(page, loc, template):
                review("template_binding", loc)
            return
        if issue:
            review(issue, loc)
            return
        source, target = pair
        if entry and "supersededBy" in entry and direction != _BOTH:
            return  # An independent presentation override owns this property.
        if raw.get("enabled") is False:
            review("disabled_binding", loc)
            return
        if mirror:
            alternate = mirror[1]
            expected = _address(source)
            if (any(value and value != other for value, other in zip(_address(alternate), expected))
                    or _identity(alternate)-{_key(source["pointId"])}
                    or any(key in alternate and not _text(alternate[key]) for key in _ADDRESS_FIELDS)):
                review("binding_mirror_conflict", loc)
                return
            mirror_layout = dict(probe, **{key: alternate[key] for key in ("type", "dataType", "length", "bitStart")
                                        if key in alternate})
            if _checked_layout(mirror_layout) != _checked_layout(source):
                review("binding_mirror_conflict", loc)
                return
            emit(pair, _leaves(mirror[0], alternate, target))
        emit(pair, _leaves(loc, raw, target))

    for loc, row in effective.items():
        if loc[0] == "bindings":
            raw = _object(_at(page, loc[:-1]))
            covered.add(loc[:-1])
            probe = row.get("node") or {}
            pair, issue = points.resolve(probe, _READ)
            extra = {key: raw[key] for key in _IDS[:2]+_ADDRESS_FIELDS if key in raw}
            if extra and any(points.resolve(extra, _READ)):
                review("unsupported_page_binding_metadata", loc)
                continue
            if not probe and row["sourceKind"] == "invalidDescriptor":
                parts = _text(raw.get("variableId"))[9:].split("|")
                if len(parts) >= 3 and points.by_mapped_address.get(_address(dict(zip(_ADDRESS_FIELDS, parts)))):
                    issue = "invalid_page_binding"
            if not pair and not issue:
                continue
            if template:
                review("template_binding", loc)
            elif issue:
                review(issue, loc)
            elif "supersededBy" not in row:
                widget = by_cid.get(row["controlId"])
                value = _descriptor(pair[1], row["sourceKind"])
                if not widget or not row["propertyName"] or value is None:
                    review("invalid_page_binding", loc)
                elif raw["variableId"] != value:
                    emit(pair, [_edit(loc, raw["variableId"], value)])
            continue
        raw = _object(_at(page, loc))
        parent_loc = loc[:-1]
        parent = _object(_at(page, parent_loc))
        config_loc = parent_loc+("dataBindingConfig", "source") if len(loc) == 4 else parent_loc+("source",)
        source = _at(page, config_loc)
        mirror = (config_loc, source) if isinstance(source, dict) else None
        write = _object(parent.get("writeDevice"))
        widget = _object(_at(page, loc[:2]))
        shared = len(loc) == 4 and write.get("enabled") is True and _writes_to_read_address(_key(widget.get("widgetType")), raw, write)
        if shared:
            covered.add(parent_loc+("writeDevice",))
        if row["node"] is None:
            covered.add(loc)
            if any(points.resolve(raw, _READ)):
                review("invalid_page_binding", loc)
        else:
            typed = _read_device(raw, source or {}) if isinstance(source, dict) else row["node"]
            if "dataType" in raw and "type" not in raw and not typed.get("type"):
                typed = dict(typed, type=raw["dataType"])
            apply(loc, raw, _BOTH if shared else _READ, node=typed, mirror=mirror, entry=row)

    configured = {}
    for loc, raw in _objects(page):
        # Only direct, enabled steps may contribute new automatic replacements.
        # The same field names can also occur in stored literals or inactive branches.
        if (len(loc) == 8 and loc[0] == "widgets" and loc[2:5] == ("props", "interactions", "events")
                and loc[6] == "steps" and isinstance(loc[5], int) and isinstance(loc[7], int)):
            interactions = _object(_at(page, loc[:4]))
            event = _object(_at(page, loc[:6]))
            if interactions.get("schemaVersion") in (2, "2") and all(
                    item.get("enabled", True) is True for item in (interactions, event, raw)):
                for record, key, tail, role, dormant in configured_action_refs(raw):
                    if not dormant and isinstance(record[key], dict):
                        configured[loc + tail] = _ACCESS[role]
        if loc in covered:
            continue
        for selector_loc, selector in _other_page_selectors(loc, raw):
            if any(points.resolve(selector, frozenset())) and not (template and _under_override(page, selector_loc, template)):
                review("unsupported_page_binding", selector_loc)
                break
        if len(loc) == 4 and loc[0] == "widgets" and loc[2:] in (
                ("props", "writeDevice"), ("props", "bitWriteDevice"), ("props", "multiBitWriteDevice")):
            parent = _object(_at(page, loc[:-1]))
            widget = _object(_at(page, loc[:2]))
            read = _object(parent.get("readDevice"))
            if loc[-1] == "writeDevice" and raw.get("enabled") is True and _writes_to_read_address(_key(widget.get("widgetType")), read, raw):
                read_loc = loc[:-1]+("readDevice",)
                if read_loc not in covered:
                    apply(read_loc, read, _BOTH)
                continue
            if raw.get("enabled") is True:
                apply(loc, raw, _WRITE)
                continue
        direction = configured.get(loc) or _action_direction(page, loc)
        if direction is not None:
            apply(loc, raw, direction)
        elif any(points.resolve(raw, frozenset())):
            if not (template and _under_override(page, loc, template)):
                review("unsupported_page_binding", loc)


def _recipe(document, points, emit, review):
    covered = set()
    for index, recipe in _rows(document.get("recipes")):
        recipe = _object(recipe)
        kinds = defaultdict(list)
        for _, parameter in _rows(recipe.get("parameters")):
            parameter = _object(parameter)
            kinds[_key(parameter.get("fieldName"))].append(parameter.get("dataType"))
        for j, target in _rows(recipe.get("plcTargets")):
            loc = ("recipes", index, "plcTargets", j)
            target = _object(target)
            device = _text(target.get("deviceId"))
            if _key(device) not in points.mapped_devices:
                continue
            covered.add(loc)
            individual = _key(target.get("addressMode")) == "individual"
            direct = _key(target.get("transferMode", "direct")) == "direct"
            if not individual or not direct:
                review("unsupported_recipe_target", loc)
            ref_edits, blocked = [], False
            for k, mapping in _rows(target.get("mappings")):
                child = loc+("mappings", k)
                covered.add(child)
                mapping = _object(mapping)
                choices = kinds.get(_key(mapping.get("fieldName")), ())
                device_ref = dict(mapping, deviceId=device, dataType=choices[0] if len(choices) == 1 else None,
                                  length=mapping.get("dataLength", 1))
                kind = _key(mapping.get("direction", "both"))
                directions = {"read": _READ, "write": _WRITE, "both": _BOTH}
                direction = directions.get(kind, frozenset())
                if target.get("verifyAfterWrite", True) and "write" in direction:
                    direction = _BOTH
                pair, issue = points.resolve(device_ref, direction)
                if not individual or not direct or not (pair or issue):
                    continue
                if issue or not direction or _key(pair[1].get("deviceId")) != _key(device):
                    review(issue or "unsupported_recipe_mapping", child)
                    blocked = True
                else:
                    ref_edits.append((pair, _leaves(child, mapping, pair[1])))
            if not blocked:
                for pair, changes in ref_edits:
                    emit(pair, changes)
    return covered


def _manifest(document, points, emit, review):
    covered = _recipe(document, points, emit, review)
    history = []
    for loc, raw in _objects(document):
        if loc in covered:
            continue
        required = _manifest_direction(document, loc, raw)
        pair, issue = points.resolve(raw, required or frozenset())
        if loc[:2] == ("history", "groups") and len(loc) == 5 and loc[3] == "points":
            history.append((loc, raw, pair, issue))
        elif issue or pair:
            if issue or required is None:
                review(issue or "unsupported_manifest_binding", loc)
            else:
                emit(pair, _leaves(loc, raw, pair[1]))
    def identity(node):
        return _key(node.get("deviceId")), _key(node.get("pointId"))

    proposed = Counter(identity(pair[1] if pair else raw) for _, raw, pair, _ in history)
    if any(pair and (proposed[identity(pair[1])] > 1 or
                     (_key(pair[1]["deviceId"]) != "0" and raw.get("enabled", True) is True and
                      _object(_at(document, loc[:3])).get("enabled", True) is True))
           for loc, raw, pair, _ in history):
        for loc, _, pair, issue in history:
            if pair or issue:
                review(issue or "invalid_history_destination", loc)
    else:
        for loc, raw, pair, issue in history:
            if issue:
                review(issue, loc)
            elif pair:
                emit(pair, _leaves(loc, raw, pair[1]))


def plan(documents, manifest_path, devices_dir, mapping, *, used=None):
    """Return (edits, reviews) without writing documents, definitions or Lua."""
    points = _Points(documents, devices_dir, mapping)
    root = manifest_path.parent
    manifest = documents[manifest_path]
    templates = {_key(state.get("pageId")): state for path, state in documents.items()
                 if _is_template(path, root) and isinstance(state, dict) and state.get("template")
                 and state.get("projectId") == manifest.get("projectId")}
    settings = _object(manifest.get("paths"))
    page_name = _text(settings.get("pages", "pages")).replace("\\", "/")
    page_directory = root.joinpath(*PurePosixPath(page_name).parts)
    edits, reviews, matched = {}, [], set()
    for path in sorted(documents):
        document = documents[path]
        if path.suffix.lower() == ".lua" or not isinstance(document, (dict, list)):
            continue
        relative = path.relative_to(root).as_posix()
        file_edits = []

        def review(code, loc):
            reviews.append(dict(code=code, path=relative, pathComponents=list(loc)))

        def emit(pair, operations):
            if operations:
                file_edits.extend(operations)
                matched.add(pair[0]["pointId"])

        if path == manifest_path:
            _manifest(document, points, emit, review)
        elif path.suffix.lower() == ".tui" and path.is_relative_to(page_directory):
            _page(document, points, emit, review, templates.get(_key(document.get("ui_code"))))
        else:
            is_device = path.parent == devices_dir and path.suffix.lower() == ".json"
            template = _is_template(path, root)
            if template:
                for section in ("sources", "points"):
                    for field, value in _object(document.get(section)).items():
                        if _text(value).casefold() in points.mapping:
                            review("template_binding", (section, field))
            code = ("device_association" if is_device else "template_binding" if template else
                    "simulation_binding" if path == root / "simulation.json" else "unsupported_file_binding")
            for loc, raw in _objects(document):
                if is_device:
                    if not loc or loc[0] in ("connection", "driverProperties"):
                        continue
                    if loc[0] == "points":
                        for field in ("min_var_id", "max_var_id", "track_rel_var_id", "total_var_id"):
                            if _text(raw.get(field)).casefold() in points.mapping:
                                review(code, loc+(field,))
                        if len(loc) <= 2:
                            continue  # The point's own identity is a definition.
                if any(points.resolve(raw, frozenset())):
                    review(code, loc)
        if file_edits:
            edits[path] = file_edits
    if used is not None:
        used.update(matched)
    return edits, reviews
