"""Materialize shared TUI pages as ordinary editable native pages and paired Lua."""
import base64
import copy
import json
import re

from file_round import _check_lua
from page_history import (_MISSING, _children, _collapse, _digest, _expand, _fingerprints,
                          _inverse, _undo_page)
import hmi_tasks as io
from json_delta import _serialize
from project_bindings import page_reads
from project_references import (_address, _calls, _key, _layout, _objects, _valid_bit_layout,
                                event_invocations, point_access, widget_events)
from widget_round import check_removals


def _merge(shared, local, previous, restore):
    incoming = _fingerprints(shared)
    baseline = {tuple(path):value for path, value in previous.get("base", [])} if previous else incoming
    kept = {tuple(p) for p in previous.get("overrides", [])} if previous else set()
    reset = set()
    for path in restore:
        if not isinstance(path, list) or not path or not all(isinstance(k, str) for k in path):
            raise ValueError("restore requires arrays of literal keys")
        path = tuple(path)
        if path not in incoming and path not in baseline and path not in kept:
            raise ValueError("Unknown inheritance path: " + str(path))
        reset.add(path)
    result_overrides = set()
    used = set()
    # Both editors can independently remove an item before the next sync.
    # Such keys are absent from both inputs but still present in the baseline.
    removed, retained = {}, set()
    for path in baseline.keys() - incoming.keys():
        if path:
            removed.setdefault(path[:-1], []).append(path[-1])

    def local_changes(path, current):
        # A withdrawn widget/series may have just one local field. Compare
        # against its last shared fingerprints, keeping each binding atomic.
        if path in kept:
            yield path
        elif path in baseline and _children(path, current):
            for key in set(current).union(removed.get(path, ())):
                yield from local_changes(path+(key,), current.get(key, _MISSING))
        elif _digest(current) != baseline.get(path):
            yield path

    def choose(path, new, current):
        if path in reset:
            used.add(path)
            return new
        if path in kept:
            result_overrides.add(path)
            return current
        if (new is _MISSING and path in baseline and _children(path, current)
                and path[:2] == ("page", "widgets") and (len(path) == 3 or
                    (len(path) in (5, 6) and path[3] == "props" and path[4] in ("chartBindings", "gridBindings")))):
            changes = set(local_changes(path, current))
            if not changes:
                return _MISSING
            retained.add(path)
            result_overrides.update(changes)
            return current
        if _children(path, new) and _children(path, current) and path in baseline:
            result = {}
            for key in removed.get(path, ()):
                if key not in current:
                    child = path + (key,)
                    (used if child in reset else result_overrides).add(child)
            # Native widgets keep user ordering. New shared widgets follow it.
            for key in dict.fromkeys([*current, *new]):
                value = choose(path+(key,), new.get(key, _MISSING), current.get(key, _MISSING))
                if value is not _MISSING:
                    result[key] = value
            return result
        if _digest(current) == baseline.get(path) or _digest(current) == incoming.get(path):
            return new
        result_overrides.add(path)
        return current

    doc = choose((), shared, local)
    if used != reset:
        raise ValueError("Restore the removed or overridden parent first")
    # Remember removals even while absent in both pages. A future re-add in
    # the template must not silently undo a local deletion.
    for path in kept:
        if not any(path[:len(p)] == p for p in reset) and path not in incoming:
            result_overrides.add(path)
    # Remember only comparison hashes while a customized member is absent.
    # If the ID returns, incoming values still come from the current _bind().
    if retained:
        for path, digest in baseline.items():
            if path[:3] in retained or path[:5] in retained or path[:6] in retained:
                incoming[path] = digest
    state = dict(base=[[list(k), v] for k,v in sorted(incoming.items())],
                 overrides=[list(p) for p in sorted(result_overrides)])
    return doc, state


