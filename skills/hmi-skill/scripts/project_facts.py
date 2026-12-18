"""Extract offline facts from one parsed native HMI document."""

from pathlib import PurePosixPath
import re

from project_bindings import _offset, scene_section
from project_integrity import _object, _page_reads, _rows
from project_references import _action_fields, action_controls, configured_action_refs
from project_relink import _READ_MODIFY_WRITE
from project_trace import _writes_to_read_address


_ID = re.compile(r"[\w.:%$@/+#\[\]-]{1,128}")


def _token(value):
    if type(value) in (str, int):
        value = str(value).strip()
        if _ID.fullmatch(value) and "://" not in value:
            return value
    return ""


def _short(value, limit):
    if type(value) in (str, int):
        value = str(value).strip()
        if 0 < len(value) <= limit and value.isprintable() and "://" not in value:
            return value
    return ""


def _ref(kind, identifier, **scope):
    identifier = _token(identifier)
    if identifier:
        return dict(kind=kind, id=identifier, **scope)


def _device(value):
    device = _token(value)
    return "0" if device.casefold() == "local_hmi" else device


def _recipe(variable):
    parts = variable[7:].rsplit(".", 2)
    if variable.upper().startswith("RECIPE.") and len(parts) == 3 and all(parts):
        return _ref("recipe", parts[0])


def _endpoint(raw, *, point_only=False):
    row = _object(raw)
    owner = _device(row.get("deviceId"))
    point_ids = [_token(row.get(k)) for k in ("pointId", "point_id", "variableId")]
    point_ids = [point for point in point_ids if point]
    if point_ids:
        if len({point.casefold() for point in point_ids}) == 1:
            return _ref("point", point_ids[0], **({"deviceId": owner} if owner else {}))
        return None
    segment, address = _token(row.get("segment")), _short(row.get("address"), 160)
    if point_only or not (owner and segment and address):
        return None
    if owner == "0":
        if segment.upper() == "RECIPE":
            return _recipe(address)
        if segment.upper() == "LSYSVAR":
            return None
        parsed = _offset(segment, address)
        if parsed:
            segment, address = parsed
    return dict(kind="address", deviceId=owner, segment=segment, address=address)


class _Facts:
    def __init__(self):
        self.nodes = []
        self.links = []

    def node(self, ref, row, path, **fields):
        if ref:
            display = _short(row.get("displayName"), 96)
            internal = _short(row.get("name"), 96)
            name = display or internal or ref["id"]
            if display and internal != display and _token(internal):
                fields["alias"] = internal
            self.nodes.append(dict(ref, name=name, pathComponents=list(path), **fields))
        return ref

    def link(self, source, target, relation, path, review=False):
        if source and target:
            row = dict(source=source, target=target, relation=relation, pathComponents=list(path))
            if review:
                row["review"] = True
            self.links.append(row)


def _device_facts(facts, doc):
    device = facts.node(_ref("device", doc.get("deviceId")), doc, ("deviceId",))
    if not device:
        return
    owner = device["id"]
    for i, row in _rows(doc, "points"):
        at = ("points", i, "pointId")
        endpoint = _endpoint(dict(deviceId=owner, segment=row.get("segment"), address=row.get("address"))) or {}
        facts.node(_ref("point", row.get("pointId"), deviceId=owner), row, at,
                   segment=endpoint.get("segment", ""), address=endpoint.get("address", ""))
    if _device(owner) != "0":
        for i, row in _rows(doc, "members"):
            facts.link(device, _ref("point", row.get("pointId"), deviceId=owner), "uses",
                       ("members", i, "pointId"), row.get("enabled") is False)


def _recipe_targets(facts, recipe, row, path):
    for i, target in _rows(row, "plcTargets"):
        at = path + ("plcTargets", i)
        owner = _device(target.get("deviceId"))
        inactive = target.get("enabled") is False
        facts.link(recipe, _ref("device", owner), "uses", at + ("deviceId",), inactive)

        def address(segment, offset):
            return _endpoint(dict(deviceId=owner, segment=target.get(segment), address=target.get(offset)))

        if str(target.get("addressMode", "")).casefold() == "individual":
            for j, mapping in _rows(target, "mappings"):
                end = _endpoint(dict(mapping, deviceId=owner))
                direction = str(mapping.get("direction", "both")).casefold()
                for relation in ("read", "write"):
                    if direction in (relation, "both") or (relation == "read" and direction == "write"
                            and target.get("verifyAfterWrite", True)):
                        facts.link(recipe, end, relation, at + ("mappings", j),
                                   inactive or mapping.get("enabled") is False)
        else:
            # A continuous target declares a base address. Field offsets depend on layout.
            end = address("startSegment", "startAddress")
            facts.link(recipe, end, "read", at + ("startAddress",), inactive)
            facts.link(recipe, end, "write", at + ("startAddress",), inactive)
        if str(target.get("transferMode", "")).casefold().startswith("coordinated"):
            for field, direction in (("request", "write"), ("complete", "read"), ("error", "read")):
                offset = field + "Address"
                facts.link(recipe, address(field + "Segment", offset), direction, at + (offset,), inactive)


