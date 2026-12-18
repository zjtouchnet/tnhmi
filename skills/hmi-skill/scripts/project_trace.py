"""Read-only, page-scoped tracing of configured actions and Lua dependencies."""
from collections import defaultdict
import re

from project_bindings import page_reads
from project_references import (CALLBACK_EVENTS, REGISTRATIONS, WIDGET_METHODS, _address, _key,
                                _action_target, _disjoint_bits, _layout, _literal, _lua_arguments,
                                _valid_bit_layout, action_controls, configured_action_refs,
                                lua_tokens, point_access, widget_targets)


def _lua_graph(script):
    """Index functions and call sites. Neither load nor execute the project."""
    items = lua_tokens(script)
    words = [word for word, _ in items]
    functions = defaultdict(list)
    calls = defaultdict(list)
    constants = {}
    assignments = defaultdict(int)
    reassigned = defaultdict(set)
    blocks = []
    args = _lua_arguments(words)
    if args is None:
        return {}, {}, {}, False
    owner = None
    conditional = False
    valid = True
    for i, (word, line) in enumerate(items):
        prev = words[i-1] if i else ""
        following = words[i+1:i+4]
        if word == "function":
            blocks.append((owner, conditional))
            if (owner is not None and i>=2 and words[i-2] in ("pcall","xpcall")
                    and prev=="(" and following[:2]==["(",")"] and (i<3 or words[i-3] not in (".",":"))):
                # pcall runs its first argument now. Do not descend into arbitrary stored closures.
                conditional = True
                continue
            owner = i
            conditional = False
            if len(blocks)>1:
                # A nested callback body is not part of the enclosing handler.
                calls[blocks[-1][0]].append((i, "nested", "", line))
                continue
            if len(following)>1 and following[0].isidentifier() and following[1]=="(":
                functions[following[0]].append((i, i+2, line, prev=="local"))
            elif prev=="=" and i>=2 and words[i-2].isidentifier() and following[:1]==["("]:
                functions[words[i-2]].append((i, i+1, line, i>=3 and words[i-3]=="local"))
            continue
        if word in ("if","do","repeat"):
            blocks.append((owner, conditional))
            conditional = True
        elif word in ("end","until"):
            if not blocks:
                valid = False
                break
            owner, conditional = blocks.pop()
        if word.isidentifier() and following[:1]==["="] and following[1:2]!=["="]:
            assignments[word] += 1
            reassigned[owner].add(word)
            if prev=="local" and not blocks and len(following)>1:
                value = _literal(following[1],{})
                if value is not None and (i+3==len(items) or following[2:3]==[";"]
                        or (items[i+3][1]>line and words[i+3].isidentifier()
                            and words[i+3] not in ("and","or"))):
                    constants[word] = value
        if word=="ui" and prev not in (".",":") and len(following)==3 and following[0]==":" and following[2]=="(":
            calls[owner].append((i+3,"conditional" if conditional else "ui",following[1],line))
        elif word=="setWnd" and prev==":" and following[:1]==["("]:
            local = (words[i+2:i+4]==["ui",":"] and words[i+4:i+5] in (["getDialogName"],["getDialogCode"])
                     and words[i+5:i+8]==["(",")",","])
            calls[owner].append((i+1,"localWindow" if local else "otherWindow",word,line))
        elif word.isidentifier() and following[:1]==["("] and prev not in ("function",":","."):
            calls[owner].append((i+1,"call",word,line))
    constants = {key:value for key,value in constants.items() if assignments[key]==1}
    return functions, {k:[(kind,name,line,args.get(i,[])) for i,kind,name,line in group]
                       for k,group in calls.items()}, (constants,args,reassigned), valid and not blocks