def _check_instance(current, shared, output, ui_bytes, lua_bytes):
    """Check the materialized instance, including dependencies from either side."""
    def groups(page):
        return {w["widgetId"]: w.get("group_id", 0) for w in page["widgets"]}

    old, incoming, final = map(groups, (current, shared, output))
    # Group numbers are allocated per page. A new group must not join an
    # unrelated manual group. An existing common member anchors a shared
    # group that both editors may legitimately have extended.
    manual, added, common = set(), set(), set()
    for cid, group in final.items():
        if not group:
            continue
        if old.get(cid) != group:
            added.add(group)
        elif incoming.get(cid) != group:
            manual.add(group)
        else:
            common.add(group)
    conflicts = (manual & added) - common
    if conflicts:
        raise ValueError(f"Independent group_id {min(conflicts)} overlaps a new template group")

    # An instance can lose a widget when the source deletes it, or inherit
    # a new action/script which targets an earlier local deletion.
    removed = (old.keys() | incoming.keys()) - final.keys()
    if removed:
        try:
            check_removals(ui_bytes, lua_bytes, removed)
        except ValueError as error:
            raise ValueError(f"{error}; check missing widgets: {', '.join(sorted(removed)[:8])}") from error
    missing = (set(widget_events(current)) | set(widget_events(shared))) - set(widget_events(output))
    if missing:
        # Runtime event.invoke resolves against the calling page, even when
        # a sibling instance has another event with that ID.
        for _, event in event_invocations(output):
            if event in missing:
                raise ValueError("event.invoke refers to missing instance event: " + event)


def _points(devices, read):
    from hmi import device_enable_state_error, effective_device_enabled
    index = {}
    for path in sorted(devices.glob("*.json")):
        device = io.strict_json(read(path))
        warning = None
        if _key(device["deviceId"]) not in ("0", "local_hmi"):
            if device_enable_state_error(device):
                warning = "deviceEnableConflict"
            elif not effective_device_enabled(device):
                warning = "deviceDisabled"
        for point in device.get("points", []):
            key = _key(point["pointId"])
            if not key or key in index:
                raise ValueError("Missing or duplicate point ID: " + key)
            index[key] = dict(point, deviceId=device["deviceId"], deviceWarning=warning)
    return index


def _shadowed_local_read(current, output, overrides):
    """Page bindings load last. Preserving the fallback address alone is insufficient."""
    if not overrides or not output.get("bindings"):
        return
    explicit = {(r["controlId"], r["propertyName"]) for r in page_reads(output)
                if r["pathComponents"][0] == "bindings" and "supersededBy" not in r}
    for row in page_reads(current):
        cid, prop = row["controlId"], row["propertyName"]
        if (cid, prop) not in explicit or "supersededBy" in row or row["pathComponents"][0] == "bindings":
            continue
        path = ["page", "widgets", cid, "props"]
        path += ([row["bindingCollection"], row["bindingId"], "binding"]
                 if "bindingId" in row else ["readDevice"])
        if any(path[:len(override)] == override for override in overrides):
            return cid + "." + prop


def _shared_write_conflict(local, merged, overrides, restore):
    """A shared write follows the active read. Never redirect a local command implicitly."""
    def shared_target(doc, cid):
        props = doc["page"]["widgets"].get(cid, {}).get("props", {})
        read, write = props.get("readDevice") or {}, props.get("writeDevice") or {}
        if write.get("enabled") and not write.get("useDiffAddress") and read.get("enabled"):
            return (_address(read.get("deviceId"), read), _layout(read),
                    tuple(read.get(k) for k in ("pointId", "variableId", "point_id")))

    for path in overrides:
        if (len(path) != 5 or path[:2] != ["page","widgets"] or path[3] != "props"
                or path[4] not in ("readDevice","writeDevice")):
            continue
        if path[:4]+["readDevice"] in restore or path[:4]+["writeDevice"] in restore:
            continue
        cid = path[2]
        old, new = shared_target(local, cid), shared_target(merged, cid)
        if old != new and (new is not None or path[4] == "writeDevice"):
            return cid


