"""Bounded object impact from the catalog's saved-source dependency graph."""

from collections import Counter, defaultdict, deque
from pathlib import PurePosixPath

from hmi_tasks import TaskError
from project_focus import _address, _identity, _ref
from project_integrity import _device, _page_reads
from project_references import _layout, point_access
from template_inspect import _instance


_MAX_DEPTH = 3
_SAMPLE = 12
_DEPENDENTS = {"read", "uses", "targets", "declares"}
_BRIDGES = {"widget", "recipe", "template", "permission"}
_DOMAINS = {"alarm": "alarms", "history": "history", "pid": "pidLoops", "recipe": "recipes",
            "template": "templates", "simulation": "simulation", "device": "devices",
            "role": "security", "permission": "security"}
_STATUSES = ("confirmed", "review", "unknown")
_LUA_GENERAL = {"luaEncoding", "luaSyntaxReview", "luaHostReview", "luaDynamicAction"}


def _domain(snapshot, edge):
    parts = edge.get("pathComponents", ())
    if "line" in edge:
        return "lifecycle" if parts else "lua"
    if "interactions" in parts:
        return "actions"
    for field in ("chartBindings", "gridBindings"):
        if field in parts:
            return field
    if parts[:1] == ["bindings"]:
        row = _located(snapshot.documents[snapshot.root / edge["path"]], parts[:2])
        prop = row.get("propertyName") if isinstance(row, dict) else None
        if isinstance(prop, str):
            for kind in ("chart", "grid"):
                if prop.startswith(kind + ".binding."):
                    return kind + "Bindings"
    for ref in (edge["source"], edge["target"]):
        if ref["kind"] in _DOMAINS:
            return _DOMAINS[ref["kind"]]
    if edge["relation"] == "navigate":
        return "navigation"
    if edge["relation"] in ("read", "write"):
        return "bindings"
    return "controls" if edge["source"]["kind"] == "widget" else "pages"


def _anchor(edge):
    return {key: edge[key] for key in ("relation", "path", "pathComponents", "line") if key in edge}


def _known(graph, ref):
    nodes = graph.lookup.get(_identity(ref), ())
    if len(nodes) != 1:
        return False
    key = _identity(nodes[0])
    owner_kind = {"widget": "page", "point": "device"}.get(ref["kind"])
    if owner_kind == "device" and key[1] == "0":
        return sum(len(graph.lookup.get(("device", "", alias), ())) for alias in ("0", "local_hmi")) == 1
    return not owner_kind or len(graph.lookup.get((owner_kind, "", key[1]), ())) == 1


def _review_reason(graph, edge):
    if edge.get("resolution"):
        return edge["resolution"]
    if edge.get("review"):
        return "candidateReference"
    for ref in (edge["source"], edge["target"]):
        if ref["kind"] == "address":
            return "unconfiguredAddress"
        if not _known(graph, ref):
            return "ambiguousScope"
    return None


def _located(document, parts):
    for part in parts:
        if isinstance(document, dict) and part in document:
            document = document[part]
        elif isinstance(document, list) and isinstance(part, int) and 0 <= part < len(document):
            document = document[part]
        else:
            return None
    return document


def _read_at(snapshot, cache, path, parts):
    if path not in cache:
        cache[path] = {tuple(row["pathComponents"]): row
                       for row in _page_reads(snapshot.documents[snapshot.root/path])}
    return cache[path].get(tuple(parts), {})


