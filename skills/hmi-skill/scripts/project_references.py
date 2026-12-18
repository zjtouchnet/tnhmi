"""Read-only, project-local reference queries. No persistent index or live connection."""
from collections import defaultdict
from functools import lru_cache
import re


def _key(value):
    return str(value).strip().casefold() if value is not None else ""


# SourceDeviceStorage loads the native field first. A summarized accessMode
# may be stale after a device editor or an external tool changes a point.
POINT_ACCESS = {
    **dict.fromkeys(("0", "2", "3", "4", "read", "readonly", "virtual", "virtualpoint",
                     "listen", "passivelisten", "triggerread", "triggeredread"), "read"),
    **dict.fromkeys(("1", "5", "write", "writeonly", "triggerwrite", "triggeredwrite"), "write"),
    **dict.fromkeys(("6", "readwrite", "read/write"), "readWrite"),
}


def point_access(point):
    fields = point.get("fields", {})
    if not isinstance(fields, dict):
        return None
    mode = fields.get("read_write_type", point.get("accessMode"))
    return POINT_ACCESS.get("".join(_key(mode).split()))


def _address(device, node):
    return (_key(device), _key(node.get("segment")), _key(node.get("address")))


def _layout(node):
    from hmi import integral_numeric_value
    fields = node.get("fields") or {}
    start = integral_numeric_value(node.get("bitStart", fields.get("bit_start", -1)))
    size = integral_numeric_value(node.get("length", 1))
    return (_key(node.get("dataType") or node.get("type")), str(size), str(start))


def _valid_bit_layout(node):
    from hmi import RUNTIME_INTEGER_TYPE_BITS
    dtype, width, bit = _layout(node)
    if bit == "-1":
        return True
    bits = RUNTIME_INTEGER_TYPE_BITS.get(dtype.upper())
    return bool(bits and bit.isdecimal() and width.isdecimal() and 0 < int(width) <= bits - int(bit))


def _disjoint_bits(a, b):
    """Only discard proven non-overlapping bit ranges at the same base address."""
    if not _valid_bit_layout(a) or not _valid_bit_layout(b):
        return False
    try:
        _, width_a, bit_a = _layout(a)
        _, width_b, bit_b = _layout(b)
        start, size, other, count = map(int, (bit_a, width_a, bit_b, width_b))
    except (TypeError, ValueError):
        return False
    return (start >= 0 and other >= 0 and size > 0 and count > 0
            and (start + size <= other or other + count <= start))


def _objects(value, path=()):
    if isinstance(value, dict):
        yield path, value
        for name, child in value.items():
            yield from _objects(child, path + (name,))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _objects(child, path + (index,))


@lru_cache(maxsize=1)
def _action_fields():
    import hmi_tasks as io
    catalog = io.read_json(io.SKILL / "catalogs/config/interaction_actions_v2.json")
    return {action["id"]: {p["key"]: p["type"] for p in action.get("parameters", [])}
            for action in catalog["actions"]}


