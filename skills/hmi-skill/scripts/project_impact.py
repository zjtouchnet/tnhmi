"""Read-only impact queries over a consistent snapshot of native project sources."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace

from hmi_tasks import regular
from project_io import ordered_map, read_source, source_digest
from project_bindings import page_reads
from project_references import _key, _objects, references
from project_trace import trace


def _inventory(root, entry, pages, devices, *, check_files=True):
    # Snapshot readers validate each file immediately before reading it.
    # Other callers still require fully checked paths from this function.
    def checked(path):
        return regular(path) if check_files else path

    # Walk only source directories. Never follow junctions into a different project.
    files = {root / entry["path"]}
    def fail(error):
        raise error
    for folder, extensions, recursive in ((pages, {".tui", ".lua"}, True),
                                           (devices, {".json"}, False),
                                           (root / ".tn-ai/templates", {".json"}, False)):
        regular(folder, exists=False)
        if not folder.exists():
            continue
        for parent, dirs, names in os.walk(folder, onerror=fail):
            for name in names:
                path = Path(parent) / name
                if path.suffix.lower() in extensions:
                    files.add(checked(path))
            if not recursive:
                break
            for name in dirs:
                regular(Path(parent) / name, exists=False)
    simulation = root / "simulation.json"
    if os.path.lexists(simulation):
        files.add(checked(simulation))
    return sorted(files)


def _domain(kind, details):
    parts = details.get("pathComponents", ())
    if details.get("method") or kind == "luaEncoding":
        if "interactions" in parts:
            return "actions"
        if parts and parts[0] in ("commonFunctions", "points"):
            return parts[0]
        return "lifecycle" if parts else "lua"
    if kind in ("definition", "control"):
        return "definition"
    if kind.startswith("template") or kind == "override":
        return "templates"
    if parts and parts[0] in ("events", "history", "pidLoops", "recipes", "simulations", "variables"):
        return parts[0]
    if details.get("sceneTarget"):
        return "scene3d"
    if details.get("bindingCollection"):
        return details["bindingCollection"]
    if "interactions" in parts:
        return "actions"
    if "writeDevice" in parts:
        return "writes"
    if "readDevice" in parts or "bindings" in parts:
        return "reads"
    return "other"


def _overview(manifest, documents, devices_dir):
    counts = Counter(pages=0, widgets=0, devices=0, points=0, scripts=0, effectiveReads=0,
                     supersededReads=0, actions=0, lifecycleScripts=0)
    types, devices, pages, points, rows = Counter(), set(), set(), set(), []
    for path, (info, data) in documents.items():
        if path.suffix.lower() == ".lua":
            counts["scripts"] += 1
        elif path.suffix.lower() == ".tui":
            code = data["ui_code"]
            if not _key(code) or _key(code) in pages:
                raise ValueError("Missing or ambiguous page ID")
            pages.add(_key(code))
            widgets = data.get("widgets", [])
            ids = {_key(w["widgetId"]) for w in widgets}
            if "" in ids or len(ids) != len(widgets):
                raise ValueError("Missing or ambiguous widget ID on page " + code)
            types.update(w["widgetType"] for w in widgets)
            reads = page_reads(data, include_scene=True)
            replaced = sum("supersededBy" in row for row in reads)
            actions = sum(bool(node.get("actionType")) for _, node in _objects(widgets))
            counts.update(pages=1, widgets=len(widgets), actions=actions,
                          effectiveReads=len(reads)-replaced, supersededReads=replaced)
            lifecycle = data.get("lifecycle") or {}
            counts["lifecycleScripts"] += sum(bool(lifecycle.get(key)) for key in
                ("initScriptBase64", "userTimerScriptBase64", "closeScriptBase64"))
            rows.append(dict(path=info["path"], pageId=code, widgets=len(widgets), actions=actions,
                             reads=len(reads)-replaced, pairedLua=path.with_suffix(".lua") in documents))
        elif path.parent == devices_dir and path.suffix.lower() == ".json":
            device = data["deviceId"]
            if not _key(device) or _key(device) in devices:
                raise ValueError("Missing or ambiguous device ID")
            devices.add(_key(device))
            for point in data["points"]:
                pid = _key(point["pointId"])
                if not pid or pid in points:
                    raise ValueError("Missing or ambiguous project-wide point ID")
                points.add(pid)
            size = len(data["points"])
            counts.update(devices=1, points=size)
            rows.append(dict(path=info["path"], deviceId=device, points=size))
    counts.update(recipes=len(manifest.get("recipes") or []), pidLoops=len(manifest.get("pidLoops") or []),
                  alarms=len((manifest.get("events") or {}).get("events", [])),
                  historyGroups=len((manifest.get("history") or {}).get("groups", [])))
    return dict(counts=counts, widgetTypes=dict(types.most_common(16))), rows


def _revision(entry, hashes):
    return hashlib.sha256(json.dumps([entry["projectKey"], hashes], sort_keys=True).encode()).hexdigest()


def analyze(sources, args, *, include_hashes=False):
    root, entry, manifest, pages, devices, source = sources
    if hasattr(args, "project"):
        regular(args.project, exists=False)
    if args.offset < 0 or not 1 <= args.limit <= 100:
        raise ValueError("Require offset >= 0 and limit between 1 and 100")
    if (args.page and (args.device or args.point)) or (args.widget and not args.page):
        raise ValueError("Use --page [--widget] or --device and/or --point")
    if any(value is not None and not _key(value) for value in (args.page, args.widget, args.device, args.point)):
        raise ValueError("Target IDs must not be empty")
    for field in ("pages", "devices"):
        regular(root / manifest["paths"][field].replace("\\", "/"), exists=False)
    paths = _inventory(root, entry, pages, devices, check_files=False)
    documents = {p: source(p, checked_raw=raw) for p, raw in ordered_map(read_source, paths)}
    hashes = {meta["path"]: meta["sha256"] for meta, _ in documents.values()}
    digest = _revision(entry, hashes)
    if args.revision is not None and args.revision != digest:
        raise ValueError("Project revision changed. Refresh impact before continuing")
    summary, rows = _overview(manifest, documents, devices)
    result = dict(success=True, level="saved-source", projectId=manifest["projectId"],
                  revision=digest, manifest=entry, summary=summary, nativeValidationExecuted=False)
    if include_hashes:
        result["inputHashes"] = hashes
    if args.page or args.device or args.point:
        domains, touched, affected = Counter(), set(), set()
        def observe(path, kind, review, details):
            domains[_domain(kind, details)] += 1
            touched.add(path)
            if details.get("pageId"):
                affected.add(details["pageId"])
        query = SimpleNamespace(**vars(args))
        if query.point and query.device:
            query.point_device, query.device = query.device, None
        cached = (*sources[:-1], documents.__getitem__)
        refs = references(cached, query, observe=observe)
        for row in refs["matches"]:
            row["domain"] = _domain(row["kind"], row)
        result.update(refs, byDomain=domains, affectedFiles=len(touched), affectedPages=len(affected),
                      pageIds=sorted(affected)[:24], morePages=len(affected) > 24)
        if args.widget:
            forward = trace(cached, args)
            result["outgoing"] = {k: forward[k] for k in ("matches", "total", "nextOffset", "needsReview", "coverage")}
    else:
        end = args.offset + args.limit
        result.update(sources=rows[args.offset:end], total=len(rows), nextOffset=end if end < len(rows) else None)
    # Validate bytes and membership, including files not on the current result page.
    for path, observed in ordered_map(source_digest, paths):
        if observed != documents[path][0]["sha256"]:
            raise ValueError("Source changed during impact inspection")
    if paths != _inventory(root, entry, pages, devices):
        raise ValueError("Project inventory changed during impact inspection")
    return result