def _point_review(snapshot, graph, edge, page_reads):
    """Qualify a resolved endpoint using its saved address, layout and access evidence."""
    via, ref = edge.get("viaAddress"), edge["target"]
    if ref["kind"] != "point":
        return None
    point = graph.lookup[_identity(ref)][0]
    actual = _located(snapshot.documents[snapshot.root / point["path"]], point["pathComponents"][:-1])
    if edge["relation"] == "write" and point_access(actual) == "read":
        return "pointAccess"
    if "line" in edge:
        return None
    path, parts = edge["path"], tuple(edge["pathComponents"])
    document = snapshot.documents[snapshot.root / path]
    if parts[-1:] == ("startAddress",):
        return "continuousRecipeRange"
    if edge["relation"] == "read" and PurePosixPath(path).suffix.casefold() == ".tui":
        raw = _read_at(snapshot, page_reads, path, parts).get("node")
    else:
        raw = None
    if raw is None:
        raw = _located(document, parts)
    if not isinstance(raw, dict):
        return None
    if via is None:
        if any(raw.get(field) is not None for field in ("pointId", "point_id", "variableId")):
            expected = dict(actual, deviceId=ref.get("deviceId"))
            stated = dict(expected, **raw)
            if _address(stated) != _address(expected):
                return "pointAddressConflict"
        return None
    if not (raw.get("type") or raw.get("dataType")):
        return None
    if _address(dict(raw, deviceId=raw.get("deviceId", via["deviceId"]))) != _address(via):
        # A write binding can use the read binding's address and retain an unused address.
        return None
    if any(not isinstance(node.get("fields", {}), dict) for node in (raw, actual)):
        return "addressLayout"
    return "addressLayout" if _layout(raw) != _layout(actual) else None


def _visible_ref(graph, ref):
    # Show catalog identities only. A dangling Lua literal can contain private data.
    return _ref(ref) if _known(graph, ref) else dict(kind=ref["kind"])


def _next_bridges(edge, current):
    """Continue through a dependency, without exploring siblings or unrelated outputs."""
    source, target = map(_identity, (edge["source"], edge["target"]))
    relation = edge["relation"]
    if current == target and source[0] in _BRIDGES and relation != "navigate":
        yield source, "in"
        if source[0] == "template":
            yield source, "templatePages"
    if current == source and relation in _DEPENDENTS:
        if target[0] in {"recipe", "permission"}:
            yield target, "out"
        elif target[0] == "template":
            yield target, "templatePages"
    if current == source and relation == "write" and target[0] == "point":
        yield target, "readers"


def _follow(edge, key, direction):
    if direction == "in":
        return edge["relation"] in _DEPENDENTS and _identity(edge["target"]) == key
    if direction == "readers":
        return edge["relation"] == "read" and _identity(edge["target"]) == key
    if direction == "templatePages":
        return edge["target"]["kind"] == "page" and _identity(edge["source"]) == key
    return _identity(edge["source"]) == key


def _walk(graph, keys, reasons):
    """Yield saved edge indexes and their shortest semantic route from these seeds."""
    queue = deque((key, "both", ()) for key in keys)
    seen, emitted = set(), set()
    while queue:
        key, direction, path = queue.popleft()
        state = key, direction
        if state in seen:
            continue
        seen.add(state)
        for index in graph.neighbors.get(key, ()):
            edge = graph.edges[index]
            if index in path or (direction != "both" and not _follow(edge, key, direction)):
                continue
            if index not in emitted:
                emitted.add(index)
                yield index, path
            if len(path) + 1 < _MAX_DEPTH and reasons[index] is None:
                trail = (*path, index)
                queue.extend((next_key, mode, trail) for next_key, mode in _next_bridges(edge, key))


def _add_edge(matches, edge_index, target_index, chain):
    match = matches.setdefault(edge_index, {})
    old = match.get(target_index)
    if old is None or (len(chain), chain) < (len(old), old):
        match[target_index] = chain


def _page_for_path(graph):
    pages = {}
    for node in graph.nodes:
        if node["kind"] in ("page", "script") and _known(graph, node):
            pages[node["path"]] = node["id"]
    return pages


def _possible_lua_target(row, path, owner, target):
    kind, code = target["target"]["kind"], row["code"]
    if kind == "script":
        return path == target["path"]
    if kind in ("device", "point"):
        return code in _LUA_GENERAL or code in {"luaDynamicPoint", "luaDynamicAddress", "luaUnpairedScript"}
    page = target["target"].get("pageId", target["target"]["id"])
    if kind == "page":
        return owner == page or code in _LUA_GENERAL or code == "luaDynamicPage"
    if kind == "widget":
        return owner == page and (code in _LUA_GENERAL or code == "luaDynamicWidget")
    return False