def _manifest_facts(facts, doc):
    project = facts.node(_ref("project", doc.get("projectId")), doc, ("projectId",))
    facts.link(project, _ref("page", doc.get("homePageId")), "navigate", ("homePageId",))
    history = _object(doc.get("history"))
    for i, row in _rows(history, "groups"):
        at = ("history", "groups", i)
        group = facts.node(_ref("history", row.get("groupId")), row, at + ("groupId",))
        for j, point in _rows(row, "points"):
            facts.link(group, _endpoint(point, point_only=True), "read", at + ("points", j),
                       row.get("enabled") is False or point.get("enabled") is False)
    for i, row in _rows(_object(doc.get("events")), "events"):
        at = ("events", "events", i)
        alarm = facts.node(_ref("alarm", row.get("eventId")), row, at + ("eventId",))
        inactive = row.get("enabled") is False
        source = _object(row.get("source"))
        facts.link(alarm, _endpoint(source, point_only=source.get("sourceKind") == "point"), "read",
                   at + ("source",), inactive)
        trigger = _object(row.get("trigger"))
        if (trigger.get("valueMode") == "dynamic_address"
                and trigger.get("operator") not in ("on", "off", "rising", "falling")):
            facts.link(alarm, _endpoint(trigger.get("source")), "read", at + ("trigger", "source"), inactive)
        notification = _object(row.get("notification"))
        facts.link(alarm, _endpoint(notification), "write", at + ("notification",),
                   inactive or notification.get("enabled") is not True)
    for i, row in _rows(doc, "pidLoops"):
        at = ("pidLoops", i)
        loop = facts.node(_ref("pid", row.get("id")), row, at + ("id",))
        inactive = row.get("enabled") is not True
        for key, relation in (("pv", "read"), ("out", "write")):
            facts.link(loop, _endpoint(row.get(key)), relation, at + (key,), inactive)
        for key, relation in (("sp", "read"), ("mode", "read"), ("manualOutput", "read"), ("statusOutput", "write")):
            option = _object(row.get(key))
            if key != "sp" or option.get("source") == "device":
                facts.link(loop, _endpoint(option.get("address")), relation, at + (key, "address"),
                           inactive or (key != "sp" and option.get("enabled") is not True))
    for i, row in _rows(doc, "recipes"):
        at = ("recipes", i)
        recipe = facts.node(_ref("recipe", row.get("recipeId")), row, at + ("recipeId",))
        _recipe_targets(facts, recipe, row, at)


def _typed_values(facts, owner, value, path, review=False):
    """Walk structured parameter records, stopping at each selected value source."""
    if isinstance(value, list):
        for i, child in enumerate(value):
            _typed_values(facts, owner, child, path + (i,), review)
    elif isinstance(value, dict):
        review = review or value.get("enabled") is False
        kind = value.get("sourceType")
        if kind == "deviceVariable":
            facts.link(owner, _endpoint(value.get(kind)), "read", path + (kind,), review)
        elif kind == "controlProperty":
            ref = _ref("widget", _object(value.get(kind)).get("controlId"), pageId=owner["pageId"])
            facts.link(owner, ref, "read", path + (kind, "controlId"), review)
        elif kind is None:
            for key, child in value.items():
                if key in ("constant", "defaultValue", "staticData", "data", "rows", "value", "password", "secret"):
                    # Only an explicitly typed value can occupy a value slot.
                    if key != "value" or not _object(child).get("sourceType"):
                        continue
                _typed_values(facts, owner, child, path + (key,), review)