def configured_action_refs(step):
    """Selected runtime inputs/outputs only. Never scan literal data, SQL or headers for IDs."""
    params = step.get("parameters")
    if not isinstance(params, dict) or not isinstance(params.get("config"), dict):
        return
    config = params["config"]
    action = step.get("actionType")
    base = ("parameters", "config")

    def rows(key, node=config, path=base):
        items = node.get(key) if isinstance(node, dict) else None
        if isinstance(items, list):
            for i, row in enumerate(items):
                if isinstance(row, dict):
                    yield row, path + (key, i)

    def ref(node, key, at, role, review=False):
        if isinstance(node, dict) and key in node:
            item = node[key]
            address = key in ("deviceVariable", "address", "targetAddress", "output_address")
            valid = isinstance(item, dict) if address else isinstance(item, str) and item.strip()
            if valid:
                yield node, key, at + (key,), role, review

    def source(value, at):
        if not isinstance(value, dict):
            return
        if value.get("sourceType") == "deviceVariable":
            yield from ref(value, "deviceVariable", at, "read")
        elif value.get("sourceType") == "controlProperty":
            yield from ref(value.get("controlProperty"), "controlId", at + ("controlProperty",), "read")

    if action == "remote.http.call":
        for row, at in rows("parameters"):
            yield from source(row.get("source"), at + ("source",))
        targets = {"controlProperty": "targetControlId", "deviceVariable": "targetAddress",
                   "chart": "targetChartId", "grid": "targetGridId"}
        for row, at in rows("resultMappings"):
            key = targets.get(str(row.get("targetType")))
            if key:
                yield from ref(row, key, at, "write")
    elif action in ("remote.database.query", "remote.database.visual_query",
                    "remote.database.update", "remote.database.delete"):
        # Visual queries also execute the saved, compiled SQL bindings.
        for row, at in rows("parameters"):
            if row.get("source") == "address":
                yield from ref(row, "address", at, "read")
            elif row.get("source") == "control":
                yield from ref(row, "controlId", at, "read")
        if action in ("remote.database.query", "remote.database.visual_query"):
            yield from ref(config, "gridTarget", base, "write", config.get("fillGrid") is not True)
            for row, at in rows("outputs"):
                target = row.get("targetType", "control")
                if target in ("address", "control"):
                    yield from ref(row, "targetAddress" if target == "address" else "targetControlId",
                                   at, "write", config.get("writeTargets") is not True)
    elif action in ("remote.database.visual_update", "remote.database.visual_insert", "remote.database.visual_delete"):
        if action != "remote.database.visual_delete":
            for row, at in rows("assignments"):
                yield from source(row.get("valueSource"), at + ("valueSource",))
                output = row.get("output")
                if isinstance(output, dict) and output.get("targetType") == "controlProperty":
                    yield from ref(output.get("controlProperty"), "controlId", at + ("output", "controlProperty"), "write")
        if action != "remote.database.visual_insert":
            for row, at in rows("children", config.get("conditions"), base + ("conditions",)):
                yield from source(row.get("valueSource"), at + ("valueSource",))
    elif action == "system.action":
        command = config.get("actionId")
        bindings = {"action.audio.set_volume": "volume", "action.audio.set_mute": "muted",
                    "action.display.set_brightness": "brightness", "action.time.set_local": "date_time",
                    "action.alarm.export": "destination_path", "action.session.login_silent": "userName"}
        targets = {"action.print.cancel": "printJobId", "action.alarm.acknowledge": "alarmId",
                   "action.alarm.acknowledge_group": "alarmGroupId"}
        if not isinstance(command, str):
            return
        for field, keys in (("arguments", bindings), ("target", targets)):
            group = config.get(field)
            if command in keys and isinstance(group, dict):
                key = keys[command]
                yield from source(group.get(key), base + (field, key))
        args = config.get("arguments")
        if isinstance(args, dict) and command in ("action.picture.select", "action.file.select", "action.directory.select"):
            at = base + ("arguments",)
            if command == "action.picture.select":
                key = "currentPicture" if "currentPicture" in args else "current_picture"
                yield from source(args.get(key), at + (key,))
            yield from ref(args, "output_address", at, "write", args.get("output_to_address") is not True)
            yield from ref(args, "output_control", at, "write", args.get("output_to_control", True) is not True)


def action_controls(step):
    """Only typed current-page targets. A navigation target can be a page with the same ID."""
    params = step.get("parameters")
    if not isinstance(params,dict) or not isinstance(step.get("actionType"),str):
        return
    for key,kind in _action_fields().get(step["actionType"],{}).items():
        if kind == "controlTarget" and key in params:
            yield params,key,("parameters",key)
        if kind == "controlUpdates" and isinstance(params.get(key),list):
            for i,row in enumerate(params[key]):
                if isinstance(row,dict) and "target" in row:
                    yield row,"target",("parameters",key,i,"target")


def copy_action_controls(step):
    yield from action_controls(step)
    for row, key, tail, role, _ in configured_action_refs(step):
        # widget_round already handles typed input controls and targetControlId.
        # A second remap could clobber an ID that is also a source of this copy.
        if key == "targetControlId" or (key == "controlId" and role == "read" and tail[-2] == "controlProperty"):
            continue
        if isinstance(row[key], str):
            yield row, key, tail


def widget_events(page, widget_id=None):
    for widget in page.get("widgets",[]):
        if not isinstance(widget,dict) or (widget_id is not None and widget.get("widgetId") != widget_id):
            continue
        props = widget.get("props")
        interactions = props.get("interactions") if isinstance(props,dict) else None
        if isinstance(interactions,dict) and isinstance(interactions.get("events"),list):
            for event in interactions["events"]:
                if isinstance(event,dict) and isinstance(event.get("id"),str) and event["id"]:
                    yield event["id"]


def event_invocations(page):
    for loc,node in _objects(page):
        if node.get("actionType") == "event.invoke" and isinstance(node.get("parameters"),dict):
            event = node["parameters"].get("eventId")
            if isinstance(event,str) and event:
                yield loc+("parameters","eventId"),event


