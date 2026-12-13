"""Offline project-wide link checks and deterministic point-reference rounds."""
from collections import Counter
import json

import hmi_tasks as io
import sequence_cache
from project_impact import _inventory, _revision
from project_io import ordered_map, read_source, source_digest


def _parse(path, raw):
    return raw if path.suffix.lower()==".lua" else io.strict_json(raw)


def _issues(documents, manifest, devices):
    import project_integrity
    import project_lua_links
    def inspect():
        return (project_integrity.scan(documents, manifest, devices)
                + project_lua_links.scan(documents, manifest, devices))

    if not sequence_cache.active():
        return inspect()
    # Paths, their order and the complete overlay matter for cross-file
    # resolution. A staged Snapshot can still carry the original revision.
    key = (str(manifest), str(devices), tuple((str(p), sequence_cache.document_key(doc))
                                             for p, doc in documents.items()))
    return sequence_cache.memo("integrity", key, inspect, limit=3)


def _summary(rows):
    errors = sum(row["severity"]=="error" for row in rows)
    return dict(errors=errors, review=len(rows)-errors, byCode=dict(Counter(r["code"] for r in rows)))


def _key(issue):
    # Moving an unchanged control in the widgets array must not invent a new issue.
    loc = list(issue.get("pathComponents", []))
    if issue.get("widgetId") and loc[:1]==["widgets"] and len(loc)>1:
        loc[1] = issue["widgetId"]
    return json.dumps([issue["path"], issue["code"], loc, issue.get("widgetId"),
                       issue.get("target")], sort_keys=True)


class Snapshot:
    """Pin every relevant file, including references and definitions outside the write set."""
    def __init__(self, project):
        from hmi import project_sources
        io.regular(project, exists=False)
        root, entry, manifest, pages, devices, source = project_sources(project)
        self.entry = entry
        self.root = root
        self.manifest = root / entry["path"]
        self.devices = devices
        self.inventory = (root, entry, pages, devices)
        for field in ("pages", "devices"):
            io.regular(root / manifest["paths"][field].replace("\\", "/"), exists=False)
        self.documents, self.hashes = {}, {}
        paths = _inventory(*self.inventory, check_files=False)
        for path, raw in ordered_map(read_source, paths):
            meta, self.documents[path] = source(path, checked_raw=raw)
            self.hashes[path] = meta["sha256"]
        self.revision = self.digest(self.hashes)

    def digest(self, hashes):
        return _revision(self.entry, {p.relative_to(self.root).as_posix():v for p,v in hashes.items()})

    def verify(self, expected):
        if set(_inventory(*self.inventory, check_files=False)) != set(expected):
            raise ValueError("Project inventory changed during the round. Refresh the saved project.")
        for path, digest in ordered_map(source_digest, expected):
            if digest != expected[path]:
                raise ValueError("Source changed during the round: " + path.relative_to(self.root).as_posix())

    def overlay(self, staged):
        documents = self.documents.copy()
        for path, raw in staged.items():
            if raw is None:
                documents.pop(path, None)
            else:
                documents[path] = _parse(path, raw)
        return documents

    def compare(self, staged):
        after = self.overlay(staged)
        old = _issues(self.documents, self.manifest, self.devices)
        new = _issues(after, self.manifest, self.devices)
        known = Counter(_key(x) for x in old if x["severity"]=="error")
        for row in new:
            if row["severity"] != "error":
                continue
            key = _key(row)
            if known[key] <= 0:
                raise ValueError("New broken reference: " + row["code"] + " in "
                                 + row["path"] + " " + json.dumps(row.get("pathComponents", [])))
            known[key] -= 1
        self.expected = self.hashes.copy()
        for path, raw in staged.items():
            if raw is None:
                self.expected.pop(path, None)
            else:
                self.expected[path] = io.sha(raw)
        return dict(beforeRevision=self.revision, afterRevision=self.digest(self.expected),
                    before=_summary(old), after=_summary(new))


def _mapping(value):
    if not isinstance(value, dict) or not value:
        raise ValueError("Use a nonempty JSON object mapping source point IDs to destination point IDs")
    if any(not isinstance(x, str) or not x or x.strip()!=x for pair in value.items() for x in pair):
        raise ValueError("Point IDs must be nonempty strings without surrounding spaces")
    keys = {x.casefold() for x in value}
    if len(keys)!=len(value) or keys.intersection(x.casefold() for x in value.values()):
        raise ValueError("Use distinct source IDs. Chained, circular and self mappings are ambiguous")
    return value


def _edits(snapshot, documents, mapping):
    import project_relink
    import project_lua_links
    result, pending, used = {}, [], set()
    for planner in (project_relink, project_lua_links):
        edits, reviews = planner.plan(documents, snapshot.manifest, snapshot.devices, mapping, used=used)
        pending.extend(reviews)
        for path, changes in edits.items():
            name = path.relative_to(snapshot.root).as_posix()
            result.setdefault(name, []).extend(changes)
    if result:
        for source in sorted(set(mapping)-used):
            pending.append(dict(code="unused_source", severity="review", target=dict(pointId=source)))
    return result, pending


