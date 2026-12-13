"""One pinned template family, including edits to its shared page, in one workflow."""
from copy import deepcopy

import file_round
import hmi_tasks as io
from object_catalog import Catalog
from page_history import _inverse
from template_operations import build_plan
import template_sync
import workflow_checks
import workflow_merge


def _resolve(snapshot, catalog, operation):
    """Compile only existing scalar fields on the named master, never on an instance."""
    from object_operations import _compile_task

    plan = build_plan(snapshot, catalog, operation)
    name = catalog.resolve(operation["target"])["path"]
    edits = operation.get("edits", [])
    if not isinstance(edits, list) or len(edits) > 64:
        raise io.TaskError("invalid_template_edit", "Expected at most 64 shared edits")
    checks = [dict(kind="json", path=name, pathComponents=["ui_code"], equals=plan["template"])]
    tasks = []
    for index, edit in enumerate(edits):
        if not isinstance(edit, dict) or set(edit) != {"target", "set"}:
            raise io.TaskError("invalid_template_edit", "Use a scoped target and set")
        task = _compile_task(snapshot, catalog, dict(edit, id="field"+str(index)), allow_satisfied=True)
        if task["files"][0]["path"] != name or edit["target"]["kind"] not in ("page", "widget"):
            raise io.TaskError("wrong_template_scope", "Edit only the shared source page or its widgets")
        if task["files"][0]["changes"]:
            tasks.append(task)
        checks.extend(task["checks"])
    changes = workflow_merge.merge(tasks)[0]["changes"] if tasks else []
    return plan, name, changes, checks


def prepare(snapshot, catalog, operation):
    plan, name, _, checks = _resolve(snapshot, catalog, operation)
    context = dict(intent="modify", status="matched", candidates=[], references=[], questions=[], steps=[],
                   sourceHashes={name: snapshot.hashes[snapshot.root/name]},
                   requestedPageIds=[spec["pageId"] for spec in plan["instances"]])
    return dict(id=operation["id"], request="同步共享页并保留实例差异", dependsOn=[], context=context,
                templateSync=deepcopy(operation), checks=checks, acceptance=deepcopy(checks))


def stage(snapshot, task):
    """Rebuild from selectors at plan and apply time. Only fingerprints enter the merged plan."""
    operation = task["templateSync"]
    plan, name, changes, checks = _resolve(snapshot, Catalog(snapshot), operation)
    if operation["id"] != task["id"] or task["checks"] != checks or task["acceptance"] != checks:
        raise io.TaskError("invalid_template_task", "Regenerate the template task")
    master = snapshot.root/name
    before = snapshot.hashes[master]
    raw = io.regular(master).read_bytes()
    if io.sha(raw) != before:
        raise io.TaskError("stale_workspace", "Shared page changed")
    new = file_round._json_patch(raw, changes, False, None)[0] if changes else None
    result, targets = template_sync.stage_sync(snapshot.manifest, plan, master_bytes=new)
    if not result["instances"]:
        raise io.TaskError("template_pending", "No instance can be synchronized", pending=result["pending"])
    if new is not None:
        targets.insert(0, (master, raw, new, dict(path=name, expectedSha256=before)))
    files = []
    for path, old, content, entry in targets:
        digest = io.sha(old) if old is not None else None
        if snapshot.hashes.get(path) != digest or path.relative_to(snapshot.root).as_posix() != entry["path"]:
            raise io.TaskError("stale_workspace", "Template inputs changed")
        files.append(dict(path=entry["path"], before=digest, after=io.sha(content)))
    if len({t[0] for t in targets}) != len(targets):
        raise io.TaskError("duplicate_template_path", "Duplicate instance output")
    # Check effective identities and actual per-instance page/Lua digests in the stored baselines.
    staged = {p:data for p, _, data, _ in targets}
    pages = {p.stem:p for p in set(snapshot.hashes).union(staged) if p.suffix.lower()==".tui"}
    for spec in result["instances"]:
        page_id = spec["pageId"]
        page = pages[page_id]
        metadata = ".tn-ai/templates/"+page_id.casefold()+".json"
        checks.append(dict(kind="json", path=page.relative_to(snapshot.root).as_posix(),
                           pathComponents=["ui_code"], equals=page_id))
        for path, field in ((page,"pageSha256"), (page.with_suffix(".lua"),"luaSha256")):
            expected = io.sha(staged[path]) if path in staged else snapshot.hashes[path]
            checks.append(dict(kind="json", path=metadata, pathComponents=["snapshot", field], equals=expected))
        checks.append(dict(kind="json", path=metadata, pathComponents=["template"], equals=plan["template"]))
    task["checks"] = checks
    workflow_checks.validate([task])
    snapshot.verify(snapshot.hashes)
    preview = {key:result[key] for key in ("template", "requestedPageIds", "instances", "pending",
                                          "allRequestedResolved", "deviceWarnings", "baselineUpdates")}
    return dict(files=files, templateRound=preview), targets


def execute(snapshot, targets, plan, digest, receipt, validate, verify, readback, preview):
    summary = plan["templateRound"]
    record = dict(kind="hmi-file-apply", project=plan["projectKey"], success=True, planHash=digest,
                  files=plan["files"], template=summary["template"], instances=summary["instances"],
                  pending=summary["pending"], allRequestedResolved=summary["allRequestedResolved"],
                  automaticReplay=False)
    staged = {p:data for p, _, data, _ in targets}

    def preflight():
        report = validate(snapshot.manifest, staged=staged)
        if "changeImpact" in report:
            record["changeImpact"] = report["changeImpact"]
        verify()
        snapshot.verify(snapshot.hashes)
        if not preview and targets:
            io.regular(snapshot.root/".tn-ai/templates", exists=False).mkdir(parents=True, exist_ok=True)

    if preview or not targets:
        preflight()
        return record
    undo = _inverse(targets, record["project"], plan["projectId"])
    record["undoSha256"] = io.sha(undo)
    return io.commit_files(snapshot.root, targets, receipt, round_result=record, preflight=preflight,
                           undo_data=undo, manifest_path=snapshot.manifest, expected_revision=snapshot.revision,
                           verify_inputs=verify, verify_saved=readback)
