"""Small widget deltas using the real designer defaults and page-local CIDs."""
from collections import Counter
from copy import deepcopy
import re
import uuid

import hmi_tasks as io
from json_delta import _serialize
from page_history import _by_id
from project_references import (_action_fields, _calls, _literal, _objects, WIDGET_CALLBACKS, WIDGET_METHODS,
                                copy_action_controls, widget_targets)


WIDGET_EDITS = ("addWidget", "removeWidget", "copyWidgets")


def _transfer_layout(widgets, transfers, added):
    """Review visible content only. Frames, hosts and artwork often overlap by design."""
    from page_builder import number
    foreground = {"button","color_button","combo_button","function_key","checkbox","radiobutton",
                  "switch","toggle_switch","multi_state_switch","set_bit","set_word","slider","knob",
                  "switch-gauge","edit","mult_edit","sci_edit","combobox","listbox","date","calendar",
                  "label","lcd","numeric-indicator","numeric-datetime-indicator","digital-clock"}
    content = foreground | {"ui_list","list_view","grid","tree","recipe_view","event_view","chart",
                            "event_timeline","state_timeline","bit_lamp","word_lamp","barcode"}
    copied = {cid for item in transfers for cid in item["widgetIdMap"].values()}
    boxes = {}
    review = []
    for widget in widgets:
        kind = widget.get("widgetType")
        if not widget.get("visible",True) or not isinstance(kind,str) or kind not in content:
            continue
        x,y,w,h = (widget.get(key) for key in ("x","y","width","height"))
        if not all(number(v) for v in (x,y,w,h)) or w<=0 or h<=0:
            continue
        cid = widget["widgetId"]
        boxes[cid] = x,y,x+w,y+h
        if cid in copied and kind in foreground:
            review.append(cid)

    overlaps = []
    for cid in review:
        # Removing a reviewed box counts each new/new pair only once.
        x,y,right,bottom = boxes.pop(cid)
        for other,(ox,oy,r,b) in boxes.items():
            if right<=ox or r<=x or bottom<=oy or b<=y:
                continue
            if len(overlaps)==20:
                return dict(overlaps=overlaps,truncated=True)
            left,top = max(x,ox),max(y,oy)
            area = dict(x=left,y=top,width=min(right,r)-left,height=min(bottom,b)-top)
            overlaps.append(dict(newWidgetId=cid,otherWidgetId=other,otherIsNew=other in added,area=area))
    if overlaps:
        return dict(overlaps=overlaps,truncated=False)


def _events(widget):
    interactions = widget.get("props",{}).get("interactions") or {}
    if not isinstance(interactions,dict) or (interactions and interactions.get("schemaVersion") != 2):
        raise ValueError("Inspect unsupported widget interactions before editing")
    events = interactions.get("events",[])
    if not isinstance(events,list) or not all(isinstance(event,dict) for event in events):
        raise ValueError("Expected an array of native interaction events")
    return events


def _copy_references(copies, cid_map, *, across=False):
    # Same scope as WidgetCloneUtils. Never replace matching text in captions,
    # data addresses, external references or page navigation targets.
    events = {}
    for widget in copies:
        for event in _events(widget):
            old = event.get("id")
            trigger = event.get("trigger")
            if isinstance(trigger,dict):
                trigger = trigger.get("type")
            trigger = re.sub(r"[^A-Za-z0-9_.-]+","_",trigger.strip()) if isinstance(trigger,str) else ""
            if not isinstance(old,str) or not old.strip() or old in events or not trigger:
                raise ValueError("Missing or ambiguous interaction event identity")
            events[old] = event["id"] = f'event.{widget["widgetId"]}.{trigger}.{uuid.uuid4()}'

    def remap(record,key):
        name = record.get(key)
        if isinstance(name,str) and name.casefold() in cid_map:
            record[key] = cid_map[name.casefold()]
        elif across and name != "":
            raise ValueError(f"Include the referenced control {key}={name!r} in the cross-page copy")

    for widget in copies:
        props = widget.get("props",{})
        legacy = props.get("pipe.connection_peer_id")
        if legacy:
            if legacy.casefold() not in cid_map:
                raise ValueError("Copy the complete legacy pipe network")
            props["pipe.connection_peer_id"] = cid_map[legacy.casefold()]
        for record in props.get("pipe.connections",{}).values():
            peer = record["peer_id"].casefold()
            if peer not in cid_map:
                raise ValueError("Copy the complete pipe network or explicitly reconnect external endpoints")
            record["peer_id"] = cid_map[peer]
        for path,node in _objects(_events(widget)):
            if across and "actionType" in node:
                action = node["actionType"]
                if action == "script.execute" or action not in _action_fields():
                    raise ValueError(f"Review {action!r} at {path} before cross-page transfer")
            if node.get("actionType") == "event.invoke":
                params = node["parameters"]
                if params.get("eventId") in events:
                    params["eventId"] = events[params["eventId"]]
                elif across:
                    raise ValueError(f"Review external event.invoke {params.get('eventId')!r} before cross-page transfer")
            for row,key,_ in copy_action_controls(node):
                remap(row,key)
            if node.get("sourceType") == "controlProperty":
                remap(node["controlProperty"],"controlId")
            if node.get("valueMode") == "widget" and isinstance(node.get("source"),dict):
                remap(node["source"],"widgetID")
            if "targetControlId" in node:
                remap(node,"targetControlId")