def _steps(facts, owner, events, config, field, path, review=False, in_error=False):
    page = owner["pageId"]
    for i, step in _rows(config, field):
        at = path + (field, i)
        action = step.get("type", step.get("actionType"))
        if not isinstance(action, str):
            continue
        params_field = "params" if _object(step.get("params")) else "parameters"
        params = _object(step.get(params_field))
        p = at + (params_field,)
        inactive = review or step.get("enabled") is False
        user_window = action in ("window.open", "window.close") and params.get(
            "targetKind", "current" if action == "window.close" else "user") == "user"
        saved = dict(actionType=action, parameters=params)
        for row, key, suffix, relation, dormant in configured_action_refs(saved):
            value = row[key]
            target = _endpoint(value) if isinstance(value, dict) else _ref("widget", value, pageId=page)
            facts.link(owner, target, relation, p + suffix[1:], inactive or dormant)
        for key, kind in _action_fields().get(action, {}).items():
            value = params.get(key)
            loc = p + (key,)
            if kind == "pageTarget" or (key == "target" and user_window):
                facts.link(owner, _ref("page", value), "navigate", loc, inactive)
            elif kind == "recipeDefinition":
                facts.link(owner, _ref("recipe", value), "uses", loc, inactive)
            elif kind == "eventTarget":
                matches = events.get(_token(value), ())
                for target, callable_event in matches:
                    facts.link(owner, target, "invokes", loc, inactive or len(matches) != 1 or not callable_event)
            elif kind == "deviceAddress":
                relation = "read" if action == "variable.wait" else "write"
                end = _endpoint(value)
                facts.link(owner, end, relation, loc,
                           inactive or (key == "outputAddress" and params.get("outputToAddress") is not True))
                algorithm = _object(params.get("write.algorithm"))
                if action == "variable.write" and _token(algorithm.get("type")) in _READ_MODIFY_WRITE:
                    facts.link(owner, end, "read", loc, inactive)
            elif kind == "writeAlgorithm":
                algorithm = _object(value)
                mode = algorithm.get("type")
                settings = _object(algorithm.get("config"))
                if mode == "controlSource":
                    if "source" in settings:
                        _typed_values(facts, owner, settings["source"], loc + ("config", "source"), inactive)
                    else:
                        facts.link(owner, _ref("widget", settings.get("widgetId"), pageId=page), "read",
                                   loc + ("config", "widgetId"), inactive)
                elif mode in ("writeConstant", "writeValue", "setConst", "deviceVariableSource", "systemVariableSource"):
                    _typed_values(facts, owner, settings.get("writeValue"), loc + ("config", "writeValue"), inactive)
            elif kind == "actionSteps":
                _steps(facts, owner, events, params, key, p, True, in_error=in_error)
            elif kind in ("valueSource", "valueCondition", "controlPropertyValue", "controlUpdates", "gridRowFields",
                          "windowArguments", "valueMappings", "resultMappings", "recordExportHeaders", "recordExportRows"):
                _typed_values(facts, owner, value, loc, inactive)
        for target, key, suffix in action_controls(saved):
            if key == "tabControlId" and params.get("tabTargetScope") == "parent":
                continue
            if key == "tabControlId" and action != "page.tabSwitch" and params.get(
                    "openMode", params.get("navigationMode", "tab")) != "tab":
                continue
            relation = "write" if action.startswith("control.") or key == "outputControl" else "uses"
            facts.link(owner, _ref("widget", target[key], pageId=page), relation, p + suffix[1:],
                       inactive or (key == "outputControl" and params.get("outputToControl") is not True))
        destination = _token(params.get("target"))
        if destination and (action == "page.navigate" or (action == "window.open" and user_window)):
            for j, row in _rows(params, "arguments"):
                ref = _ref("widget", row.get("targetControlId"), pageId=destination)
                facts.link(owner, ref, "write", p + ("arguments", j, "targetControlId"), inactive)
        if not in_error and _object(step.get("execution")).get("onError") == "errorBranch":
            error = _object(_object(step.get("branches")).get("error"))
            _steps(facts, owner, events, error, "steps", at + ("branches", "error"), True, in_error=True)