def _bind(page, script, sources, mapped, points):
    """Bind each known use to a real point. Unknown sources never fall back to machine one."""
    if not isinstance(mapped, dict):
        raise ValueError("Expected a point ID per purpose")
    missing = sorted(set(sources) - set(mapped))
    unknown = sorted(set(mapped) - set(sources))
    if missing or unknown:
        raise ValueError("Check source purposes, missing: " + ", ".join(missing) + ", unknown: " + ", ".join(unknown))
    by_layout, by_id = {}, {}
    for purpose, point_id in sources.items():
        source = points.get(_key(point_id))
        target = points.get(_key(mapped[purpose]))
        if not source or not target:
            raise ValueError("Unresolved point for " + purpose)
        key = _address(source["deviceId"], source)
        if _key(point_id) in by_id or not all(key):
            raise ValueError("Repeated point ID or incomplete source address: " + purpose)
        if (not _valid_bit_layout(source) or not _valid_bit_layout(target)
                or _layout(source) != _layout(target) or not all(_address(target["deviceId"], target))):
            raise ValueError("Incompatible point layout: " + purpose)
        pair = (purpose, source, target)
        by_layout.setdefault((key, _layout(source)), []).append(pair)
        by_id[_key(point_id)] = pair
    if any(method in ("read", "write", "readByID", "writeByID")
           or (method=="executeAction" and (not args or args[0]=="variable.write"))
           for _, method, args in _calls(script)):
        raise ValueError("Review Lua point access before cloning across devices")

    # Capture typed word aliases before changing any underlying readDevice.
    # An address alone must uniquely identify a point even if the plan only
    # lists one of several aliases. Reuse the normal ID and permission checks.
    if page.get("bindings"):
        resolved = {}
        for row in page_reads(page):
            path, node = row["pathComponents"], row["node"]
            if path[0] != "bindings" or not node or "pointId" in node:
                continue
            key = (_address(node["deviceId"], node), _layout(node))
            if key not in resolved:
                matches = [p for p in points.values() if (_address(p["deviceId"], p), _layout(p)) == key]
                if len(matches) != 1:
                    raise ValueError(("Ambiguous" if matches else "Unmapped") + " page binding: " + str(path))
                resolved[key] = matches[0]["pointId"]
            page["bindings"][path[1]]["variableId"] = resolved[key]

    shared_reads = set()
    for loc, item in _objects(page):
        write = item.get("writeDevice")
        read = item.get("readDevice")
        if (isinstance(write, dict) and write.get("enabled") and not write.get("useDiffAddress")
                and isinstance(read, dict) and read.get("enabled")):
            shared_reads.add(loc+("readDevice",))
        if item.get("enabled") is False and loc[:1] != ("bindings",):
            continue
        ids = [field for field in ("pointId", "variableId", "point_id") if _key(item.get(field))]
        addressed = {"deviceId", "segment", "address"}.issubset(item)
        if not ids and not addressed:
            continue
        key = _address(item.get("deviceId"), item)
        if ids:
            # Resolve all selectors once, before changing either ID or address.
            supplied = {_key(item[field]) for field in ids}
            if len(supplied) != 1:
                raise ValueError("Conflicting point IDs: " + str(loc))
            pair = by_id.get(supplied.pop())
            if not pair:
                raise ValueError("Unmapped point reference: " + str(loc+(ids[0],)))
            purpose, source, target = pair
            if any(k in item and _key(item[k]) != _key(source[k]) for k in ("deviceId", "segment", "address")):
                raise ValueError("Point ID and address disagree: " + purpose)
            if ("segment" in item or "address" in item) and (not addressed or _layout(item) != _layout(source)):
                raise ValueError("Check type/length/bit offset for " + purpose)
        else:
            if key[0] == "0" and key[1] == "lsysvar":
                continue
            matches = by_layout.get((key, _layout(item)), [])
            if len(matches) != 1:
                raise ValueError(("Ambiguous" if matches else "Unmapped") + " address or point layout: " + str(loc))
            purpose, source, target = matches[0]
        direction = "write" if "writeDevice" in loc or "target" in loc else "read" if (
            "readDevice" in loc or "deviceVariable" in loc or loc[:1] == ("bindings",)) else None
        mode = point_access(target)
        if loc in shared_reads and mode != "readWrite":
            raise ValueError("Shared read and write binding needs readWrite: " + purpose)
        required = direction or (point_access(source) if ids else "readWrite")
        if not mode or not required or (mode != "readWrite" and mode != required):
            raise ValueError("Point access mode incompatible with " + purpose)
        for field in ids:
            item[field] = target["pointId"]
        if addressed:
            item.update(deviceId=target["deviceId"], segment=target["segment"], address=target["address"])
        elif "deviceId" in item:
            item["deviceId"] = target["deviceId"]


def _encode(doc):
    return (json.dumps(doc, ensure_ascii=False, indent=2, allow_nan=False)+"\n").encode("utf-8")


def _labels(shared, effective, patterns, mapped, points, overrides):
    """Resolve only declared label slots. Ordinary page strings are user content."""
    independent = {tuple(path) for path in overrides}

    def value(match):
        key = match[1]
        if key == "displayName":
            return effective["page"]["displayName"]
        if key in mapped:
            source = points[_key(mapped[key])]
        else:
            widget_id, _, direction = key.partition(".")
            if direction not in ("readDevice", "writeDevice"):
                raise ValueError("Unknown label slot: " + key)
            widget = effective["page"]["widgets"].get(widget_id, {})
            source = widget.get("props", {}).get(direction, {})
        if source.get("enabled") is False or not source.get("segment") or not _key(source.get("address")):
            raise ValueError("Incomplete label source: " + key)
        return str(source["segment"]) + str(source["address"])

    for widget_id, pattern in patterns.items():
        widget = shared["page"]["widgets"].get(widget_id)
        if not widget or widget["widgetType"] != "label" or not isinstance(pattern, str):
            raise ValueError("Expected label text for " + str(widget_id))
        # A removed label or independently edited text no longer consumes its
        # shared source. Other, still inherited labels must resolve normally.
        target = ("page", "widgets", widget_id, "props", "text")
        if any(target[:n] in independent for n in range(3, len(target)+1)):
            continue
        text = re.sub(r"\{\{([^{}]+)\}\}", value, pattern)
        if "{{" in text or "}}" in text:
            raise ValueError("Invalid label slot: " + widget_id)
        widget.setdefault("props", {})["text"] = text