# Skip comments and string bodies. Only classify whole literal arguments.
_ESCAPE = r"\x5c"
# CRuntimePageHost::registerConventionalLuaEventCallbacks. Registration alone
# does not prove that a particular control dispatches the event.
CALLBACK_EVENTS = {"onClick":"click", "onDoubleClick":"doubleClick", "onPress":"press",
                   "onRelease":"release", "onFocusIn":"focusIn", "onFocusOut":"focusOut",
                   "onValueChange":"valueChanged", "onSelChange":"selectionChanged",
                   "onGridRowSelChange":"rowSelectionChanged", "onGridCellValueChange":"cellChanged",
                   "onRightMenuClick":"rightClick"}
WIDGET_CALLBACKS = tuple(CALLBACK_EVENTS)
REGISTRATIONS = {"set"+prefix[2:]+"Event":event for prefix,event in CALLBACK_EVENTS.items()}
WIDGET_METHODS = ("set", "get", "show", "hide", "focus", "setProp", "getProp", "setJsonValue", "setClickEventMany",
                  "setHelpValue", "setEnabled", "setVisible", "getListView", "setWnd", *REGISTRATIONS)
_TOKEN = re.compile(
    r"--\[(=*)\[.*?\]\1\]|--[^\n]*|\[(=*)\[.*?\]\2\]|"
    rf'''"(?:{_ESCAPE}.|[^"{_ESCAPE}])*"|'(?:{_ESCAPE}.|[^'{_ESCAPE}])*'|[A-Za-z_]\w*|\d+|\S''', re.S)


def widget_targets(method, first):
    if method=="setClickEventMany":
        return {target.strip() for target in first.split(",") if target.strip()}
    return {first}


def lua_tokens(script):
    tokens = []
    line = 1
    previous = 0
    for match in _TOKEN.finditer(script):
        line += script.count("\n", previous, match.start())
        previous = match.start()
        if not match[0].startswith("--"):
            tokens.append((match[0], line))
    return tokens


def _literal(token, names):
    if not isinstance(token,str):
        return None
    if token.isdecimal():
        return token
    if token.startswith(("'", '"')) and "\\" not in token:
        return token[1:-1]
    return names.get(token)


def _table_literals(words, edges, tables):
    """Only collect named target fields. Ignore values, scripts and credentials."""
    fields = {}
    for a,b in zip(edges,edges[1:]):
        if b==a+1:
            continue
        if words[a+1].isidentifier() and words[a+2]=="=":
            key,start = words[a+1],a+3
        elif words[a+1]=="[" and words[a+3:a+5]==["]","="]:
            key,start = _literal(words[a+2],{}),a+5
        else:
            return {}
        if key is None or key in fields:
            return {}
        if key not in ("target","deviceId","segment","address","type","length","bitStart"):
            continue
        if start+1==b:
            fields[key] = words[start]
        elif start in tables and tables[start][0]==b-1 and key=="target":
            fields[key] = tables[start][1]
        else:
            fields[key] = ""
    return fields


def _lua_arguments(words):
    """Capture whole arguments and action targets without evaluating expressions."""
    brackets = []
    args, tables = {}, {}
    for i, word in enumerate(words):
        if word in ("(", "{", "["):
            brackets.append((i, []))
        elif brackets and (word=="," or (word==";" and words[brackets[-1][0]]=="{")):
            brackets[-1][1].append(i)
        elif word in (")", "}", "]"):
            if not brackets:
                return None
            index, separators = brackets.pop()
            if words[index] != {")":"(", "}":"{", "]":"["}[word]:
                return None
            edges = [index, *separators, i]
            if word=="}":
                tables[index] = (i,_table_literals(words,edges,tables))
            args[index] = [words[a+1] if b==a+2 else "" for a,b in zip(edges,edges[1:])] if i>index+1 else []
            if (index>0 and words[index-1]=="executeAction" and len(edges)==3
                    and edges[1]+1 in tables and tables[edges[1]+1][0]==i-1):
                args[index][1] = tables[edges[1]+1][1]
    return None if brackets else args


def _action_target(raw, names):
    table = raw[1] if len(raw)==2 and isinstance(raw[1],dict) else {}
    target = table.get("target")
    if isinstance(target,dict):
        return {key:_literal(token,names) for key,token in target.items()}
    return _literal(target,names)


_POINT_METHODS = {"read", "write", "readByID", "writeByID"}