def _unknowns(graph, selected, pages):
    for row in graph.reviews:
        code, path = row["code"], row["path"]
        if not code.startswith("lua"):
            continue
        indexes = [i for i, target in enumerate(selected)
                   if _possible_lua_target(row, path, pages.get(path), target)]
        if not indexes:
            continue
        item = dict(status="unknown", scope="unknown", relation="unknown", path=path, code=code,
                    occurrences=row["count"], targetIndexes=indexes)
        parts = row.get("pathComponents")
        item["domain"] = "lifecycle" if parts else "lua"
        if parts:
            item["pathComponents"] = parts
        if row.get("lines"):
            item["lines"] = row["lines"]
        if code in _LUA_GENERAL or code in {"luaDynamicPoint", "luaDynamicAddress", "luaUnpairedScript"}:
            item["writeRisk"] = "unknown"
        yield item, {pages[path]} if path in pages else set()


def _widget_templates(snapshot, graph, selected):
    """Project page inheritance onto the selected widget ID only."""
    rows = {}
    for i, row in enumerate(selected):
        target = row["target"]
        if target["kind"] != "widget":
            continue
        page, widget = target["pageId"], target["id"]
        page_key = _identity(dict(kind="page", id=page))
        for index in graph.neighbors.get(page_key, ()):
            edge = graph.edges[index]
            if edge["source"]["kind"] == "template" and edge["target"]["kind"] == "page":
                template, source_page = edge["source"], page
            elif edge["source"]["kind"] == "page" and edge["target"]["kind"] == "template":
                template, source_page = edge["target"], None
            else:
                continue
            path, local_page = edge["path"], template["id"]
            key = path, widget
            if key in rows:
                indexes = rows[key][0]["targetIndexes"]
                if indexes[-1] != i:
                    indexes.append(i)
                continue
            record_path = snapshot.root / path
            record = snapshot.documents[record_path]
            project_id = snapshot.documents[snapshot.manifest].get("projectId")
            state = _instance(snapshot, record_path, record, local_page, snapshot.inventory[2], project_id, widget)
            source_page = state.get("templatePageId", source_page)
            instance = dict(kind="widget", id=widget, pageId=local_page)
            source = dict(kind="widget", id=widget, pageId=source_page)
            inherited = (state["widgetStatus"] == "inherited" and _known(graph, instance) and _known(graph, source))
            item = dict(domain="templates", relation="inherits", status="confirmed" if inherited else "review",
                        scope="indirect", path=path, pathComponents=["template"], targetIndexes=[i],
                        source=_visible_ref(graph, instance), target=_visible_ref(graph, source),
                        via=[_anchor(edge)], instanceStatus=state["status"], widgetStatus=state["widgetStatus"],
                        savedOverrideCount=state["savedOverrideCount"])
            if state["warnings"]:
                item["warnings"] = state["warnings"]
            rows[key] = item, {identifier for identifier in (source_page, local_page) if identifier}
    return rows.values()


def _item(snapshot, graph, index, matches, reason, pages, page_reads):
    edge = graph.edges[index]
    best = min(matches.values(), key=lambda route: (len(route), route))
    item = dict(_anchor(edge), source=_visible_ref(graph, edge["source"]),
                target=_visible_ref(graph, edge["target"]), domain=_domain(snapshot, edge),
                scope="indirect" if best else "direct", status="review" if reason else "confirmed",
                targetIndexes=sorted(matches))
    if edge["relation"] == "read" and "line" not in edge and edge["path"].lower().endswith(".tui"):
        read = _read_at(snapshot, page_reads, edge["path"], edge.get("pathComponents", ()))
        if "sceneTarget" in read:
            item.update(domain="scene3d", sceneTarget=read["sceneTarget"], propertyName=read["propertyName"])
    if best:
        item["via"] = [_anchor(graph.edges[i]) for i in best]
    else:
        direct = sorted(i for i, trace in matches.items() if not trace)
        if direct != item["targetIndexes"]:
            item["directTargetIndexes"] = direct
    if reason:
        item["code"] = reason
    if edge["relation"] == "write":
        item["writeRisk"] = item["status"]
        item["writeKind"] = "control" if edge["target"]["kind"] == "widget" else "data"
    involved = {pages[item["path"]]} if item["path"] in pages else set()
    for ref in (item["source"], item["target"]):
        if ref["kind"] in ("page", "template") and "id" in ref:
            involved.add(ref["id"])
        if ref.get("pageId"):
            involved.add(ref["pageId"])
    return item, involved