def _page_facts(facts, doc):
    page = facts.node(_ref("page", doc.get("ui_code")), doc, ("ui_code",))
    if not page:
        return
    page_id = page["id"]
    widgets, rows, events = {}, [], {}
    for i, row in _rows(doc, "widgets"):
        widget = _ref("widget", row.get("widgetId"), pageId=page_id)
        kind = _token(row.get("widgetType"))
        at = ("widgets", i)
        if not widget or not kind:
            continue
        facts.node(widget, row, at + ("widgetId",), widgetType=kind)
        widgets[widget["id"]] = widget
        props, loc = _object(row.get("props")), at + ("props",)
        interactions = _object(props.get("interactions"))
        rows.append((widget, kind.casefold(), props, loc, interactions))
        for _, event in _rows(interactions, "events"):
            if event_id := _token(event.get("id")):
                events.setdefault(event_id, []).append((widget, event.get("callable") is True))

    for widget, kind, props, loc, interactions in rows:
        read, write = (_object(props.get(key)) for key in ("readDevice", "writeDevice"))
        if write:
            uses_read = bool(read.get("enabled")) and not write.get("useDiffAddress")
            uses_read = uses_read or _writes_to_read_address(kind, read, write)
            facts.link(widget, _endpoint(read if uses_read else write), "write", loc + ("writeDevice",),
                       not write.get("enabled"))
        for field in ("bitWriteDevice", "multiBitWriteDevice"):
            binding = _object(props.get(field))
            facts.link(widget, _endpoint(binding), "write", loc + (field,), not binding.get("enabled"))
        active_interactions = interactions.get("schemaVersion") in (2, "2") and interactions.get("enabled") is not False
        for j, event in _rows(interactions, "events"):
            _steps(facts, widget, events, event, "steps", loc + ("interactions", "events", j),
                   not active_interactions or event.get("enabled") is False)
        if kind in ("button", "picture") and props.get("target.type") in (None, "", "page", "popup", "tab"):
            click = active_interactions and any(event.get("enabled") is not False and event.get("steps") and
                    _object(event.get("trigger")).get("type") == "click" for _, event in _rows(interactions, "events"))
            facts.link(widget, _ref("page", props.get("target.ref")), "navigate", loc + ("target.ref",), bool(click))
        if kind == "tab":
            for j, tab in _rows(props, "value"):
                facts.link(widget, _ref("page", tab.get("id")), "uses", loc + ("value", j, "id"),
                           tab.get("visible") is False)
        if kind in ("ui_list", "list_view"):
            for field in ("templateUiCode", "titleTemplateUiCode"):
                facts.link(widget, _ref("page", props.get(field)), "uses", loc + (field,))
        if kind in ("grid", "recipe_view"):
            field = "gridRecipeId" if kind == "grid" else "recipeId"
            facts.link(widget, _ref("recipe", props.get(field)), "uses", loc + (field,))
        if kind == "scene3d":
            instances, base = scene_section(props, "instances")
            for index, item in _rows({"instances": instances}, "instances"):
                config = _object(item.get("interactions"))
                inactive = config.get("schemaVersion") not in (2, "2") or config.get("enabled") is False
                for j, event in _rows(config, "events"):
                    _steps(facts, widget, events, event, "steps",
                           loc + base + (index, "interactions", "events", j),
                           inactive or event.get("enabled") is False)
        if kind == "pipe":
            connections = _object(props.get("pipe.connections"))
            for port, connection in connections.items():
                peer = _ref("widget", _object(connection).get("peer_id"), pageId=page_id)
                if _token(port):
                    facts.link(widget, peer, "uses", loc + ("pipe.connections", port, "peer_id"),
                               not _token(_object(connection).get("peer_endpoint")))
            if not connections:
                peer = _ref("widget", props.get("pipe.connection_peer_id"), pageId=page_id)
                ready = _token(props.get("pipe.connection_local_endpoint")) and _token(props.get("pipe.connection_peer_endpoint"))
                facts.link(widget, peer, "uses", loc + ("pipe.connection_peer_id",), not ready)

    for read in _page_reads(doc):
        loc = read["pathComponents"]
        widget = widgets.get(read["controlId"])
        review = "supersededBy" in read or not read["propertyName"]
        end = _endpoint(read["node"])
        if read["sourceKind"] == "runtimeVariable" and loc[0] == "bindings":
            raw = _object(doc["bindings"][loc[1]]).get("variableId")
            end = _recipe(raw.strip()) if isinstance(raw, str) else None
        facts.link(widget, end, "read", loc, review)


def _template_facts(facts, path, doc):
    page = _token(doc.get("pageId"))
    base = _ref("page", doc.get("template"))
    if not page or not base or PurePosixPath(path.replace("\\", "/")).stem.casefold() != page.casefold():
        return
    template = facts.node(_ref("template", page), doc, ("pageId",), projectId=_token(doc.get("projectId")))
    facts.link(_ref("page", page), template, "uses", ("pageId",))
    facts.link(template, base, "uses", ("template",))
    for key in ("sources", "points"):
        for role, point in _object(doc.get(key)).items():
            if _token(role):
                facts.link(template, _ref("point", point), "uses", (key, role))


def extract(path, kind, doc):
    """Return nodes and links; cross-file resolution belongs to the caller."""
    facts = _Facts()
    doc = _object(doc)
    if kind == "manifest":
        _manifest_facts(facts, doc)
    elif kind == "device":
        _device_facts(facts, doc)
    elif kind == "page":
        _page_facts(facts, doc)
    elif kind == "template":
        _template_facts(facts, path, doc)
    elif kind == "simulation" and isinstance(doc.get("simulations"), list):
        simulation = facts.node(_ref("simulation", "simulation"), {}, ())
        for i, row in _rows(doc, "simulations"):
            facts.link(simulation, _endpoint(row), "simulates", ("simulations", i), row.get("enabled") is False)
    return dict(nodes=facts.nodes, links=facts.links)