def _point_calls(tokens):
    """Mirror native Lua point lookup. Never run scripts or resolve computed keys."""
    words = [word for word, _ in tokens]
    if "ui" not in words:
        return
    args = _lua_arguments(words) or {}
    stack, ends = [], {}
    for i, word in enumerate(words):
        if word == "[":
            stack.append(i)
        elif word == "]" and stack:
            ends[stack.pop()] = i
    receivers, aliases = {"ui"}, defaultdict(set)
    for i, (word, line) in enumerate(tokens):
        if word not in receivers and word not in aliases:
            continue
        if i and words[i-1] in (".", ":") and not (i >= 2 and words[i-2:i] == [".", "."]):
            continue
        methods = set(aliases.get(word, ()))
        pos = i + 1
        if word in receivers and pos < len(words) and words[pos] in (".", ":"):
            if pos+1 >= len(words) or words[pos+1] not in _POINT_METHODS:
                continue
            methods = {words[pos+1]}
            pos += 2
        elif word in receivers and pos in ends:
            end = ends[pos]
            key = _literal(words[pos+1], {}) if end == pos+2 else None
            if key is not None and key not in _POINT_METHODS:
                continue
            methods = {key or "indexed"}
            pos = end + 1
        if pos >= len(words) or words[pos] != "(":
            if i >= 2 and words[i-1] == "=" and words[i-2].isidentifier():
                name = words[i-2]
                if methods:
                    aliases[name].update(methods)
                else:
                    receivers.add(name)
                if i >= 3 and words[i-3] == "local":
                    continue
            for method in sorted(methods):
                yield line, method, []
            continue
        raw = args.get(pos, [])
        if raw and isinstance(raw[0], str) and raw[0] in receivers:
            raw = raw[1:]
        for method in sorted(methods):
            values = []
            for index, token in enumerate(raw[:6]):
                # The write payload is not part of its address.
                if method == "write" and index == 3:
                    values.append(None)
                    continue
                value = _literal(token, {})
                if value is None:
                    break
                values.append(value)
            yield line, method, values


def _register_overlap(address, point, values, index, modbus):
    """Compare numeric ranges only in known word areas. Never propose a rewrite."""
    _, segment, base = address
    if len(values) < 3 or _key(values[1]) != segment:
        return False
    if not ((modbus and segment in ("3x", "4x")) or (address[0] == "0" and segment in ("lw", "rw"))):
        return False
    if not all(re.fullmatch(r"[0-9]{1,9}", value) for value in (base, values[2])):
        return False

    def width(dtype, length):
        if dtype in ("raw", "bytes", "string"):
            return (int(length)+1)//2 if re.fullmatch(r"[0-9]{1,9}", length) else None
        if not dtype:
            return None
        words = 4 if dtype.endswith("64") or dtype == "double" else (
            2 if dtype.endswith("32") or dtype in ("float", "real") else 1)
        if address[0] == "0":
            return words * int(length) if re.fullmatch(r"[0-9]{1,9}", length) else None
        return words

    dtype, length, _ = _layout(point)
    source = width(_key(values[index]), values[index+1] if len(values)>index+1 else "") if len(values)>index else None
    target = width(dtype, length)
    start, other = int(base), int(values[2])
    return (source is None or start < other + source) and (target is None or other < start + target)


def _calls(script):
    tokens = lua_tokens(script)
    action_args = None
    lists = set()
    for i, (token, line) in enumerate(tokens):
        # List wrappers take the current page and then a local CID. Avoid
        # treating another object's setWnd or another page as a local link.
        if i+2<len(tokens) and tokens[i+1][0]=="=" and token.isidentifier():
            if tokens[i+2][0] in ("CLuaUIListUtil","CLuaListViewUtil"):
                lists.add(token)
            else:
                lists.discard(token)
        if token in lists and [v for v,_ in tokens[i+1:i+10]] == [
                ":", "setWnd", "(", "ui", ":", "getDialogCode", "(", ")", ","]:
            cid = _literal(tokens[i+10][0],{}) if i+11<len(tokens) and tokens[i+11][0]==")" else None
            yield line, "setWnd", [cid] if cid else []
        if token == "function" and i + 2 < len(tokens) and tokens[i+2][0] == "(":
            yield line, "function", [tokens[i+1][0]]
        if token == "function" and i >= 2 and tokens[i-1][0] == "=" and tokens[i-2][0].isidentifier():
            yield line, "function", [tokens[i-2][0]]
        if token != "ui" or i + 3 >= len(tokens) or tokens[i+1][0] != ":" or tokens[i+3][0] != "(":
            continue
        if tokens[i+2][0] in _POINT_METHODS:
            continue
        if tokens[i+2][0]=="executeAction":
            if action_args is None:
                action_args = _lua_arguments([item[0] for item in tokens]) or {}
            raw = action_args.get(i+3,[])
            action = _literal(raw[0],{}) if raw else None
            yield line, "executeAction", [action,_action_target(raw,{})] if action else []
            continue
        args = []
        for j in range(i + 4, min(i + 16, len(tokens) - 1), 2):
            literal = tokens[j][0]
            if tokens[j+1][0] not in (",", ")"):
                break
            if literal.isdecimal():
                args.append(literal)
            elif literal.startswith(("'", '"')) and "\\" not in literal:
                args.append(literal[1:-1])
            else:
                break
            if tokens[j+1][0] == ")":
                break
        yield line, tokens[i+2][0], args
    yield from _point_calls(tokens)


