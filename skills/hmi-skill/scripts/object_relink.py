"""Compile explicit point mappings with a verifiable saved-source change per task."""

from collections import Counter, defaultdict
from copy import copy, deepcopy
import re
from types import SimpleNamespace

from file_round import _json_patch, _lua_patch
import hmi_tasks as io
from object_catalog import Catalog
from project_changes import _mapping, _proposal
from project_focus import _identity, _ref
from project_relink import _address
import workflow_checks
import workflow_plan


_FIELDS = {"id", "op", "target", "replacement"}
_MAPPING_ERRORS = {"invalid_point_mapping", "unresolved_mapping_point", "invalid_mapping_point",
                   "disabled_mapping_device", "incompatible_point_layout", "incompatible_point_access"}
_RELATIONS = {"read", "write"}
_OWNERS = {"widget", "alarm", "history", "page"}


def _resolve(catalog, target):
    if not isinstance(target, dict) or target.get("kind") != "point":
        raise io.TaskError("invalid_target", "Use an exact point ID and its device ID")
    match = catalog.resolve(target)
    kind, _, name = _identity(target)
    if len(catalog.graph.lookup[(kind, "", name)]) != 1:
        raise io.TaskError("ambiguous_target", "The point ID must be unique across the saved project")
    return match


def _plan(snapshot, mapping):
    try:
        report, plan = _proposal(snapshot, mapping, SimpleNamespace(offset=0, limit=100))
    except (ValueError, OSError, KeyError, TypeError, IndexError, RecursionError) as error:
        code = str(error)
        raise io.TaskError("relink_requires_review", "Point relinking failed offline preflight",
                           reasons=[code if code in _MAPPING_ERRORS else "offline_validation_failed"]) from None
    if not plan:
        codes = list(dict.fromkeys(row["code"] for row in report.get("matches", [])))
        raise io.TaskError(report["code"], "Review the saved point references before relinking",
                           reasons=codes or [report["code"]])
    return plan


def _stage(snapshot, plan):
    staged = {}
    for item in plan["files"]:
        path = snapshot.root / item["path"]
        raw = io.regular(path).read_bytes()
        if io.sha(raw) != item["expectedSha256"]:
            raise io.TaskError("stale_workspace", "Refresh the saved project before relinking")
        if path.suffix.lower() == ".lua":
            staged[path], _ = _lua_patch(raw, item["changes"], False, None)
        else:
            staged[path], _ = _json_patch(raw, item["changes"], False, None,
                                          manifest=path == snapshot.manifest, relink=True)
    return staged


def _locations(graph):
    refs = defaultdict(Counter)
    for edge in graph.edges:
        source, target, relation = edge["source"], edge["target"], edge["relation"]
        if (edge.get("review") or source["kind"] not in _OWNERS or target["kind"] != "point"
                or relation not in _RELATIONS or (source["kind"] == "page" and "line" not in edge)):
            continue
        anchor = (edge["path"], tuple(edge["pathComponents"]), edge.get("line"), _identity(source), relation)
        refs[anchor][_identity(target)] += 1
    return refs


def _transitions(before, after, replacements):
    """Pair lost and gained links at the same native selector or Lua call site."""
    changes = defaultdict(list)
    for anchor, original in before.items():
        updated = after.get(anchor, Counter())
        lost, gained = original - updated, updated - original
        for source, count in lost.items():
            replacement = replacements.get(source)
            if replacement and gained[replacement] >= count:
                changes[source].append(anchor)
    return changes


def _covered(plan, snapshot, changes):
    locations = defaultdict(set)
    for anchors in changes.values():
        for path, parts, _, _, _ in anchors:
            locations[path].add(parts)
    for item in plan["files"]:
        path = item["path"]
        if (snapshot.root / path).suffix.lower() == ".lua":
            if () not in locations[path]:
                return False
            continue
        for edit in item["changes"]:
            parts = tuple(edit["pathComponents"])
            parent = parts[:-1]
            # Native read selectors can have mirrored fields in dataBindingConfig.source.
            if parent[-2:] == ("dataBindingConfig", "source"):
                parent = parent[:-2] + ("readDevice",)
            elif parent[-1:] == ("source",) and parent[-2:-1] == ("binding",):
                parent = parent[:-1] + ("readDevice",)
            if parts not in locations[path] and parent not in locations[path]:
                return False
    return True


def _physical_address(snapshot, match):
    document = snapshot.documents[snapshot.root / match["path"]]
    point = workflow_checks._lookup(document, match["base"])
    return _address(dict(point, deviceId=match["target"]["deviceId"]))


def _caption_review(snapshot, endpoints, anchors):
    """Locate literal old addresses on changed pages without exporting or rewriting captions."""
    from object_fields import _CAPTION_WIDGETS
    old = _physical_address(snapshot, endpoints[0])
    if old == _physical_address(snapshot, endpoints[1]):
        return None
    _, segment, address = old
    if not (re.fullmatch(r"[a-z][a-z0-9_]{0,15}", segment)
            and re.fullmatch(r"[0-9]{1,20}(?:\.[0-9]{1,2})?", address)):
        return None
    pattern = re.compile(r"(?<![a-z0-9_])" + re.escape(segment) + r"[ \t]*" + re.escape(address)
                         + r"(?![a-z0-9_]|\.[0-9])", re.ASCII | re.IGNORECASE)
    pages = {path for path, *_ in anchors if path.lower().endswith(".tui")}
    count, sample = 0, []
    for path in sorted(pages):
        page = snapshot.documents[snapshot.root / path]
        for widget in page.get("widgets", []):
            if not isinstance(widget, dict) or widget.get("widgetType") not in _CAPTION_WIDGETS:
                continue
            props = widget.get("props")
            text = props.get("text") if isinstance(props, dict) else None
            if isinstance(text, str) and pattern.search(text):
                count += 1
                if len(sample) < 8:
                    sample.append(dict(kind="widget", pageId=page["ui_code"], id=widget["widgetId"]))
    if count:
        return dict(code="possible_old_address", count=count, targets=sample, omitted=count-len(sample))


