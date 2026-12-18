"""Check saved JSON references without opening files or interpreting Lua."""
from collections import Counter, defaultdict

from project_bindings import page_reads
from project_references import _action_fields, _address, _key, _layout, action_controls, configured_action_refs, point_access
from project_trace import _writes_to_read_address


def _object(value):
    return value if isinstance(value, dict) else {}


def _rows(node, field):
    rows = node.get(field)
    if isinstance(rows, list):
        yield from ((i, row) for i, row in enumerate(rows) if isinstance(row, dict))


def _id(value):
    if type(value) in (str, int):
        return str(value).strip()
    return ""


def _device(value):
    key = _key(_id(value))
    return "0" if key == "local_hmi" else key


def _source_layout(node):
    if not isinstance(node.get("fields", {}), dict):
        return None
    return _layout(node)


def _reference_objects(value, path=(), inactive=False):
    if isinstance(value, dict):
        inactive = inactive or value.get("enabled") is False or value.get("visible") is False
        yield path, value, inactive
        for key, child in value.items():
            if key in ("constant", "defaultValue"):
                continue
            if key == "value" and not _object(child).get("sourceType"):
                continue
            yield from _reference_objects(child, path + (key,), inactive)
    elif isinstance(value, list):
        for i, child in enumerate(value):
            yield from _reference_objects(child, path + (i,), inactive)


def _page_reads(page):
    # Keep original array positions when the snapshot contains malformed records.
    widgets, bindings = [], []
    if isinstance(page.get("widgets"), list):
        for widget in page["widgets"]:
            widget = _object(widget)
            props = _object(widget.get("props"))
            props = {k: v for k, v in props.items()
                     if k not in ("chartBindings", "gridBindings") or isinstance(v, list)}
            widgets.append(dict(widgetId=_id(widget.get("widgetId")),
                                widgetType=_id(widget.get("widgetType")), props=props))
    if isinstance(page.get("bindings"), list):
        for row in page["bindings"]:
            bindings.append({k: _id(v) for k, v in _object(row).items()
                             if k in ("controlId", "propertyName", "variableId")})
    return page_reads(dict(widgets=widgets, bindings=bindings), include_scene=True)