def action_write_targets(script):
    """Yield only literal address fields, never executable code or values to write."""
    if "executeAction" not in script:
        return
    for line, method, values in _calls(script):
        if method != "executeAction" or (values and values[0] != "variable.write"):
            continue
        target = values[1] if values and isinstance(values[1], dict) else {}
        yield line, {key: value.strip() for key, value in target.items()
                     if key in ("deviceId", "segment", "address", "type", "length", "bitStart")
                     and isinstance(value, str) and value.strip()}


def _scripts(page, file, lua, source):
    """Include saved lifecycle scripts, even if the paired Lua file is absent."""
    import base64
    lifecycle = page.get("lifecycle")
    if isinstance(lifecycle, dict):
        for key, flag in (("initScriptBase64", "enable_init_script"),
                          ("closeScriptBase64", "enable_end_script"),
                          ("userTimerScriptBase64", "enable_user_timer")):
            value = lifecycle.get(key)
            if not value:
                continue
            meta = dict(pathComponents=("lifecycle", key), enabled=lifecycle.get(flag) is True)
            try:
                raw = base64.b64decode(value.strip(), validate=True)
                script = raw.decode("utf-8-sig")
            except (ValueError, AttributeError, TypeError):
                script = None
            yield file, script, meta
    if lua.exists():
        script_file, raw = source(lua)
        try:
            script = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            script = None
        yield script_file, script, {}