def _lua_trace(script, widget, widgets, emit, endpoint, peer, navigate):
    functions, calls, metadata, valid = _lua_graph(script)
    if not valid:
        emit("review",reason="luaStructure")
        return
    constants, args, reassigned = metadata
    cid = widget["widgetId"]
    handlers = defaultdict(list)
    for kind,method,line,raw in calls.get(None,[]):
        many = method=="setClickEventMany"
        if method not in REGISTRATIONS and not many:
            continue
        target = _literal(raw[0],constants) if raw else None
        if target is None:
            emit("review",reason="dynamicRegistration",line=line)
        elif cid in widget_targets(method,target):
            if many and not widget_targets(method,target).issubset(widgets):
                # The runtime checks the entire ID list before registering any of it.
                emit("review",reason="incompleteRegistrationGroup",line=line)
                continue
            handler = _literal(raw[1],constants) if len(raw)>1 else None
            handlers["click" if many else REGISTRATIONS[method]].append((handler,line,kind=="conditional"))
    if re.fullmatch(r"[A-Za-z_]\w*",cid,re.ASCII):
        for prefix,event in CALLBACK_EVENTS.items():
            name = prefix+cid
            if name in functions and event not in handlers:
                handlers[event].append((name,None,False))

    visited = set()
    def walk(name, params, chain):
        if name in chain or len(chain)>=12 or len(visited)>=128:
            emit("review",reason="recursiveOrLargeCallGraph",function=name)
            return
        candidates = functions[name]
        if len(candidates)!=1 or (not chain and candidates[0][3]):
            emit("review",reason="ambiguousOrLocalCallback",function=name)
            return
        index, opening, start, _ = candidates[0]
        names = dict(constants)
        for i,key in enumerate(args[opening]):
            names[key] = params[i] if i<len(params) and key not in reassigned[index] else None
        marker = (index,tuple(params))
        if marker in visited:
            return
        visited.add(marker)
        emit("function",function=name,line=start)
        for kind,method,line,raw in calls.get(index,[]):
            where = dict(function=name,line=line,method=method)
            if kind=="nested":
                emit("review",reason="nestedFunction",line=line)
                continue
            values = [_literal(word,names) for word in raw]
            first = values[0] if values else None
            if kind=="call":
                if method in functions:
                    emit("calls",**where)
                    walk(method,values,chain+(name,))
                continue
            if kind in ("localWindow","otherWindow"):
                if kind=="localWindow" and len(values)>=2:
                    peer(values[1],"controlContext",**where)
                else:
                    emit("review",reason="checkWindowTarget",**where)
                continue
            if method in REGISTRATIONS or method=="setClickEventMany":
                emit("review",reason="runtimeRegistration",**where)
            elif method in WIDGET_METHODS:
                peer(first, "controlRead" if method in ("get","getProp") else "controlUpdate",**where)
            elif method in ("readByID","writeByID"):
                endpoint({"pointId":first},method[:-4],**where)
            elif method in ("read","write"):
                pos = 4 if method=="write" else 3
                target = dict(zip(("deviceId","segment","address"),values[:3]))
                target.update(type=values[pos] if len(values)>pos else None,
                              length=values[pos+1] if len(values)>pos+1 else None)
                endpoint(target,method,**where)
            elif method=="executeAction" and first in ("page.navigate","variable.write"):
                target = _action_target(raw,names)
                if first=="page.navigate" and isinstance(target,str) and target:
                    navigate(target,action=first,**where)
                elif first=="variable.write" and isinstance(target,dict):
                    endpoint(target,"write",action=first,**where)
                else:
                    emit("review",reason="checkActionParameters",action=first,**where)
            elif method=="openDialog" and first:
                navigate(first,mode="dialog",**where)
            elif method in ("openDialog","executeAction"):
                emit("review",reason="inspectAction",**where)
    for event, registrations in handlers.items():
        for name,line,conditional in registrations:
            where = dict(event=event,registration="explicit" if line else "convention")
            if line:
                where["line"] = line
            if widget["widgetType"] in ("toggle_switch","switch") and event=="valueChanged":
                emit("review",reason="switchDispatchesClick",**where)
            elif not name or name not in functions:
                emit("review",reason="unresolvedCallback",**where)
            elif conditional or len(registrations)>1:
                emit("review",reason="conditionalOrMultipleRegistrations",**where)
            else:
                emit("callback",handler=name,**where)
                walk(name,[],())


def _writes_to_read_address(kind, read, write):
    """Resolve persisted control addresses before applying presentation-only binding overrides."""
    if not isinstance(read, dict):
        return False
    if kind=="edit":
        # resolvedEditWriteDevice falls back when an independent target was left blank.
        return bool(_key(read.get("segment")) and _key(read.get("address"))
                    and (not write.get("useDiffAddress") or not _key(write.get("address"))))
    if write.get("useDiffAddress") or not read.get("enabled"):
        return False
    if kind=="picture":
        prop = next((_key(read.get(key)) for key in ("propertyName","targetProperty","bindingProperty")
                     if _key(read.get(key))), "value")
        return prop=="value"
    return kind in ("switch","toggle_switch","bit_lamp","word_lamp")