def _task(snapshot, row, matches, anchors, checks, owners):
    source, replacement = (match["target"] for match in matches)
    source_key = _identity(source)
    checks = [check for key, check in checks.items() if owners[key] == {source_key}]
    if not checks:
        raise io.TaskError("unverifiable_relink", "A point replacement needs its own changed semantic link",
                           taskId=row["id"], reasons=["no_independent_acceptance"])
    candidates = [dict(match["target"], path=match["path"], pathComponents=list(match["base"]))
                  for match in matches]
    refs = []
    for path, parts, line, _, relation in anchors[:12]:
        ref = dict(path=path, pathComponents=list(parts), relation=relation)
        if line is not None:
            ref["line"] = line
        refs.append(ref)
    paths = {candidate["path"] for candidate in candidates} | {anchor[0] for anchor in anchors}
    writes = sum(anchor[-1] == "write" for anchor in anchors)
    write_address_changed = (writes > 0
                             and _physical_address(snapshot, matches[0]) != _physical_address(snapshot, matches[1]))
    context = dict(intent="modify", status="matched", candidates=candidates, references=refs,
                   questions=[], steps=[], sourceHashes={path: snapshot.hashes[snapshot.root / path] for path in sorted(paths)},
                   referenceCount=len(anchors), writeReferenceCount=writes, writeAddressChanged=write_address_changed)
    review = _caption_review(snapshot, matches, anchors)
    if review:
        context["captionReview"] = review
    return dict(id=row["id"], request="替换已定位点位的工程引用", dependsOn=list(row.get("dependsOn", [])),
                pointRelink={source["id"]: replacement["id"]}, context=context, checks=checks, acceptance=deepcopy(checks))


def compile_relink(snapshot, catalog, operations) -> list[dict]:
    """Use one native relink preflight and require a baseline-failing check per source point."""
    try:
        workflow_plan.levels(operations)
    except ValueError:
        raise io.TaskError("invalid_operations", "Invalid point relink operations or dependencies") from None

    matches, raw_mapping, replacements = [], {}, {}
    for index, row in enumerate(operations):
        try:
            if not _FIELDS <= row.keys() <= _FIELDS | {"dependsOn"} or row["op"] != "points.relink":
                raise io.TaskError("invalid_operation", "Use points.relink with a target and a replacement")
            before, after = (_resolve(catalog, row[field]) for field in ("target", "replacement"))
            source, replacement = before["target"], after["target"]
            if source["id"] in raw_mapping:
                raise io.TaskError("invalid_point_mapping", "Each source point needs exactly one replacement")
            raw_mapping[source["id"]] = replacement["id"]
            replacements[_identity(source)] = _identity(replacement)
            matches.append((before, after))
        except io.TaskError as error:
            raise io.TaskError(error.code, str(error), taskId=row["id"], operationIndex=index) from None
    try:
        mapping = _mapping(raw_mapping)
    except ValueError:
        raise io.TaskError("invalid_point_mapping", "Self, chained and circular point mappings require separate review") from None

    plan = _plan(snapshot, mapping)
    staged = _stage(snapshot, plan)
    candidate = copy(snapshot)
    candidate.documents = snapshot.overlay(staged)
    before = _locations(catalog.graph)
    changes = _transitions(before, _locations(Catalog(candidate).graph), replacements)
    if not _covered(plan, snapshot, changes):
        raise io.TaskError("relink_requires_review", "Some changed references require separate review",
                           reasons=["unverified_change_scope"])

    baseline = {(anchor[-2], key, anchor[-1]) for anchor, refs in before.items() for key in refs}
    check_owners, candidates = defaultdict(set), defaultdict(dict)
    for source, anchors in changes.items():
        for _, _, _, owner, relation in anchors:
            destination = replacements[source]
            key = owner, destination, relation
            check_owners[key].add(source)
            if key not in baseline:
                nodes = catalog.graph.lookup.get(owner, ())
                if len(nodes) != 1:
                    continue
                target = catalog.graph.lookup[destination][0]
                candidates[source][key] = dict(kind="link", source=_ref(nodes[0]), target=_ref(target), relation=relation)

    tasks = []
    for row, endpoints in zip(operations, matches):
        source = _identity(endpoints[0]["target"])
        tasks.append(_task(snapshot, row, endpoints, changes[source], candidates[source], check_owners))
    try:
        results = workflow_checks.evaluate(snapshot, tasks, staged=staged)
    except ValueError:
        raise io.TaskError("invalid_operations", "Point relink acceptance exceeds workflow limits") from None
    if not results or any(not result["passed"] for result in results):
        raise io.TaskError("unverifiable_relink", "The staged references failed semantic acceptance",
                           reasons=["staged_link_not_verified"])
    snapshot.verify(snapshot.hashes)
    return tasks