def _saved_plan(store, name, project_id, manifest, read):
    records = ((path, io.strict_json(read(path))) for path in sorted(store.glob("*.json")))
    return _plan_from_states(records, name, project_id, io.project_key(manifest))


def _plan_from_states(records, name, project_id, project_key):
    plan = dict(projectId=project_id, projectKey=project_key, template=name, instances=[])
    for path, state in records:
        if state.get("template") != name or state.get("projectId") != project_id:
            continue
        if state.get("pageId", "").casefold()+".json" != path.name:
            raise ValueError("Template metadata does not match its instance")
        for field in ("sources", "labels"):
            if field not in state or plan.setdefault(field, state[field]) != state[field]:
                raise ValueError("Instances have different mappings. Inspect and supply a single updated plan")
        plan["instances"].append(dict(pageId=state["pageId"], displayName=state["displayName"],
                                      points=state["points"]))
    if not plan["instances"]:
        raise ValueError("No synchronized instances of this template")
    return plan


def undo_sync(args, validate, *, batch=None, workflow=None):
    root, manifest, pages, devices = io.source_root(args.project)
    receipt = io.regular(args.receipt)
    if receipt.is_relative_to(root):
        raise ValueError("Keep undo files outside the source project")
    record = io.read_json(receipt)
    if record.get("request") and batch is None:
        raise ValueError("Undo this grouped request using --request-dir")
    key = io.project_key(manifest)
    expected_kind = "hmi-file-apply" if workflow is not None else "hmi-template-sync"
    if (record.get("kind") != expected_kind or not record.get("success")
            or record.get("project") != key or not record.get("undoSha256")):
        raise ValueError("Expected this project's sync receipt. For apply use the original --changes-file")
    output = io.output_path(receipt.with_name(receipt.name+".undone.json"), root)
    raw = io.regular(receipt.with_name(receipt.name+".undo.json")).read_bytes()
    if io.sha(raw) != record["undoSha256"]:
        raise ValueError("Undo plan changed since this round")
    plan = io.strict_json(raw)
    project = io.read_json(manifest)
    if plan["project"] != key or plan["projectId"] != project["projectId"]:
        raise ValueError("Wrong project or source location")
    instances = {_key(i["pageId"]) for i in record["instances"]}
    if workflow is not None:
        # The reviewed workflow may include scalar edits to the existing master.
        # Bind every inverse entry, including the private baselines, to its plan.
        family = workflow["templateRound"]
        if (record["template"] != family["template"] or record["instances"] != family["instances"]
                or record["files"] != workflow["files"] or len(plan["files"]) != len(workflow["files"])):
            raise ValueError("Template receipt does not match this workflow")
        for inverse, actual in zip(plan["files"], workflow["files"]):
            original = inverse["original"]
            digest = io.sha(original.encode("utf8")) if original is not None else None
            if (inverse["path"], digest, inverse["after"]) != (actual["path"], actual["before"], actual["after"]):
                raise ValueError("Template inverse differs from the reviewed changes")
    targets, files, conflicts, seen = [], [], [], set()
    for row in reversed(plan["files"]):
        name = row["path"]
        path = io.regular(root / name, exists=False)
        is_meta = path.suffix.lower() == ".json" and path.parent == root/".tn-ai"/"templates"
        if not is_meta:
            path = io.target_path(root, manifest, pages, devices, name, exists=False)
            if path.suffix.lower() not in (".tui", ".lua"):
                raise ValueError("Expected a page or paired Lua")
        master = _key(path.stem) == _key(record["template"])
        allowed = (workflow is not None and path.suffix.lower()==".tui" and row["original"] is not None
                   if master else _key(path.stem) in instances)
        if path in seen or path.relative_to(root).as_posix() != name or not allowed:
            raise ValueError("Unexpected or duplicate undo target")
        seen.add(path)
        current = batch.read(path) if batch is not None else (path.read_bytes() if path.is_file() else None)
        if current is None:
            conflicts.append(dict(path=name, reason="missing_file"))
            continue
        before = io.sha(current)
        old = row["original"].encode("utf-8") if row["original"] is not None else None
        if before != row["after"]:
            if old is None or path.suffix.lower() != ".tui":
                conflicts.append(dict(path=name, reason="subsequent_edit"))
                continue
            try:
                old = _undo_page(old, current, row["snapshot"])
            except ValueError as error:
                conflicts.append(dict(path=name, reason=str(error)))
                continue
        if old is not None and path.suffix.lower() == ".lua":
            _check_lua(path.name, old)
        targets.append((path, current, old, dict(path=name, expectedSha256=before)))
        if not is_meta:
            files.append(dict(path=name, before=before, after=io.sha(old) if old is not None else None))
    result = dict(kind="hmi-template-undo", project=key, template=record["template"], success=not conflicts,
                  files=[] if conflicts else files, conflicts=conflicts)
    if workflow is not None:
        result.update(kind="hmi-file-undo", planHash=record["planHash"])
    if conflicts:
        return result
    if batch is not None:
        return batch.capture(targets,result)
    staged = {path:new for path, _, new, _ in targets}
    removing = any(p.suffix.lower()==".tui" and raw is None for p,raw in staged.items())
    inventory = page_set_snapshot(manifest) if removing else None
    if removing:
        for row in files:
            if row["after"] is None and row["path"] not in inventory:
                raise ValueError("Page path changed since sync: "+row["path"])
    def preflight():
        validate_restoration(manifest,staged,validate)
    def verify_inputs():
        if page_set_snapshot(manifest)!=inventory:
            raise ValueError("Page sources changed during template undo")
    return io.commit_files(root, targets, output, round_result=result, preflight=preflight,
                           verify_inputs=verify_inputs if removing else None, manifest_path=manifest)


