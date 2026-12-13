"""Project objects for file-mode agents. Resolve selectors against one immutable revision."""
from collections import Counter
from pathlib import PurePosixPath

import hmi_tasks as io
from object_catalog import Catalog, _KINDS
from object_fields import describe
from project_changes import Snapshot
from project_focus import _identity, _ref


def _blocked(code):
    return dict(success=False, written=False, code=code)


def _object(snapshot, row):
    obj = snapshot.documents[snapshot.root/row["path"]]
    for part in row["base"]:
        obj = obj[part]
    return obj


def _matches(snapshot, row, args):
    target = row["target"]
    kind, key = target["kind"], target["id"]
    if args.kind and args.kind != kind:
        return False
    if args.page is not None and args.page != (key if kind in ("page","script") else target.get("pageId")):
        return False
    if args.device is not None and args.device != (key if kind=="device" else target.get("deviceId")):
        return False
    if args.search is not None:
        word = args.search.strip().casefold()
        if any(word in value.casefold() for value in (key, row["name"], kind)):
            return True
        if kind != "widget":
            return False
        # Search the same bounded, allowlisted caption that the detail view can show.
        text = describe(kind, _object(snapshot,row)).get("text")
        return bool(text and word in text["value"].casefold())
    return True


def _summary(row):
    return {key:row[key] for key in ("target","name","path")}


def _links(graph, target, path):
    # Direct relationships only. Never expand a whole device for one point.
    if target["kind"] == "script":
        rows = (e for e in graph.edges if e["path"] == path)
    else:
        rows = (graph.edges[i] for i in graph.neighbors.get(_identity(target), ()))
    total, sample = 0, []
    for edge in rows:
        total += 1
        if len(sample) < 8:
            sample.append(dict(source=_ref(edge["source"]), target=_ref(edge["target"]),
                               relation=edge["relation"], review=bool(edge.get("review") or
                                   edge["target"].get("kind")=="address")))
    return dict(total=total, sample=sample)


def _detail(snapshot, catalog, target):
    row = catalog.resolve(target)
    key, path = row["target"], row["path"]
    obj = _object(snapshot,row)
    fields = describe(key["kind"], obj) if isinstance(obj,dict) else {}
    # Keep positional JSON paths internal to the compiler.
    public = {k:{name:v[name] for name in ("type","writable","value","truncated") if name in v}
              for k,v in fields.items()}
    result = dict(_summary(row), fields=public, writable=[k for k,v in public.items() if v["writable"]],
                  links=_links(catalog.graph,key,path))
    if key["kind"] in ("page","widget","template"):
        from template_inspect import describe_inheritance
        inheritance = describe_inheritance(snapshot, key)
        if inheritance is not None:
            result["inheritance"] = inheritance
    if key["kind"]=="page":
        script = PurePosixPath(path).with_suffix(".lua").as_posix()
        if snapshot.root/script in snapshot.documents:
            result["script"] = script
    return result


def query(args):
    try:
        if args.kind is not None and args.kind not in _KINDS:
            return dict(_blocked("unknown_kind"), supported=sorted(_KINDS))
        if args.page is not None and args.device is not None:
            return _blocked("mixed_selectors")
        if not (1 <= args.limit <= 32 and args.offset >= 0):
            return _blocked("invalid_page")
        if args.search is not None and not 1 <= len(args.search.strip()) <= 128:
            return _blocked("invalid_search")
        if args.offset and not args.revision:
            return _blocked("revision_required")
        impact = getattr(args, "impact", False)
        if impact and args.id is None and args.targets_file is None:
            return _blocked("impact_requires_targets")
        targets = None
        if args.targets_file is not None:
            if any(x is not None for x in (args.kind,args.page,args.device,args.id,args.search)) or (args.offset and not impact):
                return _blocked("mixed_selectors")
            targets = io.read_json(args.targets_file)
            if not isinstance(targets,list) or not 1 <= len(targets) <= 16:
                return _blocked("invalid_targets")
        elif args.id is not None:
            if not args.kind or args.search is not None or (args.offset and not impact):
                return _blocked("invalid_selector")
            target = dict(kind=args.kind,id=args.id)
            if args.page is not None:
                target["pageId"] = args.page
            if args.device is not None:
                target["deviceId"] = args.device
            targets = [target]
        snap = Snapshot(args.project)
        if args.revision is not None and args.revision != snap.revision:
            return _blocked("stale_workspace")
        catalog = Catalog(snap)
        from object_structure import STRUCTURE_OPS
        from object_device import DEVICE_OPS
        result = dict(success=True, revision=snap.revision, written=False,
                      operations=dict(structure=sorted(STRUCTURE_OPS), binding=["bindRead"], relinkRound=["points.relink"],
                                      templateRound=["template.sync"], templateGuide="references/project/shared-page-templates.md",
                                      deviceRound=sorted(DEVICE_OPS), guide="references/project/objects.md"),
                      counts=dict(Counter(r["target"]["kind"] for r in catalog.rows)))
        if impact:
            from object_impact import summarize
            try:
                result.update(targets=targets, impact=summarize(snap, catalog, targets, offset=args.offset, limit=args.limit))
            except io.TaskError as exc:
                return dict(_blocked(exc.code), targetIndex=exc.details.get("targetIndex"))
        elif targets is not None:
            items = []
            for index,target in enumerate(targets):
                try:
                    items.append(_detail(snap,catalog,target))
                except io.TaskError as exc:
                    return dict(_blocked(exc.code), targetIndex=index)
            result.update(items=items,total=len(items), impactOption="--impact")
        else:
            matches = [r for r in catalog.rows if _matches(snap,r,args)]
            end = args.offset + args.limit
            result.update(total=len(matches),items=[_summary(r) for r in matches[args.offset:end]],
                          nextOffset=end if end < len(matches) else None)
        snap.verify(snap.hashes)
        return result
    except io.TaskError as exc:
        return _blocked(exc.code)
    except (ValueError,KeyError,TypeError,IndexError,AttributeError,OSError,RecursionError):
        return _blocked("inspect_project_or_selector")


def prepare(project, path, *, snapshot=None):
    """Turn a pinned object edit request into ordinary workflow tasks, without writing the project."""
    from object_operations import compile_tasks
    raw = io._json_bytes(path)
    data = io.strict_json(raw)
    if not isinstance(data,dict) or set(data) != {"revision","operations"}:
        raise io.TaskError("invalid_operations_file","Specify revision and operations")
    snap = Snapshot(project) if snapshot is None else snapshot
    if snapshot is not None and io.regular(project) != snap.manifest:
        raise ValueError("Object operations snapshot belongs to a different project")
    if data["revision"] != snap.revision:
        raise io.TaskError("stale_workspace","Refresh the object list")
    tasks = compile_tasks(snap,Catalog(snap),data["operations"])
    snap.verify(snap.hashes)
    if io._json_bytes(path) != raw:
        raise io.TaskError("inputs_changed","Recheck the requested operations")
    return dict(schemaVersion=1, source="objects", projectId=snap.documents[snap.manifest]["projectId"],
                projectKey=snap.entry["projectKey"], revision=snap.revision, tasks=tasks)