def summarize(snapshot, catalog, targets, *, offset=0, limit=12) -> dict:
    """Report direct/indirect saved dependencies and separately located evidence gaps."""
    if not isinstance(targets, list) or not 1 <= len(targets) <= 16:
        raise TaskError("invalid_targets", "Specify 1 to 16 exact object targets")
    if type(offset) is not int or type(limit) is not int or offset < 0 or not 1 <= limit <= 32:
        raise TaskError("invalid_page", "Specify a nonnegative offset and a limit from 1 to 32")
    selected = []
    for index, target in enumerate(targets):
        try:
            selected.append(catalog.resolve(target))
        except TaskError as exc:
            raise TaskError(exc.code, str(exc), targetIndex=index) from exc

    graph = catalog.graph
    pages = _page_for_path(graph)
    reasons, scripts, addresses, page_reads = [], defaultdict(list), defaultdict(list), {}
    for index, edge in enumerate(graph.edges):
        reasons.append(_review_reason(graph, edge) or _point_review(snapshot, graph, edge, page_reads))
        if PurePosixPath(edge["path"]).suffix.casefold() == ".lua":
            scripts[edge["path"]].append(index)
        addr = edge.get("viaAddress", edge["target"])
        if addr["kind"] == "address":
            addresses[_address(addr)[0]].append(index)

    matches = {}
    for i, row in enumerate(selected):
        target, path = row["target"], row["path"]
        kind, key = target["kind"], _identity(target)
        if kind == "script":
            for index in scripts[path]:
                _add_edge(matches, index, i, ())
            continue
        keys = [key]
        if kind in ("device", "page"):
            parent_key = ("device", "", _device(target["id"])) if kind == "device" else key
            keys.extend(_identity(node) for node in graph.members.get(parent_key, ()) if node["path"] == path)
        for index, chain in _walk(graph, keys, reasons):
            _add_edge(matches, index, i, chain)
        if kind == "device":
            for index in addresses[_device(target["id"])]:
                _add_edge(matches, index, i, ())

    rows = [_item(snapshot, graph, index, routes, reasons[index], pages, page_reads) for index, routes in matches.items()]
    rows.extend(_unknowns(graph, selected, pages))
    rows.extend(_widget_templates(snapshot, graph, selected))
    rows.sort(key=lambda pair: ("writeRisk" not in pair[0], _STATUSES.index(pair[0]["status"]),
                                pair[0]["scope"], pair[0]["path"], pair[0].get("line", 0)))
    items = [item for item, _ in rows]
    files = sorted({item["path"] for item in items})
    page_ids = sorted({page for _, involved in rows for page in involved} & set(pages.values()))
    end = offset + limit
    by_status = Counter(item["status"] for item in items)
    write_risk = Counter(item["writeRisk"] for item in items if "writeRisk" in item)
    return dict(targets=[dict(target=row["target"], path=row["path"], pathComponents=row["base"])
                         for row in selected],
                items=items[offset:end], total=len(items), offset=offset, limit=limit, maxDepth=_MAX_DEPTH,
                nextOffset=end if end < len(items) else None,
                byDomain=dict(Counter(item["domain"] for item in items)),
                byRelation=dict(Counter(item["relation"] for item in items)),
                byStatus={status: by_status[status] for status in _STATUSES},
                byScope=dict(Counter(item["scope"] for item in items)),
                writeRisk={status: write_risk[status] for status in _STATUSES},
                affectedPages=len(page_ids), pageIds=page_ids[:_SAMPLE], morePages=len(page_ids) > _SAMPLE,
                affectedFiles=len(files), files=files[:_SAMPLE], moreFiles=len(files) > _SAMPLE)