def _page_files(directory):
    # Follow native page folders, never linked directories or temporary commit files.
    pending = [directory]
    while pending:
        for path in io.regular(pending.pop(),exists=False).iterdir():
            if path.is_dir():
                pending.append(path)
            elif path.suffix.lower() in (".tui",".lua"):
                yield io.regular(path)


def page_set_snapshot(manifest):
    """Compare before validation and just before publishing a page creation or removal."""
    root,manifest,pages,_ = io.source_root(manifest)
    result = {manifest.name:io.sha(manifest.read_bytes())}
    for path in _page_files(root/pages):
        result[path.relative_to(root).as_posix()] = io.sha(path.read_bytes())
    store = io.regular(root/".tn-ai"/"templates",exists=False)
    if store.exists():
        for path in store.iterdir():
            if path.suffix.lower()==".json":
                result[path.relative_to(root).as_posix()] = io.sha(io.regular(path).read_bytes())
    if len(set(map(str.casefold,result)))!=len(result):
        raise ValueError("Ambiguous page source paths differing only by case")
    return result


def _check_retained_sources(sources,deleted,removed):
    """Check native declarations and scripts outside the ordinary per-page references."""
    _,_,project,pages,_,source = sources
    order = {_key(path.relative_to(pages).as_posix()) for path in deleted if path.suffix.lower()==".tui"}
    settings = project.get("settings")
    entries = settings.get("pageOrder") if isinstance(settings,dict) else None
    if isinstance(entries,list) and any(_key(item).replace("\\","/") in order for item in entries):
        raise ValueError("Review dependent settings.pageOrder before undo")
    for row in (project.get("security") or {}).get("permissions",[]):
        if _key(row.get("pageId")) in removed:
            raise ValueError("Review dependent security.permissions before undo: "+row["pageId"])

    def check_script(text,where):
        for line,method,values in _calls(text):
            if method=="openDialog":
                target = values[0] if values else None
            elif method=="executeAction" and (not values or values[0]=="page.navigate"):
                target = values[1] if values else None
            else:
                continue
            if not isinstance(target,str) or not target or _key(target) in removed:
                raise ValueError(f"Review dependent Lua navigation before undo: {where}:{line}")

    for path in _page_files(pages):
        if path in deleted:
            continue
        if path.suffix.lower()==".lua":
            # The compiler treats unpaired scripts as common modules. Never
            # turn a user's new page script into one by removing only its TUI.
            if path.with_suffix(".tui") in deleted:
                raise ValueError("Review surviving paired script before undo: "+path.name)
            if not path.with_suffix(".tui").exists():
                file,raw = source(path)
                check_script(raw.decode("utf-8-sig"),file["path"])
            continue
        file,page = source(path)
        lifecycle = page.get("lifecycle")
        if isinstance(lifecycle,dict):
            for key in ("initScriptBase64","closeScriptBase64","userTimerScriptBase64"):
                if lifecycle.get(key):
                    text = base64.b64decode(lifecycle[key].strip(),validate=True).decode("utf-8-sig")
                    check_script(text,file["path"]+"/"+key)
        for _,node in _objects(page):
            if node.get("actionType")=="script.execute" and isinstance(node.get("parameters"),dict):
                code = node["parameters"].get("code")
                if isinstance(code,str):
                    check_script(code,file["path"]+"/script.execute")