def _paged(rows, args):
    if args.offset<0 or not 1<=args.limit<=100:
        raise ValueError("Require offset >= 0 and limit between 1 and 100")
    end = args.offset+args.limit
    return dict(total=len(rows), matches=rows[args.offset:end], nextOffset=end if end<len(rows) else None)


def _validate_plan(snap, files):
    """Use the same patcher and staged offline checks as apply, without touching project files."""
    from file_round import _json_patch, _lua_patch, _check_lua, _check_handlers
    from hmi import check
    staged, syntax, total = {}, Counter(), 0
    for item in files:
        path = snap.root / item["path"]
        raw = io.regular(path).read_bytes()
        if io.sha(raw) != item["expectedSha256"]:
            raise ValueError("Source changed while planning. Refresh the saved project.")
        if path.suffix.lower()==".lua":
            new, _ = _lua_patch(raw, item["changes"], False, None)
            _check_handlers(raw, new)
            syntax[_check_lua(item["path"], new)] += 1
        else:
            new, _ = _json_patch(raw, item["changes"], False, None,
                                 manifest=path==snap.manifest, relink=True)
        total += len(raw)+len(new)
        if total > io.MAX_BYTES * 2:
            raise ValueError("Selected sources exceed the batch size limit")
        staged[path] = new
    integrity = snap.compare(staged)
    if not check(snap.manifest, staged=staged)["success"]:
        raise ValueError("Offline validation failed for the proposed project. Inspect the bindings and run check.")
    return dict(integrity=integrity, luaSyntax=dict(syntax))


def _proposal(snap, mapping, args):
    """Build and preflight the exact same project-wide proposal for focus and relink."""
    result, plan = {}, None
    edits, pending = _edits(snap, snap.documents, mapping)
    if pending:
        result.update(success=False, code="relink_requires_review", **_paged(pending,args))
    elif not edits:
        result.update(success=False, code="no_references")
    else:
        files = [dict(path=name, expectedSha256=snap.hashes[snap.root/name], changes=edits[name])
                 for name in sorted(edits)]
        plan = dict(projectId=snap.documents[snap.manifest]["projectId"], projectKey=snap.entry["projectKey"],
                    pointRelink=mapping, revision=snap.revision, files=files)
        if len(files)>256 or any(len(f["changes"])>256 for f in files):
            raise ValueError("Relink exceeds one atomic round (256 files or 256 changes per file)")
        result.update(_validate_plan(snap, files))
        rows = [dict(path=f["path"], changes=len(f["changes"])) for f in files]
        result.update(success=True, changes=sum(r["changes"] for r in rows), **_paged(rows,args))
    return result, plan


def query(args):
    from hmi import pending_file_edit
    snap = Snapshot(args.project)
    if args.revision is not None and args.revision != snap.revision:
        raise ValueError("Project revision changed. Refresh the saved project.")
    result = dict(revision=snap.revision, level="saved-source", nativeValidationExecuted=False)
    plan = None
    if args.command=="audit":
        issues = _issues(snap.documents, snap.manifest, snap.devices)
        summary = _summary(issues)
        matches = [row for row in issues if (not args.code or args.code==row["code"])
                   and (not args.severity or args.severity==row["severity"])]
        matches.sort(key=lambda row: row["severity"]!="error")
        result.update(success=not summary["errors"], summary=summary, **_paged(matches,args))
    else:
        mapping = _mapping(io.read_json(args.mapping_file))
        proposal, plan = _proposal(snap, mapping, args)
        result.update(proposal)
    snap.verify(snap.hashes)
    if pending_file_edit(args):
        raise ValueError("Project save in progress. Refresh after save.")
    if plan and args.plan_out:
        path = io.output_path(args.plan_out, snap.root)
        if path.is_relative_to(snap.root):
            raise ValueError("Keep the private change plan outside the project")
        raw = (json.dumps(plan, ensure_ascii=False, indent=2)+"\n").encode("utf8")
        if len(raw)>io.MAX_BYTES:
            raise ValueError("Change plan exceeds 8 MiB")
        io.write_new(path, raw)
        result.update(planSha256=io.sha(raw), planCreated=True)
    return result


def verify_relink(manifest, plan, staged, undo):
    """Authorize only the exact references emitted by the planner, also on inverse edits."""
    from json_delta import _typed_equal
    snap = Snapshot(manifest)
    if not undo and plan.get("revision")!=snap.revision:
        raise ValueError("Relink plan expired. Inspect the updated project before saving.")
    documents = snap.overlay(staged) if undo else snap.documents
    expected, pending = _edits(snap, documents, _mapping(plan["pointRelink"]))
    supplied = {item["path"]:item["changes"] for item in plan["files"]}
    if pending or not expected or not _typed_equal(expected, supplied):
        raise ValueError("Relink plan no longer matches the project. Recheck the affected references.")
    return snap.revision