def _copy_widgets(change, existing, bindings, groups, reserve, forbidden, z, *, across=False):
    from page_builder import number
    sources = change.get("sources")
    if (set(change) != {"op","sources","dx","dy"} or not isinstance(sources,dict)
            or not sources or not sources.keys() <= existing.keys() or None in sources.values()
            or not all(number(change[k]) for k in ("dx","dy"))):
        raise ValueError("copyWidgets needs existing sources {widgetId:tempRef} and numeric dx, dy")
    copies = [deepcopy(w) for cid,w in existing.items() if cid in sources]
    copies.sort(key=lambda w:w.get("z",0))
    counts = Counter(w.get("group_id",0) for w in copies)
    new_groups, cid_map = {}, {}
    available = 1
    for rank,widget in enumerate(copies,1):
        old = widget["widgetId"]
        if widget["widgetType"] in forbidden or widget.get("props",{}).get("bcg.commandKey") in forbidden:
            raise ValueError("Do not clone legacy controls")
        cid_map[old.casefold()] = widget["widgetId"] = reserve(widget["widgetType"],sources[old])
        widget["x"] += change["dx"]
        widget["y"] += change["dy"]
        widget["z"] = z + rank
        group = widget.get("group_id",0)
        if group > 0 and counts[group] >= 2 and group not in new_groups:
            while available in groups:
                available += 1
            new_groups[group] = available
            groups.add(available)
        widget["group_id"] = new_groups.get(group,0)
    _copy_references(copies,cid_map,across=across)
    return copies,[dict(deepcopy(row),controlId=cid_map[row["controlId"].casefold()])
                   for row in bindings if row.get("controlId","").casefold() in cid_map]


def allocate(prefix, reserved, script):
    # Match allocatePlannedWidgetId. A script can still refer to a deleted CID.
    suffixes = [name[len(prefix):] for name in reserved if name.startswith(prefix)]
    suffixes.extend(re.findall(r"(?:\b|\bon[A-Z][A-Za-z_]*?)" + re.escape(prefix)
                               + r"([1-9][0-9]*)(?![A-Za-z0-9_])", script))
    high = max((int(s) for s in suffixes if re.fullmatch(r"[0-9]{1,20}",s)
                and int(s) < 2**64-1-10000), default=0)
    return prefix + str(high+1)