def validate_restoration(manifest,staged,validate,*,relocated=()):
    checked = validate(manifest, staged=staged)
    if not checked["success"]:
        raise ValueError("Undo validation failed: " + " | ".join(checked["errors"][:5]))
    # Also protect references from other template families and Lua calls
    # that the portable JSON validator cannot resolve.
    deleted = {p for p,v in staged.items() if v is None}
    removed = {_key(p.stem) for p in deleted if p.suffix.lower() == ".tui"}
    # Moving a page preserves ID-based navigation. If the request also
    # created it, undo still removes the ID and must check every reference.
    for p, data in staged.items():
        if (data is not None and p.suffix == ".tui" and p.stem in relocated
                and io.strict_json(data).get("ui_code") == p.stem):
            removed.discard(_key(p.stem))
    if removed:
        from functools import cache
        from hmi import project_sources
        from project_references import references
        from types import SimpleNamespace
        sources = project_sources(manifest,staged=staged)
        # All removed pages share one final view. Avoid loading and parsing the
        # same source again for each page and for each references result window.
        sources = (*sources[:-1],cache(sources[-1]))
        _check_retained_sources(sources,deleted,removed)
        for page in removed:
            query = SimpleNamespace(page=page, widget=None, point=None, device=None, offset=0, limit=100)
            while True:
                links = references(sources, query)
                for link in links["matches"]:
                    if manifest.parent/link["path"] in deleted:
                        continue
                    raise ValueError("Review dependent page reference before undo: " + link["path"])
                query.offset = links["nextOffset"]
                if query.offset is None:
                    break
    return checked


def stage_sync(manifest, plan, *, master_bytes=None):
    """Preview a native plan and return its instance writes and inheritance baselines.

    The caller validates the complete staged project and guards its inputs when
    committing. An optional candidate master is used only as the shared source.
    """
    source = io.source_root(manifest)
    store = io.regular(source[0]/".tn-ai"/"templates", exists=False)
    result, targets, _ = _stage_sync(source, store, plan, lambda path: io.regular(path).read_bytes(),
                                     master_bytes=master_bytes)
    return result, targets