def references(sources, args, *, observe=None):
    root, entry, manifest, pages, devices, source = sources
    if args.offset < 0 or not 1 <= args.limit <= 100:
        raise ValueError("Require offset >= 0 and limit between 1 and 100")
    if args.widget is not None and not args.page:
        raise ValueError("A widget ID requires --page")
    query = _key(args.point or args.device or args.page)
    if not query or (args.widget is not None and not args.widget):
        raise ValueError("Specify a nonempty target")
    qualifier = _key(getattr(args, "point_device", None))
    rows, hashes = [], {}
    total = review = 0

    def add(file, kind, *, needsReview=False, **details):
        nonlocal total, review
        if details.get("enabled") is False or details.get("inactiveSceneSource"):
            needsReview = True
        if observe:
            observe(file["path"], kind, needsReview, details)
        if args.offset <= total < args.offset + args.limit:
            hashes[file["path"]] = file["sha256"]
            rows.append(dict(path=file["path"], kind=kind, needsReview=needsReview, **details))
        total += 1
        review += int(needsReview)

    point, point_id, address = None, None, None
    modbus_devices, point_scripts = set(), []
    if args.page:
        target = dict(pageId=args.page)
        if args.widget:
            target["widgetId"] = args.widget
    else:
        candidates, by_name, by_address, device_ids = [], [], defaultdict(list), set()
        for path in sorted(devices.glob("*.json")):
            file, data = source(path)
            device = data["deviceId"]
            driver = data.get("driver")
            if isinstance(driver,dict) and re.fullmatch(r"(?:lib)?modbus_(?:tcp|rtu)\.(?:dll|so)", _key(driver.get("file"))):
                modbus_devices.add(_key(device))
            if args.device and query == _key(device):
                candidates.append((file, device, None, []))
            for i, item in enumerate(data.get("points", [])):
                fields = item.get("fields")
                script = fields.get("lua_str") if isinstance(fields,dict) else None
                if isinstance(script,str) and script:
                    point_scripts.append((file,script,("points",i,"fields","lua_str")))
                if args.point:
                    by_address[_address(device, item)].append(item)
                if args.device and query == _key(device):
                    device_ids.add(_key(item.get("pointId")))
                if args.point:
                    if qualifier and qualifier != _key(device):
                        continue
                    match = (file, device, item, ["points", i])
                    if query == _key(item.get("pointId")):
                        candidates.append(match)
                    elif query in (_key(item.get("name")), _key(item.get("displayName"))):
                        by_name.append(match)
        candidates = candidates or by_name
        if len(candidates) != 1:
            raise ValueError("Expected one device or point, found %d. Check IDs and duplicate names." % len(candidates))
        file, device, point, location = candidates[0]
        target = dict(deviceId=device)
        if point is not None:
            point_id, address = _key(point["pointId"]), _address(device, point)
            if not point_id or not all(address):
                raise ValueError("Incomplete point identity or address")
            nearby = by_address[address]
            invalid_layout = not _valid_bit_layout(point)
            overlaps = sum(not _disjoint_bits(item, point) for item in nearby)
            target.update(pointId=point["pointId"], sameAddressPoints=len(nearby), overlappingPoints=overlaps)
        add(file, "definition", pathComponents=location)

    def usage(file, node, path, context):
        owner = node.get("deviceId")
        if args.page:
            if args.widget:
                if _key(context.get("pageId")) == query:
                    for row,key,tail in action_controls(node):
                        if _key(row[key]) == _key(args.widget):
                            add(file, "widgetRef", pathComponents=path+tail, **context)
                    for row, key, tail, _, _ in configured_action_refs(node):
                        if key not in ("controlId", "targetControlId") and isinstance(row[key], str) and _key(row[key]) == _key(args.widget):
                            add(file, "widgetRef", pathComponents=path+tail, **context)
                    for key in ("controlId", "targetWidgetId", "targetControlId", "targetCid", "peer_id",
                                "pipe.connection_peer_id", "widgetID"):
                        if _key(node.get(key)) == _key(args.widget):
                            add(file, "widgetRef", pathComponents=path+(key,), **context)
                return
            fields = ["homePageId", "templateUiCode", "titleTemplateUiCode", "targetPageId", "uiCode"]
            if (node.get("actionType") == "page.navigate" and isinstance(node.get("parameters"), dict)
                    and _key(node["parameters"].get("target")) == query):
                add(file, "pageRef", pathComponents=path+("parameters", "target"), **context)
            if node.get("target.type") == "page":
                fields.append("target.ref")
            if node.get("type") == "page":
                fields.append("ref")
            if len(path) >= 2 and path[-2] == "value" and context.get("widgetType") == "tab":
                fields.append("id")
            for key in fields:
                if _key(node.get(key)) == query:
                    add(file, "pageRef", pathComponents=path+(key,), **context)
            return
        if args.device:
            if _key(owner) == query:
                add(file, "deviceRef", pathComponents=path+("deviceId",),
                    needsReview="supersededBy" in context, **context)
            elif not _key(owner):
                for field in ("pointId", "point_id", "variableId"):
                    if _key(node.get(field)) and _key(node[field]) in device_ids:
                        add(file, "pointId", pathComponents=path+(field,),
                            needsReview="supersededBy" in context, **context)
            return
        ids = {_key(node.get(k)) for k in ("pointId", "point_id", "variableId")} - {""}
        conflict = bool(ids - {point_id}) or invalid_layout
        for key in ("pointId", "point_id", "variableId"):
            if _key(node.get(key)) == point_id:
                mismatch = (conflict or bool(_key(owner) and _key(owner) != _key(device))
                            or any(k in node and _key(node[k]) != _key(point.get(k)) for k in ("segment", "address"))
                            or ("address" in node and _layout(node) != _layout(point)))
                add(file, "pointId", pathComponents=path+(key,),
                    needsReview="supersededBy" in context or mismatch, **context)
        if _address(owner, node) == address and not _disjoint_bits(node, point):
            add(file, "address", pathComponents=path, enabled=node.get("enabled") is not False,
                needsReview=conflict or "supersededBy" in context or overlaps != 1 or _layout(node) != _layout(point), **context)

    if not args.page:
        for path in sorted(devices.glob("*.json")):
            file, data = source(path)
            for loc, node in _objects(data):
                if not loc or (len(loc) == 2 and loc[0] == "points"):
                    continue
                usage(file, node, loc, {})
    for loc, node in _objects(manifest):
        usage(entry, node, loc, {})

    simulation = root / "simulation.json"
    if not args.page and simulation.exists():
        file, data = source(simulation)
        for index, record in enumerate(data.get("simulations", [])):
            usage(file, record, ("simulations", index), {})

    for path in sorted((root / ".tn-ai" / "templates").glob("*.json")):
        # template_sync keys each instance by its page ID. Only that instance
        # can override the widget, but other pages can still invoke its events.
        if args.widget and _key(path.stem) != query:
            continue
        file, state = source(path)
        if state.get("projectId") != manifest["projectId"] or not state.get("template"):
            continue
        info = dict(template=state["template"], pageId=state["pageId"])
        if args.page:
            if not args.widget and query in (_key(state["template"]), _key(state["pageId"])):
                add(file, "templateInstance", overrides=len(state["overrides"]), **info)
            if query == _key(state["pageId"]):
                for override in state["overrides"]:
                    if not args.widget or override[:3] == ["page","widgets",args.widget]:
                        add(file, "override", overridePath=override, **info)
        else:
            for field in ("sources", "points"):
                for role, ref in state.get(field, {}).items():
                    if (args.device and _key(ref) in device_ids) or (args.point and _key(ref) == point_id):
                        add(file, "templateRole", role=role, pathComponents=[field,role], **info)

    def script_usages(script_file, script, page_id, meta):
        for line, method, values in _calls(script):
            info = dict(line=line, method=method, pageId=page_id, **meta)
            if args.widget:
                if method == "function" and any(values[0] == prefix+args.widget for prefix in WIDGET_CALLBACKS):
                    add(script_file, "callback", **info)
                elif method in WIDGET_METHODS:
                    if not values or args.widget in widget_targets(method,values[0]):
                        add(script_file, "luaWidget", needsReview=not values, **info)
            elif args.page:
                if method == "openDialog" and (not values or _key(values[0]) == query):
                    add(script_file, "luaPage", needsReview=not values, **info)
                elif method=="executeAction" and (not values or values[0]=="page.navigate"):
                    page_target = values[1] if values and isinstance(values[1],str) else None
                    if not page_target or _key(page_target)==query:
                        add(script_file,"luaNavigation",needsReview=not page_target,**info)
            elif method=="executeAction" and (not values or values[0]=="variable.write"):
                target_node = values[1] if values and isinstance(values[1],dict) else {}
                base = _address(target_node.get("deviceId"),target_node)
                if (base[0] and base[0]!=_key(device)
                        or args.point and any(known and known != expected for known, expected in zip(base, address))):
                    continue
                if args.device or not all(base) or (base==address and not _disjoint_bits(target_node,point)):
                    uncertain = not all(base) or bool(args.point and (
                        invalid_layout or overlaps!=1 or _layout(target_node)!=_layout(point)))
                    add(script_file,"luaAddress",needsReview=uncertain,**info)
            elif not args.page and method == "indexed":
                if not values or (_key(values[0]) == _key(device) and
                                  (args.device or len(values)<2 or _key(values[1]) == address[1])):
                    add(script_file, "luaAddress", needsReview=True, **info)
            elif not args.page and method in _POINT_METHODS:
                if method.endswith("ByID"):
                    if not values or (args.device and _key(values[0]) in device_ids):
                        add(script_file, "luaPoint", needsReview=not values, **info)
                    elif args.point and _key(values[0]) == point_id:
                        add(script_file, "luaPoint", **info)
                elif not values or _key(values[0]) == _key(device):
                    if args.point and len(values) >= 2 and _key(values[1]) != address[1]:
                        continue
                    if args.device or len(values) < 3:
                        add(script_file, "luaAddress", needsReview=len(values) < 3, **info)
                    elif tuple(map(_key, values[:3])) == address:
                        # ui:write has a value argument between address and type.
                        index = 4 if method == "write" else 3
                        add(script_file, "luaAddress", needsReview=overlaps != 1 or len(values) < index+2
                            or (_key(values[index]), values[index+1], "-1") != _layout(point), **info)
                    elif _register_overlap(address, point, values, 4 if method == "write" else 3,
                                           _key(device) in modbus_devices):
                        add(script_file, "luaAddress", needsReview=True, **info)

    if not args.page:
        for file, script, loc in point_scripts:
            script_usages(file, script, None, dict(pathComponents=loc))
        for i, module in enumerate(manifest.get("commonFunctions", [])):
            script = module.get("luaSource") if isinstance(module,dict) else None
            if isinstance(script,str) and script:
                script_usages(entry, script, None, dict(pathComponents=("commonFunctions",i,"luaSource"),
                                                        moduleCode=module.get("moduleCode")))

    seen_pages = seen_widgets = 0
    event_ids,invocations = set(),[]
    for path in sorted(pages.rglob("*.tui")):
        file, data = source(path)
        page_id = data["ui_code"]
        selected = _key(page_id) == query
        if args.widget:
            if selected:
                event_ids.update(widget_events(data,args.widget))
            invocations.extend((file,page_id,loc,event) for loc,event in event_invocations(data))
        if args.page and selected:
            seen_pages += 1
            if not args.widget:
                add(file, "definition", pathComponents=["ui_code"], pageId=page_id)
        elif args.widget:
            continue
        read_paths = {}
        if not args.page and (data.get("bindings") or any(
                str(w.get("widgetType", "")).casefold() == "scene3d" for w in data["widgets"])):
            from project_bindings import page_reads
            for read in page_reads(data, include_scene=True):
                loc = read["pathComponents"]
                details = {k:v for k,v in read.items() if k in ("propertyName","sourceKind","supersededBy","sceneTarget")}
                if loc[0]=="bindings":
                    read_paths[loc[:-1]] = details
                    # Bare point IDs are already found by usage(). A descriptor
                    # in a variableId string has no child device/address fields.
                    binding = read["node"]
                    if binding and "pointId" not in binding:
                        if (args.point and _address(binding.get("deviceId"),binding)==address
                                and not _disjoint_bits(binding, point)
                                or args.device and _key(binding.get("deviceId"))==query):
                            review_binding = "supersededBy" in read or bool(args.point and (
                                invalid_layout or overlaps!=1 or _layout(binding)!=_layout(point)))
                            add(file,"pageBinding",pathComponents=loc,pageId=page_id,widgetId=read["controlId"],
                                needsReview=review_binding,**details)
                else:
                    read_paths[loc] = details
        for loc, node in _objects(data):
            context = dict(pageId=page_id,**read_paths.get(loc,{}))
            if len(loc) >= 2 and loc[0] == "widgets":
                widget = data["widgets"][loc[1]]
                context.update(widgetId=widget["widgetId"], widgetType=widget["widgetType"])
                if widget["widgetType"] == "scene3d" and not args.page:
                    # The instance's external equipment number is independent of acquisition IDs.
                    if ((loc[2:4] == ("props", "scene3d.instances") and len(loc) == 5)
                            or (loc[2:5] == ("props", "scene3d", "instances") and len(loc) == 6)):
                        continue
                    if loc[-1:] == ("deviceVariable",) and loc not in read_paths and "interactions" not in loc:
                        context["inactiveSceneSource"] = True
                if len(loc) >= 5 and loc[2] == "props" and loc[3] in ("chartBindings","gridBindings") and isinstance(loc[4], int):
                    series = widget["props"][loc[3]][loc[4]]
                    context.update(bindingCollection=loc[3], bindingId=series.get("id"))
                if args.page and selected and len(loc) == 2:
                    if not args.widget or widget["widgetId"] == args.widget:
                        seen_widgets += 1
                        add(file, "control", pathComponents=loc, **context)
            elif len(loc) >= 2 and loc[0] == "bindings" and "controlId" in node:
                context["widgetId"] = node["controlId"]
            if not args.page and "interactions" in loc and node.get("actionType") == "script.execute":
                params = node.get("parameters")
                if isinstance(params,dict):
                    key = "code" if "code" in params else "script"
                    if isinstance(params.get(key),str):
                        script_usages(file, params[key], page_id, dict(widgetId=context.get("widgetId"),
                            pathComponents=loc+("parameters",key)))
            usage(file, node, loc, context)
        lua = path.with_suffix(".lua")
        for script_file, script, meta in _scripts(data, file, lua, source):
            if script is None:
                add(script_file, "luaEncoding", needsReview=True, pageId=page_id, **meta)
                continue
            script_usages(script_file, script, page_id, meta)

    for file,page_id,loc,event in invocations:
        if event in event_ids:
            add(file,"eventInvocation",pageId=page_id,pathComponents=loc,eventId=event)
    if args.page and (seen_pages != 1 or (args.widget and seen_widgets != 1)):
        raise ValueError("Page or page-scoped widget is missing or ambiguous")
    return dict(success=True, target=target, manifest=entry, sources=hashes, matches=rows,
                total=total, needsReview=review, nextOffset=args.offset+len(rows) if args.offset+len(rows)<total else None,
                coverage="Static IDs, Lua calls and aliases, and numeric overlaps in standard Modbus and local word areas. Review dynamic scripts and other address ranges separately.")