def edit_widgets(raw, edits, lua, *, load_source=None):
    from page_builder import Builder, number
    page = io.strict_json(raw)
    existing = _by_id(page["widgets"])
    reserved = {key.casefold() for key in existing}
    script = lua.decode("utf-8-sig")
    prefixes = io.read_json(io.SKILL/"catalogs/controls/widget-id-prefixes.json")
    builder = Builder()
    removed, additions, names, transfers = set(), [], {}, []
    new_bindings = []
    groups = {w.get("group_id",0) for w in existing.values()}
    groups.update(e["widget"].get("group_id",0) for e in edits if isinstance(e.get("widget"),dict))
    def reserve(kind,ref,explicit=None):
        prefix = prefixes["prefixes"].get(kind,prefixes["default"])
        cid = explicit if explicit is not None else allocate(prefix,reserved,script)
        if not isinstance(cid,str) or not re.fullmatch("[A-Za-z_][A-Za-z0-9_]*",cid) or cid.casefold() in reserved:
            raise ValueError("Invalid, duplicate or already reserved widget ID")
        reserved.add(cid.casefold())
        if ref is not None:
            if not isinstance(ref,str) or not re.fullmatch("[A-Za-z_][A-Za-z0-9_]*",ref) or ref in names:
                raise ValueError("Expected a unique tempRef on this page")
            names[ref] = cid
        return cid

    z = max((w.get("z",0) for w in existing.values()),default=-1)
    for change in edits:
        if change.get("op") == "copyWidgets":
            source,controls = page,existing
            across = "sourcePath" in change
            if across:
                if load_source is None:
                    raise ValueError("Cross-page copy needs a verified source page")
                change = dict(change)
                source_path = change.pop("sourcePath")
                source_sha = change.pop("expectedSourceSha256",None)
                source = load_source(source_path,source_sha)
                controls = _by_id(source["widgets"])
            copies,bindings = _copy_widgets(change,controls,source.get("bindings",[]),groups,reserve,
                                            builder.forbidden,z,across=across)
            if across:
                transfers.append(dict(sourcePath=source_path,sourceSha256=source_sha,
                                      widgetIdMap={cid:names[ref] for cid,ref in change["sources"].items()}))
            new_bindings.extend(bindings)
            additions.extend(copies)
            z += len(copies)
            continue
        if change.get("op") == "removeWidget":
            cid = change.get("widgetId")
            if set(change) != {"op","widgetId"} or cid not in existing or cid in removed:
                raise ValueError("Expected one existing widgetId per removal")
            removed.add(cid)
            continue
        if change.get("op") != "addWidget" or set(change) - {"op","widget","tempRef"}:
            raise ValueError("Expected addWidget, copyWidgets or removeWidget")
        item = change.get("widget")
        if not isinstance(item, dict) or not {"type","x","y"} <= item.keys():
            raise ValueError("addWidget needs type, x and y")
        entry = builder.entries.get(item["type"])
        if not entry:
            raise ValueError("Unknown control type: " + str(item["type"]))
        if ("id" in item and item["id"] is None) or ("tempRef" in change and change["tempRef"] is None):
            raise ValueError("Omit unspecified id and tempRef")
        cid = reserve(entry["widgetType"],change.get("tempRef"),item.get("id"))
        widget = builder.widget(dict(item,id=cid,z=item.get("z",z+1)))
        if (not all(number(widget[k]) for k in ("x","y","z","width","height"))
                or not all(type(widget[k]) is bool for k in ("visible","enabled","locked","readOnly"))
                or type(widget["group_id"]) is not int or widget["group_id"] < 0):
            raise ValueError("Invalid geometry, group or widget flag for " + cid)
        z = max(z,widget["z"])
        additions.append(widget)
    page["widgets"] = [widget for cid,widget in existing.items() if cid not in removed] + additions
    if new_bindings:
        page["bindings"].extend(new_bindings)
    if removed and "bindings" in page:
        keys = {s.casefold() for s in removed}
        page["bindings"] = [v for v in page["bindings"] if v.get("controlId","").casefold() not in keys]
    report = dict(tempRefMap=names,addedWidgetIds=[w["widgetId"] for w in additions],
                  removedWidgetIds=sorted(removed))
    if transfers:
        report["crossPageCopies"] = transfers
        layout = _transfer_layout(page["widgets"],transfers,set(report["addedWidgetIds"]))
        if layout:
            report["layoutReview"] = layout
    return _serialize(page,raw.decode("utf-8-sig"),raw.startswith(b"\xef\xbb\xbf")),report


def resolve_text(text, names):
    def substitute(match):
        if match[1] not in names:
            raise ValueError("Unknown widget tempRef in paired Lua: " + match[1])
        return names[match[1]]
    value = re.sub(r"\{\{cid:([A-Za-z_][A-Za-z0-9_]*)\}\}",substitute,text)
    if "{{cid:" in value:
        raise ValueError("Invalid widget tempRef in paired Lua")
    return value


def _handler_calls(script):
    """Only direct UI calls owned by a unique named callback. Never retain data arguments."""
    from project_trace import _lua_graph
    functions,calls,_,valid = _lua_graph(script)
    handlers = {}
    if not valid:
        return handlers
    for name,definitions in functions.items():
        if not name.startswith(WIDGET_CALLBACKS) or len(definitions)!=1:
            continue
        owner,_,start,_ = definitions[0]
        methods = {}
        handlers[name] = start,methods
        for kind,method,line,raw in calls.get(owner,[]):
            if kind not in ("ui","conditional") or method not in WIDGET_METHODS:
                continue
            targets = methods.setdefault(method,{})
            cid = _literal(raw[0],{}) if raw else None
            # Prefer an unconditional occurrence if the same link also occurs in a branch.
            if cid not in targets or (targets[cid][1] and kind=="ui"):
                targets[cid] = line,kind=="conditional"
    return handlers