def _stage_sync(source, store, plan, read, *, master_bytes=None):
    root, manifest, pages, devices = source
    project = io.strict_json(read(manifest))
    if not project.get("projectId") or project["projectId"] != plan.get("projectId") or plan.get("projectKey") != io.project_key(manifest):
        raise ValueError("Wrong template project or location")
    if not isinstance(plan.get("instances"), list) or not 1 <= len(plan["instances"]) <= 64:
        raise ValueError("Specify 1..64 instances")
    directory = root / pages
    inventory = {}
    for path in directory.rglob("*.tui"):
        if _key(path.stem) in inventory:
            raise ValueError("Ambiguous page ID")
        inventory[_key(path.stem)] = path
    master = inventory.get(_key(plan["template"]))
    if not master:
        raise ValueError("Unknown template page")
    baseline_master = read(master)
    raw_master = baseline_master if master_bytes is None else master_bytes
    template = io.strict_json(raw_master)
    if template["ui_code"] != master.stem:
        raise ValueError("Template ID does not match source")
    lua_path = master.with_suffix(".lua")
    lua_bytes = read(lua_path) if lua_path.exists() else b""
    lua = lua_bytes.decode("utf-8-sig")
    sources = plan.get("sources", {})
    if not isinstance(sources, dict) or any(not name.strip() or name == "displayName" or "." in name for name in sources):
        raise ValueError("Expected named source purposes without dots or reserved displayName")
    points = _points(root/devices, read) if sources else {}
    patterns = plan.get("labels", {})
    if not isinstance(patterns, dict):
        raise ValueError("Expected a label pattern per widget ID")
    version = _digest([io.sha(raw_master), io.sha(lua_bytes), sources, patterns])
    targets, instances, pending, device_warnings = [], [], [], []
    seen = {_key(master.stem)}
    for spec in plan["instances"]:
        page_id = spec["pageId"]
        if not isinstance(page_id, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", page_id) or _key(page_id) in seen:
            raise ValueError("Invalid or repeated instance ID")
        seen.add(_key(page_id))
        ui = inventory.get(_key(page_id), directory/(page_id+".tui"))
        script = ui.with_suffix(".lua")
        state_path = store / (_key(page_id)+".json")
        old_state = read(state_path) if state_path.exists() else None
        previous = io.strict_json(old_state) if old_state is not None else None
        if previous and (previous.get("template") != master.stem or previous.get("pageId") != page_id
                         or previous.get("projectId") != project["projectId"]):
            raise ValueError("Instance already belongs to a different template or project")
        present = ui.exists()
        if not present and (previous or script.exists() or spec.get("create") is not True):
            raise ValueError("Missing instance or orphaned script: " + page_id)
        if present and not previous and spec.get("adopt") is not True:
            raise ValueError("Existing page requires explicit adopt: " + page_id)
        old_ui = read(ui) if present else None
        old_lua = read(script) if script.exists() else None
        common = copy.deepcopy(template)
        common["ui_code"] = page_id
        common["displayName"] = spec.get("displayName", page_id)
        if not isinstance(common["displayName"], str) or not common["displayName"].strip():
            raise ValueError("Invalid instance displayName")
        if present and not previous:
            # An explicitly adopted copy can still contain all the original
            # machine addresses. Only differences from the source are local.
            # Adopt relative to the original master, before any inline edits.
            original = _expand(dict(io.strict_json(baseline_master), ui_code=page_id), lua)
            previous = dict(base=[[list(k),v] for k,v in _fingerprints(original).items()])
        try:
            _bind(common, lua, sources, spec.get("points", {}), points)
        except ValueError as error:
            pending.append(dict(pageId=page_id, reason=str(error)))
            continue
        shared = _expand(common, lua)
        if present:
            current = io.strict_json(old_ui)
            if current["ui_code"] != page_id:
                raise ValueError("Page ID mismatch: " + page_id)
            local = _expand(current, (old_lua or b"").decode("utf-8-sig"))
        else:
            local = copy.deepcopy(shared)
        restore = spec.get("restore", [])
        if patterns:
            # Resolve labels against the final binding, including a local override.
            effective, provisional = _merge(shared, local, previous, restore)
            try:
                _labels(shared, effective, patterns, spec.get("points", {}), points, provisional["overrides"])
            except ValueError as error:
                pending.append(dict(pageId=page_id, reason=str(error)))
                continue
            if not present:
                local = shared
        merged, state = _merge(shared, local, previous, restore)
        conflict = _shared_write_conflict(local, merged, state["overrides"], restore)
        if conflict:
            pending.append(dict(pageId=page_id, reason="Review local shared write target: " + conflict))
            continue
        output = _collapse(merged["page"])
        conflict = present and _shadowed_local_read(current, output, state["overrides"])
        if conflict:
            pending.append(dict(pageId=page_id, reason="Page binding would override local read: " + conflict))
            continue
        for purpose, point_id in spec.get("points", {}).items():
            point = points[_key(point_id)]
            if point["deviceWarning"]:
                device_warnings.append(dict(pageId=page_id, purpose=purpose, pointId=point_id,
                                            deviceId=point["deviceId"], reason=point["deviceWarning"]))
        state.update(template=master.stem, pageId=page_id, projectId=project["projectId"], version=version,
                     sources=sources, points=spec.get("points", {}), labels=patterns,
                     displayName=common["displayName"])
        if present and _digest(output) == _digest(current):
            new_ui = old_ui
        else:
            new_ui = _serialize(output, old_ui.decode("utf-8-sig"), old_ui.startswith(b"\xef\xbb\xbf")) if present else _encode(output)
        new_lua = merged["lua"].encode("utf-8-sig" if (old_lua if old_lua is not None else lua_bytes).startswith(b"\xef\xbb\xbf") else "utf-8")
        if present and (old_ui != new_ui or old_lua != new_lua):
            try:
                _check_instance(current, common, output, new_ui, new_lua)
            except ValueError as error:
                pending.append(dict(pageId=page_id, reason=str(error)))
                continue
        state["snapshot"] = dict(pagePath=ui.relative_to(directory).as_posix(),
                                 pageSha256=io.sha(new_ui), luaSha256=io.sha(new_lua))
        report = dict(pageId=page_id, overrides=state["overrides"], created=not present,
                      changed=old_ui != new_ui or old_lua != new_lua)
        if old_lua != new_lua:
            report["luaSyntax"] = _check_lua(script.name, new_lua)
        for path, old, new in ((script,old_lua,new_lua), (ui,old_ui,new_ui), (state_path,old_state,_encode(state))):
            if old != new:
                targets.append((path, old, new, dict(path=path.relative_to(root).as_posix(),
                    expectedSha256=io.sha(old) if old is not None else None)))
        instances.append(report)

    if sum(len(t[1] or b"")+len(t[2]) for t in targets) > 32*1024*1024:
        raise ValueError("Split template updates into smaller batches")
    files = [dict(path=e["path"], before=e["expectedSha256"], after=io.sha(new))
             for path, old, new, e in targets if path.suffix.lower() in (".tui", ".lua")]
    baselines = [path.stem for path, *_ in targets if path.parent == store]
    result = dict(success=bool(instances), kind="hmi-template-sync", template=master.stem, version=version,
                  baselineUpdates=baselines, mappingScope="submittedPlan",
                  requestedPageIds=[spec["pageId"] for spec in plan["instances"]],
                  allRequestedResolved=not pending, deviceWarnings=device_warnings,
                  instances=instances, pending=pending, files=files, previewOnly=True)
    if pending:
        result["retryWith"] = "--changes-file"
    return result, targets, lua_path


def sync(args, validate):
    checkpoint = getattr(args, "checkpoint", False)
    if checkpoint and args.changes_file is not None:
        raise ValueError("Use --checkpoint with --template and existing instance mappings")
    source = io.source_root(args.project)
    root, manifest, _, _ = source
    store = io.regular(root/".tn-ai"/"templates", exists=False)
    inputs = {}

    def read(path):
        if path not in inputs:
            inputs[path] = io.regular(path).read_bytes()
        return inputs[path]

    project = io.strict_json(read(manifest))
    if args.changes_file is None:
        plan = _saved_plan(store, args.template, project["projectId"], manifest, read)
    else:
        plan_path = io.regular(args.changes_file)
        if plan_path.is_relative_to(root):
            raise ValueError("Keep template plans outside the project")
        plan = io.strict_json(read(plan_path))
    result, targets, lua_path = _stage_sync(source, store, plan, read)
    result["previewOnly"] = args.dry_run
    if args.changes_file is None:
        result.update(mappingScope="savedInstances", allRequestedResolved=None,
                      scopeNotice="Only saved instances were checked. Retry unsaved instances with the original --changes-file plan.")

    def preflight():
        staged = {path:new for path, _, new, _ in targets}
        result = validate(manifest, staged=staged)
        if not result["success"]:
            raise ValueError("Template validation failed: " + " | ".join(result["errors"][:5]))
        if lua_path not in inputs and lua_path.exists():
            raise ValueError("Template script was added during preparation")
        for path, data in inputs.items():
            if io.regular(path).read_bytes() != data:
                raise ValueError("Source changed during template preparation: " + path.name)
    if checkpoint and (result["files"] or result["pending"]):
        # The caller only authorized recording an already materialized change.
        # Never propagate an outstanding template change as a side effect.
        return dict(result, success=False, written=False, previewOnly=True,
                    reason="Check the proposed source changes or pending instances before synchronizing")
    if not targets or args.dry_run:
        preflight()
        return result
    if not args.receipt:
        raise ValueError("Specify --receipt for template changes")
    receipt = io.output_path(args.receipt, root)
    if receipt.is_relative_to(root):
        raise ValueError("Keep template receipts and local undo data outside the source project")
    inverse = _inverse(targets, io.project_key(manifest), project["projectId"])
    result.update(project=io.project_key(manifest), undoSha256=io.sha(inverse))
    if getattr(args,"journal",None):
        from datetime import datetime, timezone
        result.update(request=args.journal.tag(),utc=datetime.now(timezone.utc).isoformat())
    def prepare_commit():
        if getattr(args,"journal",None):
            args.journal.verify()
        preflight()
        # A busy project or invalid plan must not leave a misleading undo
        # snapshot or prevent a subsequent clean retry with the same receipt.
        store.mkdir(parents=True, exist_ok=True)
    return io.commit_files(root, targets, receipt, round_result=result, preflight=prepare_commit, undo_data=inverse, manifest_path=manifest)