def scan(documents, manifest_path, devices_dir):
    """Return stable findings for a parsed snapshot or a staged replacement view."""
    root = manifest_path.parent
    manifest = _object(documents.get(manifest_path))
    page_dir = root / (_id(_object(manifest.get("paths")).get("pages")) or "pages")
    device_rows, pages, templates = {}, {}, {}
    for path, doc in sorted(documents.items()):
        if not isinstance(doc, dict) or not path.is_relative_to(root):
            continue
        if path.parent == devices_dir and path.suffix.casefold() == ".json":
            device_rows[path] = doc
        elif path.is_relative_to(page_dir) and path.suffix.casefold() == ".tui":
            pages[path] = doc
        elif path.parent == root / ".tn-ai" / "templates" and path.suffix.casefold() == ".json":
            templates[path] = doc

    findings = []

    def add(path, loc, code, target, inactive=False, *, review=False, page_id="", widget_id=""):
        row = dict(code=code, severity="review" if inactive or review else "error",
                   path=path.relative_to(root).as_posix(), pathComponents=list(loc), target=target)
        if page_id:
            row["pageId"] = page_id
        if widget_id:
            row["widgetId"] = widget_id
        findings.append(row)

    device_ids = Counter()
    points = defaultdict(list)
    local_points = defaultdict(list)
    addresses = defaultdict(set)
    for path, device in device_rows.items():
        name = _id(device.get("deviceId"))
        owner = _device(name)
        if owner:
            device_ids[owner] += 1
            if device_ids[owner] > 1:
                add(path, ("deviceId",), "duplicate_device_id", {"deviceId": name})
        for i, point in _rows(device, "points"):
            point_id = _id(point.get("pointId"))
            mode = point_access(point)
            if point_id:
                key = _key(point_id)
                if points[key]:
                    add(path, ("points", i, "pointId"), "duplicate_point_id", {"pointId": point_id, "deviceId": name})
                points[key].append((owner, point, mode))
                local_points[(owner, key)].append((owner, point, mode))
            base = _address(owner, point)
            if all(base):
                addresses[(base, _source_layout(point))].add(mode)

    page_ids = Counter()
    page_widgets = defaultdict(set)
    events = Counter()
    recipe_ids = {_key(_id(recipe.get("recipeId"))) for _, recipe in _rows(manifest, "recipes")}
    for path, page in pages.items():
        page_id = _id(page.get("ui_code"))
        if page_id:
            page_ids[_key(page_id)] += 1
            if page_ids[_key(page_id)] > 1:
                add(path, ("ui_code",), "duplicate_page_id", {"pageId": page_id}, page_id=page_id)
        for _, widget in _rows(page, "widgets"):
            if page_id and _id(widget.get("widgetId")):
                page_widgets[_key(page_id)].add(_id(widget["widgetId"]))
            interactions = _object(_object(widget.get("props")).get("interactions"))
            for _, event in _rows(interactions, "events"):
                if _id(event.get("id")):
                    events[_id(event["id"])] += 1

    def named(path, loc, field, value, known, inactive=False, *, exact=False, required=False, **context):
        value = _id(value)
        key = value if exact else _key(value)
        if (value or required) and key not in known:
            add(path, loc, "missing_" + field, {field: value} if value else {}, inactive, **context)

    def endpoint(path, loc, node, direction, inactive=False, *, required=True, point_required=False,
                 leaf=False, **context):
        node = _object(node)
        owner = _device(node.get("deviceId"))
        target = {k: _id(node[k]) for k in ("deviceId", "segment", "address") if k in node and _id(node[k])}
        point_fields = [k for k in ("pointId", "point_id", "variableId") if k in node and _id(node[k])]
        if owner and owner != "0" and owner not in device_ids:
            add(path, loc if leaf else loc + ("deviceId",), "missing_deviceId", target, inactive, **context)
            return
        if point_fields or point_required:
            field = point_fields[0] if point_fields else "pointId"
            at = loc if leaf else loc + (field,)
            point_id = _id(node.get(field))
            if point_id:
                target["pointId"] = point_id
            if any(_key(_id(node[k])) != _key(point_id) for k in point_fields[1:]):
                add(path, at, "conflicting_point_ids", target, inactive, review=True, **context)
                return
            matches = local_points.get((owner, _key(point_id))) if owner else points.get(_key(point_id))
            if not matches:
                add(path, at, "missing_pointId", target, inactive, **context)
                return
            if len(matches) != 1:
                add(path, at, "ambiguous_point_id", target, inactive, review=True, **context)
                return
            _, point, mode = matches[0]
            if any(k in target and _key(node[k]) != _key(point.get(k)) for k in ("segment", "address")):
                add(path, at, "point_address_conflict", target, inactive, review=True, **context)
            if direction and mode not in (direction, "readWrite"):
                add(path, at, "point_access_mismatch" if mode else "unknown_point_access",
                    target, inactive, review=mode is None, **context)
            return
        if not all(k in target for k in ("deviceId", "segment", "address")):
            if required:
                add(path, loc, "incomplete_address", target, inactive, **context)
            return
        if owner == "0" and _key(target["segment"]) == "recipe":
            recipe_var(path, loc if leaf else loc + ("address",), target["address"], inactive, **context)
            return
        modes = addresses.get((_address(owner, node), _source_layout(node)), set())
        if direction and modes and None not in modes and not modes.intersection((direction, "readWrite")):
            # Runtime direct I/O can bypass the registered point's access mode.
            add(path, loc, "direct_address_access_review", target, inactive, review=True, **context)

    def recipe_var(path, loc, variable, inactive=False, **context):
        # Recipe IDs can contain dots. The final record and field components
        # come after the ID, regardless of whether the record is sys/current.
        parts = variable[7:].rsplit(".", 2)
        if variable.upper().startswith("RECIPE.") and len(parts) == 3:
            named(path, loc, "recipeId", parts[0], recipe_ids, inactive, **context)

    named(manifest_path, ("homePageId",), "pageId", manifest.get("homePageId"), page_ids, required=True)
    for i, group in _rows(_object(manifest.get("history")), "groups"):
        for j, row in _rows(group, "points"):
            endpoint(manifest_path, ("history", "groups", i, "points", j), row, "read",
                     group.get("enabled") is False or row.get("enabled") is False, point_required=True)
    for i, event in _rows(_object(manifest.get("events")), "events"):
        loc = ("events", "events", i)
        inactive = event.get("enabled") is False
        source = _object(event.get("source"))
        endpoint(manifest_path, loc + ("source",), source, "read", inactive,
                 point_required=source.get("sourceKind") == "point")
        trigger = _object(event.get("trigger"))
        if (_key(trigger.get("valueMode")) == "dynamic_address"
                and _key(trigger.get("operator")) not in ("on", "off", "rising", "falling")):
            endpoint(manifest_path, loc + ("trigger", "source"), trigger.get("source"), "read", inactive)
        output = _object(event.get("notification"))
        if output.get("enabled") is True:
            endpoint(manifest_path, loc + ("notification",), output, "write", inactive)

    for i, loop in _rows(manifest, "pidLoops"):
        loc = ("pidLoops", i)
        inactive = loop.get("enabled") is not True
        for name, direction in (("pv", "read"), ("out", "write")):
            endpoint(manifest_path, loc + (name,), loop.get(name), direction, inactive)
        for name, direction in (("sp", "read"), ("mode", "read"), ("manualOutput", "read"), ("statusOutput", "write")):
            option = _object(loop.get(name))
            if (name == "sp" and option.get("source") == "device") or (name != "sp" and option.get("enabled") is True):
                endpoint(manifest_path, loc + (name, "address"), option.get("address"), direction, inactive)

    for i, recipe in _rows(manifest, "recipes"):
        loc = ("recipes", i)
        fields = {_id(row.get("fieldName")) for _, row in _rows(recipe, "parameters")}
        for j, record in _rows(recipe, "records"):
            for field in _object(record.get("values")):
                named(manifest_path, loc + ("records", j, "values", field), "recipeField", field, fields, exact=True)
        folded = {_key(field) for field in fields}
        for j, target in _rows(recipe, "plcTargets"):
            at = loc + ("plcTargets", j)
            owner = _device(target.get("deviceId"))
            if owner not in device_ids and owner != "0":
                add(manifest_path, at + ("deviceId",), "missing_deviceId", {"deviceId": _id(target.get("deviceId"))})
            for k, mapping in _rows(target, "mappings"):
                named(manifest_path, at + ("mappings", k, "fieldName"), "recipeField",
                      mapping.get("fieldName"), folded, required=True)

    for path, device in device_rows.items():
        if _device(device.get("deviceId")) == "0":
            continue  # Local HMI does not load saved members.
        for i, member in _rows(device, "members"):
            if _id(member.get("pointId")):
                endpoint(path, ("members", i), dict(pointId=member["pointId"], deviceId=device.get("deviceId")), None)

    simulation = root / "simulation.json"
    for i, row in _rows(_object(documents.get(simulation)), "simulations"):
        endpoint(simulation, ("simulations", i), row, None, row.get("enabled") is False)

    for path, page in pages.items():
        page_id = _id(page.get("ui_code"))
        widgets = dict(_rows(page, "widgets"))
        own_widgets = set()
        for i, widget in widgets.items():
            widget_id = _id(widget.get("widgetId"))
            if not widget_id:
                continue
            if widget_id in own_widgets:
                add(path, ("widgets", i, "widgetId"), "duplicate_widget_id", {"widgetId": widget_id},
                    page_id=page_id, widget_id=widget_id)
            own_widgets.add(widget_id)
        checked = set()
        for read in _page_reads(page):
            loc = read["pathComponents"]
            widget = read["controlId"]
            context = dict(page_id=page_id, widget_id=widget)
            inactive = "supersededBy" in read
            binding = read["node"]
            if loc[0] == "bindings":
                named(path, loc[:-1] + ("controlId",), "widgetId", widget, own_widgets,
                      exact=True, required=True, **context)
                if read["sourceKind"] == "runtimeVariable":
                    variable = _id(_object(page["bindings"][loc[1]]).get("variableId"))
                    if not variable:
                        add(path, loc, "missing_binding_source", {}, inactive, **context)
                    else:
                        recipe_var(path, loc, variable, inactive, **context)
                    continue
            checked.add(loc)
            if binding is None:
                add(path, loc, "unresolved_binding_source", {}, inactive, review=True, **context)
            else:
                if loc[0] == "widgets":
                    source = page
                    for component in loc:
                        source = source[component]
                    binding = {**binding, **{k: source[k] for k in ("pointId", "point_id", "variableId") if k in source}}
                endpoint(path, loc, binding, "read", inactive, leaf=loc[0] == "bindings", **context)

        for i, widget in widgets.items():
            props = _object(widget.get("props"))
            kind = _key(widget.get("widgetType"))
            loc = ("widgets", i, "props")
            context = dict(page_id=page_id, widget_id=_id(widget.get("widgetId")))
            if kind == "tab":
                for j, entry in _rows(props, "value"):
                    named(path, loc + ("value", j, "id"), "pageId", entry.get("id"), page_ids,
                          entry.get("visible") is False, required=True, **context)
            if kind in ("ui_list", "list_view"):
                for field in ("templateUiCode", "titleTemplateUiCode"):
                    named(path, loc + (field,), "pageId", props.get(field), page_ids, **context)
            if kind in ("grid", "recipe_view"):
                field = "gridRecipeId" if kind == "grid" else "recipeId"
                named(path, loc + (field,), "recipeId", props.get(field), recipe_ids, **context)
            write = _object(props.get("writeDevice"))
            read = _object(props.get("readDevice"))
            if write.get("enabled"):
                # Source-level shared bindings are also used by template
                # mappings. Keep the edit-specific independent-address fallback.
                uses_read = (bool(read.get("enabled")) and not write.get("useDiffAddress")
                             or _writes_to_read_address(kind, read, write))
                endpoint(path, loc + ("writeDevice",), read if uses_read else write, "write",
                         leaf=uses_read, **context)
                checked.add(loc + ("writeDevice",))

            remote_arguments = set()
            for tail, node, inactive in _reference_objects(props):
                at = loc + tail
                if node.get("target.type") == "page":
                    named(path, at + ("target.ref",), "pageId", node.get("target.ref"), page_ids, inactive, **context)
                if node.get("type") == "page":
                    named(path, at + ("ref",), "pageId", node.get("ref"), page_ids, inactive, **context)
                for field in ("controlId", "targetWidgetId", "targetControlId", "targetCid", "pipe.connection_peer_id"):
                    if at + (field,) in checked or (field == "targetControlId" and at in remote_arguments):
                        continue
                    named(path, at + (field,), "widgetId", node.get(field), own_widgets, inactive, exact=True, **context)
                if kind == "pipe":
                    named(path, at + ("peer_id",), "widgetId", node.get("peer_id"), own_widgets, inactive, exact=True, **context)
                if node.get("sourceType") == "deviceVariable" and at + ("deviceVariable",) not in checked:
                    ref = _object(node.get("deviceVariable"))
                    # Scene reads above have already resolved overrides. Remaining
                    # scene sources outside interactions are dormant metadata.
                    dormant = kind == "scene3d" and "interactions" not in tail and tail[:1] in (
                        ("scene3d",), ("scene3d.instances",), ("scene3d.automation",))
                    endpoint(path, at + ("deviceVariable",), ref, "read", inactive or dormant, **context)
                    checked.add(at + ("deviceVariable",))
                if at not in checked and {"deviceId", "segment", "address"}.issubset(node) and not inactive:
                    endpoint(path, at, node, None, **context)
                action = node.get("actionType")
                params = _object(node.get("parameters"))
                if not isinstance(action, str):
                    continue
                user_window = action == "window.open" and params.get("targetKind", "user") == "user"
                if action in ("page.navigate", "window.open"):
                    destination = _key(_id(params.get("target")))
                    for index, argument in _rows(params, "arguments"):
                        arg_path = at + ("parameters", "arguments", index)
                        remote_arguments.add(arg_path)
                        if (action == "page.navigate" or user_window) and page_ids[destination] == 1:
                            named(path, arg_path + ("targetControlId",), "widgetId", argument.get("targetControlId"),
                                  page_widgets[destination], inactive, exact=True, **context)
                for field, parameter_type in _action_fields().get(action, {}).items():
                    if parameter_type == "pageTarget" or field == "target" and (
                            user_window or action == "window.close" and params.get("targetKind") == "user"):
                        named(path, at + ("parameters", field), "pageId", params.get(field), page_ids, inactive,
                              required=action in ("page.navigate", "window.open"), **context)
                    if parameter_type == "recipeDefinition":
                        named(path, at + ("parameters", field), "recipeId", params.get(field), recipe_ids,
                              inactive, required=True, **context)
                if action == "event.invoke":
                    named(path, at + ("parameters", "eventId"), "eventId", params.get("eventId"), events,
                          inactive, exact=True, required=True, **context)
                if action == "variable.write":
                    target_path = at + ("parameters", "target")
                    endpoint(path, target_path, params.get("target"), "write", inactive, **context)
                    checked.add(target_path)
                for row, field, suffix, direction, dormant in configured_action_refs(node):
                    target_path = at + suffix
                    if isinstance(row[field], dict):
                        endpoint(path, target_path, row[field], direction, inactive or dormant, **context)
                        checked.add(target_path)
                    else:
                        named(path, target_path, "widgetId", row[field], own_widgets, inactive or dormant,
                              exact=True, **context)
                        checked.add(target_path)
                for row, field, suffix in action_controls(node):
                    if field == "tabControlId" and (params.get("tabTargetScope") == "parent"
                            or params.get("openMode", params.get("navigationMode", "tab")) != "tab"):
                        continue
                    named(path, at + suffix, "widgetId", row[field], own_widgets, inactive, exact=True, **context)

    for path, state in templates.items():
        if state.get("projectId") != manifest.get("projectId") or not _id(state.get("template")):
            continue
        context = dict(page_id=_id(state.get("pageId")))
        for field in ("template", "pageId"):
            named(path, (field,), "pageId", state.get(field), page_ids, required=True, **context)
        for field in ("sources", "points"):
            for role, ref in _object(state.get(field)).items():
                point_id = _id(ref)
                endpoint(path, (field, role), {"pointId": point_id}, None, point_required=True, leaf=True, **context)

    return findings