def trace(sources, args):
    from hmi import device_enable_state_error, effective_device_enabled
    root, entry, manifest, pages, devices, source = sources
    if not args.page or not args.widget or args.offset<0 or not 1<=args.limit<=100:
        raise ValueError("Require page, widget, offset >= 0 and limit between 1 and 100")
    def check_busy():
        if (root/".hmi-task.lock").exists():
            raise ValueError("Project save in progress. Read again after the save.")
    check_busy()
    page_index = defaultdict(list)
    page_paths = set(pages.rglob("*.tui"))
    for path in page_paths:
        page_index[_key(path.stem)].append(path)
    candidates = page_index[_key(args.page)]
    if len(candidates)!=1:
        raise ValueError("Page is missing or ambiguous. Check the project inventory.")
    page = candidates[0]
    opened = {}
    def read(path):
        info, content = source(path)
        opened[path] = info
        return info, content
    ui, data = read(page)
    widgets = {w["widgetId"]:w for w in data["widgets"] if isinstance(w,dict) and isinstance(w.get("widgetId"),str)}
    if (data["ui_code"]!=page.stem or args.widget not in widgets
            or len({_key(cid) for cid in widgets})!=len(data["widgets"])):
        raise ValueError("Verify the page code and unique page-scoped control IDs")
    widget = widgets[args.widget]
    readings = page_reads(data, include_scene=True)
    location = ("widgets",data["widgets"].index(widget))
    script = page.with_suffix(".lua")
    rows = []
    current = ui
    def emit(kind, **fields):
        rows.append(dict(kind=kind,path=current["path"],**fields))

    def peer(cid, kind, **fields):
        if cid not in widgets:
            emit("review",reason="unknownControl",**fields)
        else:
            emit(kind,widgetId=cid,widgetType=widgets[cid]["widgetType"],**fields)

    checked_pages = {page: (ui, page.stem)}
    def navigate(target, **fields):
        matches = page_index.get(_key(target),[])
        if len(matches)!=1 or matches[0].stem!=target:
            emit("review",reason="unknownPage",**fields)
            return
        destination = matches[0]
        if destination not in checked_pages:
            info, document = read(destination)
            checked_pages[destination] = (info, document.get("ui_code") if isinstance(document, dict) else None)
        info, code = checked_pages[destination]
        if code != target:
            emit("review",reason="targetPageCodeMismatch",definition=info["path"],**fields)
            return
        emit("navigation",targetPageId=target,definition=info["path"],**fields)

    points = device_paths = None
    def endpoint(node, direction, **where):
        nonlocal points, device_paths
        by_id = "pointId" in node
        point_id = _key(node.get("pointId"))
        base = _address(node.get("deviceId"),node)
        if (by_id and not point_id) or (not by_id and not all(base)):
            emit("review",reason="dynamicPoint",direction=direction,**where)
            return
        if points is None:
            points = defaultdict(list)
            device_paths = set(devices.glob("*.json"))
            for path in sorted(device_paths):
                info, device = read(path)
                for index,point in enumerate(device.get("points",[])):
                    row = (info["path"],device,point,index)
                    points[_key(point.get("pointId"))].append(row)
                    points[_address(device["deviceId"],point)].append(row)
        choices = points[point_id if by_id else base]
        if not by_id and len(choices)>1:
            # A different, non-overlapping bit range is not a competing point.
            # Whole words and overlapping aliases still require review.
            choices = [row for row in choices if not _disjoint_bits(node, row[2])]
        if len(choices)!=1:
            if (not choices and not by_id and base[0]=="0" and base[1] in ("lw","rw","lb")
                    and re.fullmatch(r"[0-9]{1,10}",base[2])):
                where["localAddress"] = base[1].upper()+base[2]
            emit("review",reason="ambiguousPoint" if choices else "unregisteredPoint",
                 candidates=len(choices),direction=direction,**where)
            return
        path,device,point,index = choices[0]
        actual = _address(device["deviceId"],point)
        point_ref = dict(pointId=point["pointId"],deviceId=device["deviceId"],
                         definition=path,pointIndex=index,direction=direction)
        if (not _valid_bit_layout(point)
                or (not by_id and _layout(node)!=_layout(point))
                or (by_id and any(a and a!=b for a,b in zip(base,actual)))
                or (by_id and ("segment" in node or "address" in node)
                    and (not all(base) or _layout(node)!=_layout(point)))):
            emit("review",reason="pointLayoutMismatch",**point_ref,**where)
            return
        # The local HMI file has a dedicated loader. Only external devices use featureFlags.
        external = _key(device["deviceId"]) not in ("0", "local_hmi")
        enabled = effective_device_enabled(device) if external else device.get("enabled")
        access = point_access(point)
        emit("point",**point_ref,deviceEnabled=enabled,accessMode=access,**where)
        if external and device_enable_state_error(device):
            emit("review",reason="deviceEnableConflict",**point_ref,**where)
        elif external and not enabled:
            emit("review",reason="deviceDisabled",**point_ref,**where)
        if access not in (direction, "readWrite"):
            emit("review",reason="checkPointAccess",**point_ref,**where)
        if direction=="write":
            for reader in readings:
                binding = reader["node"]
                if "supersededBy" in reader or not binding:
                    continue
                if ((_address(binding.get("deviceId"),binding)==actual and _layout(binding)==_layout(point))
                        or (_key(binding.get("pointId"))==_key(point["pointId"])
                            and len(points[_key(point["pointId"])])==1)):
                    peer(reader["controlId"],"sameAddressReader",pointId=point["pointId"],
                         propertyName=reader["propertyName"],definition=ui["path"],
                         **({"sceneTarget": reader["sceneTarget"]} if "sceneTarget" in reader else {}))

    emit("control",widgetId=args.widget,widgetType=widget["widgetType"],pathComponents=location,
         enabled=widget.get("enabled",True),readOnly=widget.get("readOnly",False))
    props = widget.get("props",{})
    read_device = props.get("readDevice",{})
    for reading in readings:
        if reading["controlId"]!=args.widget:
            continue
        details = {k:v for k,v in reading.items() if k not in ("node","controlId")}
        if "supersededBy" in reading:
            emit("supersededRead",**details)
        elif reading["node"] is None:
            emit("review",reason="checkBindingSource",**details)
        else:
            endpoint(reading["node"],"read",**details)
    write_device = props.get("writeDevice")
    if isinstance(write_device,dict) and write_device.get("enabled"):
        details = dict(pathComponents=location+("props","writeDevice"))
        if _writes_to_read_address(widget["widgetType"],read_device,write_device):
            write_device = read_device
            details["usesReadAddress"] = True
        endpoint(write_device,"write",**details)

    for i,event in enumerate(props.get("interactions",{}).get("events",[])):
        event_loc = location+("props","interactions","events",i)
        event_id = event.get("id")
        trigger = event.get("trigger")
        trigger = trigger.get("type") if isinstance(trigger,dict) else trigger
        emit("event",eventId=event_id,trigger=trigger,
             enabled=event.get("enabled",True),pathComponents=event_loc)
        if event.get("enabled") is False:
            continue
        if widget["widgetType"] in ("toggle_switch","switch") and trigger=="valueChanged":
            emit("review",reason="switchDispatchesClick",eventId=event_id,pathComponents=event_loc)
            continue
        for j,step in enumerate(event.get("steps",[])):
            loc = event_loc+("steps",j)
            action = step.get("actionType")
            params = step.get("parameters",{})
            where = dict(eventId=event_id,action=action,pathComponents=loc)
            emit("action",**where)
            if action=="variable.write" and isinstance(params.get("target"),dict):
                endpoint(params["target"],"write",pathComponents=loc+("parameters","target"),eventId=event_id)
            elif action=="recipe.manage":
                matches = [k for k,recipe in enumerate(manifest.get("recipes",[]))
                           if recipe.get("recipeId") and recipe["recipeId"]==params.get("recipeId")]
                if len(matches)==1:
                    emit("recipe",recipeId=params["recipeId"],command=params.get("command"),
                         definition=entry["path"],recipeIndex=matches[0],**where)
                else:
                    emit("review",reason="unknownRecipe",**where)
            elif action=="script.execute":
                emit("review",reason="inlineScript",**where)
            elif action=="page.navigate":
                navigate(params.get("target"),**where)
            elif action=="event.invoke":
                emit("review",reason="followInvokedEvent",targetEventId=params.get("eventId"),**where)
            for row, key, tail, direction, dormant in configured_action_refs(step):
                fields = dict(pathComponents=loc+tail, eventId=event_id)
                if dormant or step.get("enabled") is False:
                    emit("review", reason="inactiveActionBinding", direction=direction, **fields)
                elif isinstance(row[key], dict):
                    endpoint(row[key], direction, **fields)
                else:
                    peer(row[key], "controlRead" if direction == "read" else "controlUpdate", **fields)
            for row,key,tail in action_controls(step):
                peer(row[key],"controlUpdate",pathComponents=loc+tail,eventId=event_id)
    had_script = script.exists()
    if had_script:
        current, raw = read(script)
        try:
            lua = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            emit("review",reason="luaEncoding")
        else:
            _lua_trace(lua,widget,widgets,emit,endpoint,peer,navigate)
    # Do not issue evidence for a mix of file revisions.
    source(root/entry["path"])
    for path in opened:
        source(path)
    if had_script!=script.exists():
        raise ValueError("Paired script changed during inspection")
    # Rechecking opened files alone misses newly copied pages or device
    # definitions that can make a previously unique ID ambiguous.
    if page_paths!=set(pages.rglob("*.tui")) or (
            device_paths is not None and device_paths!=set(devices.glob("*.json"))):
        raise ValueError("Project inventory changed during inspection. Read the target again")
    check_busy()
    end = args.offset+args.limit
    return dict(success=True,manifest=entry,pageId=page.stem,widgetId=args.widget,
                sources={info["path"]:info["sha256"] for info in opened.values()},
                matches=rows[args.offset:end],total=len(rows),nextOffset=end if end<len(rows) else None,
                needsReview=sum(row["kind"]=="review" for row in rows),
                coverage="Static candidates on this page only. Check guards, branches, dynamic calls and actual feedback before claiming behavior.")