def check_transfer_lua(source, original, target, mapping):
    """Do not recreate opaque Lua. Require explicit counterparts for known page-local links."""
    def links(script, ids, strict):
        keys = {cid.casefold():new for cid,new in ids.items()}
        for line,method,args in _calls(script):
            if method == "function":
                for prefix in WIDGET_CALLBACKS:
                    if args[0].startswith(prefix) and args[0][len(prefix):] in ids:
                        yield prefix,ids[args[0][len(prefix):]]
            elif method in WIDGET_METHODS:
                if not args and method == "setWnd":
                    continue
                if not args and strict:
                    raise ValueError(f"Review dynamic ui:{method} in {source}:{line} before cross-page copy")
                if args:
                    for cid in widget_targets(method,args[0]):
                        if cid.casefold() in keys:
                            yield method,keys[cid.casefold()]
            elif strict and method == "executeAction" and (not args or args[0].startswith("control.")):
                raise ValueError(f"Review ui:executeAction in {source}:{line} before cross-page copy")

    original = original.decode("utf-8-sig")
    required = set(links(original,mapping,True))
    if not required:
        return []
    target = target.decode("utf-8-sig")
    found = set(links(target,{v:v for v in mapping.values()},False))
    # Another function can satisfy the page-wide link set. Check the original
    # handler separately without assuming that helpers or dynamic calls execute.
    original_calls = _handler_calls(original)
    target_calls = _handler_calls(target) if original_calls else {}
    review = []
    redirected = set()
    for handler,(_,methods) in original_calls.items():
        for prefix in WIDGET_CALLBACKS:
            if not handler.startswith(prefix) or handler[len(prefix):] not in mapping:
                continue
            name = prefix+mapping[handler[len(prefix):]]
            if name not in target_calls:
                continue
            start,actions = target_calls[name]
            for method,calls in methods.items():
                targets = actions.get(method,{})
                for cid,(line,conditional) in calls.items():
                    if cid not in mapping:
                        continue
                    expected = mapping[cid]
                    item = dict(sourceCallback=handler,targetCallback=name,method=method,sourceLine=line,
                                expectedControlId=expected,line=start,reason="missingCallbackOperation")
                    if expected in targets:
                        where,branch = targets[expected]
                        if conditional or not branch:
                            continue
                        item.update(reason="conditionalCallbackOperation",line=where,actualControlId=expected)
                    elif None in targets:
                        item.update(reason="dynamicCallbackTarget",line=targets[None][0])
                    elif len(calls)==len(targets)==1:
                        actual = next(iter(targets))
                        if re.fullmatch(r"[A-Za-z_]\w*",actual):
                            item.update(reason="differentCallbackTarget",line=targets[actual][0],actualControlId=actual)
                            redirected.add((method,expected))
                    review.append(item)
    missing = sorted(required - found - redirected)
    if missing:
        raise ValueError(f"Supply paired Lua for {source} using target tempRefs: {missing[:8]}")
    return review


def check_removals(page_bytes, lua_bytes, removed):
    keys = {cid.casefold() for cid in removed}
    if not keys:
        return
    for path,node in _objects(io.strict_json(page_bytes)):
        for row,key,tail in copy_action_controls(node):
            if str(row[key]).casefold() in keys:
                raise ValueError("Remaining action target of removed widget: " + str(path+tail))
        for key in ("controlId","targetWidgetId","peer_id","pipe.connection_peer_id","targetControlId","targetCid","widgetID"):
            if str(node.get(key,"")).casefold() in keys:
                raise ValueError("Remaining reference to removed widget: " + str(path+(key,)))
    for line,method,args in _calls(lua_bytes.decode("utf-8-sig")):
        if method=="function" and any(args[0] == prefix+cid for cid in removed for prefix in WIDGET_CALLBACKS):
            raise ValueError(f"Check Lua handler {args[0]} for removed widget at line {line}")
        if method in WIDGET_METHODS:
            if not args and method in ("setWnd","getListView"):
                continue
            if not args or any(cid.casefold() in keys for cid in widget_targets(method,args[0])):
                call = "setWnd" if method=="setWnd" else "ui:"+method
                raise ValueError(f"Check Lua widget reference {call} at line {line}")
