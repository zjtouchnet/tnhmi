"""One project revision, parallel task contributions, one guarded file round."""
from collections import Counter
import json
from types import SimpleNamespace

import file_round
import hmi_tasks as io
from hmi import check, pending_file_edit, preview_edits
from project_changes import Snapshot, _mapping, _proposal
import workflow_checks
import workflow_delta
import workflow_merge
import workflow_plan


class _StepSnapshots:
    """In-process snapshots for one isolated sequence step."""
    def __init__(self, before):
        self.before = before
        self.after = None


def _encode(data):
    raw = (json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False, indent=2)+"\n").encode()
    if len(raw)>io.MAX_BYTES:
        raise ValueError("Workflow document exceeds 8 MiB")
    return raw


def _problem(code, **details):
    return dict(success=False, state="blocked", code=code, automaticReplay=False, **details)


def _tasks(work):
    if (not isinstance(work,dict) or type(work.get("schemaVersion")) is not int
            or work["schemaVersion"]!=1 or not isinstance(work.get("tasks"),list)):
        raise ValueError("Expected a version 1 workflow")
    tasks = work["tasks"]
    waves = workflow_plan.levels(tasks)
    index = {t["id"]:t for t in tasks}
    return waves, [index[name] for wave in waves for name in wave]


def _global_relink(snap, tasks):
    """Only a whole list of explicit global point replacements qualifies."""
    import re
    pattern = re.compile(r"(?:请\s*)?(?:将|把)\s*全工程(?:的)?点位\s+([0-9]+)\s*改绑到\s*(?:点位\s*)?([0-9]+)\s*。?")
    matches = [pattern.fullmatch(t["request"].strip()) for t in tasks]
    if not all(matches):
        return None
    from object_catalog import Catalog
    from project_focus import relink_operations
    from object_relink import compile_relink
    catalog = Catalog(snap)
    operations = relink_operations(catalog,[m.groups() for m in matches])
    if not operations:
        raise io.TaskError("unresolved_point_mapping","Check point IDs and ownership")
    for op,task in zip(operations,tasks):
        op.update(id=task["id"],dependsOn=task["dependsOn"])
    generated = compile_relink(snap,catalog,operations)
    for result,task in zip(generated,tasks):
        result["request"] = task["request"]
    return generated


def _requests(args):
    goal = getattr(args,"goal",None)
    if goal is not None:
        from workflow_goal import expand
        requests = expand(goal)
    elif args.requests_file:
        requests = io.read_json(args.requests_file)
    elif args.request:
        requests = [dict(id=f"task{i}",request=text) for i,text in enumerate(args.request,1)]
    else:
        raise ValueError("Provide --request or --requests-file")
    work = workflow_plan.prepare(args.project,requests)
    if goal is not None:
        from workflow_goal import auto_task
        snap = Snapshot(args.project)
        if snap.revision != work["revision"]:
            return _problem("stale_workspace")
        generated = _global_relink(snap,work["tasks"])
        if generated:
            work.update(source="objects", tasks=generated)
        else:
            for task in work["tasks"]:
                result = auto_task(snap,task)
                if result:
                    task.update(result)
        snap.verify(snap.hashes)
    else:
        for request,task in zip(requests,work["tasks"]):
            if "acceptance" in request:
                if not request["acceptance"]:
                    raise ValueError("Specify nonempty acceptance checks")
                task["acceptance"] = request["acceptance"]
    return work


def _prepare(args, folder, snapshot=None):
    if args.plan_hash:
        raise ValueError("Use --plan-hash for an existing workflow")
    if any(folder.iterdir()):
        raise ValueError("Choose a new empty work directory per request")
    try:
        if getattr(args,"operations_file",None) is not None:
            from project_objects import prepare
            work = prepare(args.project,args.operations_file,snapshot=snapshot)
        else:
            work = _requests(args)
            if work.get("success") is False:
                return work
    except io.TaskError as exc:
        return _problem(exc.code, **{k:v for k,v in exc.details.items() if k in ("operationIndex","taskId","reasons")})
    except (OSError,ValueError,KeyError,TypeError,IndexError,AttributeError,RecursionError):
        if getattr(args,"operations_file",None) is None:
            raise
        return _problem("invalid_object_operations")
    workflow_checks.validate([dict(id=t["id"],checks=t.get("acceptance",[])) for t in work["tasks"]])
    waves, ordered = _tasks(work)
    if pending_file_edit(args):
        return _problem("project_busy")
    raw = _encode(work)
    io.write_new(folder/"workflow.json",raw)
    return dict(success=True,state="prepared",written=False,workHash=io.sha(raw),revision=work["revision"],waves=waves,
                tasks=[dict(id=t["id"], status=t["context"]["status"], resultFile=t["id"]+".task.json",
                            questions=t["context"]["questions"],generated=bool(t.get("files") or t.get("templateSync") or t.get("pointRelink")),
                            **{k:t["context"][k] for k in ("operationIds","tempRefMap","requestedPageIds",
                                                           "writeAddressChanged","writeReferenceCount","captionReview") if k in t["context"]})
                       for t in ordered])


def _digest(path):
    return io.sha(io._json_bytes(path)) if io.regular(path,exists=False).exists() else None


class Inputs:
    """Workers return data only. Never execute a command from a task document."""
    def __init__(self, folder, snap):
        self.folder = folder
        path = folder/"workflow.json"
        raw = io._json_bytes(path)
        self.work_hash = io.sha(raw)
        self.hashes = {path:self.work_hash}
        work = io.strict_json(raw)
        self.waves, self.tasks = _tasks(work)
        self.object_operations = work.get("source") == "objects"
        self.template_round = any("templateSync" in t for t in self.tasks)
        if self.template_round and (not self.object_operations or len(self.tasks)!=1
                or {"files","pointRelink"}.intersection(self.tasks[0])):
            raise io.TaskError("mixed_template_round","Use one generated template family per workflow")
        self.binding = dict(projectKey=snap.entry["projectKey"],projectId=snap.documents[snap.manifest]["projectId"],
                            revision=snap.revision)
        if any(work.get(k)!=v for k,v in self.binding.items()):
            raise io.TaskError("stale_workspace","Refresh the project and prepare a new workflow")
        total = len(raw)
        self.pending, self.ready, self.unresolved = [], [], []
        complete = set()
        for task in self.tasks:
            name = task["id"]
            fragment = folder/(name+".task.json")
            present = io.regular(fragment,exists=False).exists()
            self.hashes[fragment] = None
            if present:
                raw = io._json_bytes(fragment)
                total += len(raw)
                if total>2*io.MAX_BYTES:
                    raise ValueError("Combined task input exceeds 16 MiB")
                self.hashes[fragment] = io.sha(raw)
                part = io.strict_json(raw)
                if (not isinstance(part,dict) or part.get("id")!=name or part.get("revision")!=snap.revision
                        or set(part)-{"id","revision","files","checks","pointRelink","resolved"}
                        or task.get("files") or task.get("checks") or task.get("pointRelink") or self.template_round):
                    raise io.TaskError("invalid_fragment","Check the worker output",taskId=name)
                task.update(part)
            if not isinstance(task.get("files",[]),list) or not isinstance(task.get("checks",[]),list):
                raise io.TaskError("invalid_fragment","Invalid arrays",taskId=name)
            # Coordinator requirements survive even when a worker returns weaker assertions.
            if "acceptance" in task:
                required = task["acceptance"]
                if not isinstance(required,list) or not required:
                    raise io.TaskError("invalid_checks","Empty acceptance",taskId=name)
                if _encode(required) != _encode(task.get("checks",[])):
                    task["checks"] = required + task.get("checks",[])
            if task.get("files") and "pointRelink" in task:
                raise io.TaskError("mixed_task","Use a separate workflow for relinking",taskId=name)
            if (task.get("context",{}).get("status")!="matched" and task.get("resolved") is not True):
                self.unresolved.append(name)
            if not (task.get("files") or task.get("pointRelink") or self.template_round) or not task.get("checks") or name in self.unresolved:
                self.pending.append(name)
                if complete.issuperset(task.get("dependsOn",[])):
                    self.ready.append(name)
            elif complete.issuperset(task.get("dependsOn",[])):
                complete.add(name)
        self.stamp = io.sha(_encode({p.name:h for p,h in self.hashes.items()}))

    def verify(self):
        if any(_digest(p)!=h for p,h in self.hashes.items()):
            raise io.TaskError("inputs_changed","Task results changed. Plan again.")

    def compile(self, snap):
        try:
            workflow_checks.validate(self.tasks)
        except ValueError as exc:
            for task in self.tasks:
                try:
                    workflow_checks.validate([task])
                except ValueError:
                    raise io.TaskError("invalid_checks","Review task checks",taskId=task["id"]) from exc
            raise io.TaskError("invalid_checks","Review combined checks") from exc
        self.fixes = []
        mappings = [t["pointRelink"] for t in self.tasks if "pointRelink" in t]
        if self.template_round:
            from template_round import stage
            batch, self.template_targets = stage(snap, self.tasks[0])
            plan = dict(self.binding, **batch)
        elif mappings:
            if len(mappings)!=len(self.tasks):
                raise io.TaskError("mixed_relink","Keep project-wide relinking in its own workflow")
            mapping = {}
            for item in mappings:
                for old,new in _mapping(item).items():
                    if mapping.setdefault(old,new)!=new:
                        raise io.TaskError("mapping_conflict","Conflicting mapping")
            review,plan = _proposal(snap,_mapping(mapping),SimpleNamespace(offset=0,limit=8))
            if not plan:
                raise io.TaskError(review["code"],"Review mapping before saving",
                                   reasons=[r["code"] for r in review.get("matches",[])])
        else:
            if any(t.get("acceptance") for t in self.tasks):
                from workflow_repair import repair
                self.tasks,self.fixes = repair(snap,self.tasks)
            files = workflow_merge.merge(self.tasks)
            if not self.object_operations and any(
                    c["op"] in ("devicePlan", "bindRead") for f in files for c in f["changes"]):
                raise io.TaskError("invalid_fragment", "Generate device and binding edits from object operations")
            plan = dict(self.binding,files=files)
        plan["workflow"] = dict(inputs=self.stamp,waves=self.waves,
                                tasks=[dict(id=t["id"],checks=t["checks"]) for t in self.tasks])
        if self.fixes:
            plan["workflow"]["fixes"] = self.fixes
        return _encode(plan)


def _checks(snapshot, tasks, staged=None):
    rows = workflow_checks.evaluate(snapshot,tasks,staged)
    failed = [row for row in rows if not row["passed"]]
    if failed or not rows:
        raise io.TaskError("acceptance_failed","Check the planned task outcomes",failures=failed[:32],
                           failed=len(failed))
    return len(rows)


def _execute(args,snap,inputs,receipt,plan_path,digest,*,step=None,preview_bytes=None):
    preview = args.action=="plan"
    result = dict(planHash=digest,revision=snap.revision,waves=inputs.waves,fixes=inputs.fixes)

    def verify():
        inputs.verify()
        if not preview and _digest(plan_path)!=digest:
            raise io.TaskError("plan_changed","Merged plan changed")

    def validate(manifest,*,staged):
        report = check(manifest,staged=staged)
        if not report["success"]:
            raise io.TaskError("offline_validation_failed","Run check and revise task outputs")
        result["checks"] = _checks(snap,inputs.tasks,staged)
        from copy import copy
        proposed = copy(snap)
        proposed.documents = snap.overlay(staged)
        impact = workflow_delta.compare(snap,proposed)
        expected = getattr(args,"expected_impact",None)
        if expected is not None and expected != impact["fingerprint"]:
            raise io.TaskError("workflow_impact_changed","Regenerate the workflow preview")
        report["changeImpact"] = result["changeImpact"] = impact
        if preview:
            result["integrity"] = snap.compare(staged)
            snap.verify(snap.hashes)
        return report

    def readback():
        verify()
        current = Snapshot(snap.manifest)
        _checks(current,inputs.tasks)
        if workflow_delta.compare(snap,current) != result["changeImpact"]:
            raise io.TaskError("workflow_impact_changed","Saved references differ from the workflow preview")
        verify()
        if step is not None:
            step.after = current

    verify()
    edit = SimpleNamespace(command="apply",project=snap.manifest,changes_file=plan_path,receipt=receipt,
                           designer=args.designer)
    if inputs.template_round:
        from template_round import execute
        plan = io.strict_json(preview_bytes) if preview else io.read_json(plan_path)
        verify()
        result["templateRound"] = plan["templateRound"]
        saved = execute(snap,inputs.template_targets,plan,digest,receipt,validate,verify,readback,preview)
        if not inputs.template_targets and not preview:
            if step is not None:
                step.after = snap
            return dict(result, success=True, state="unchanged", written=False, files=0, readback=True,
                        automaticReplay=False)
    else:
        saved = file_round.edit_round(edit,validate,preview_only=preview,preview_bytes=preview_bytes,
                                      verify_external=verify,verify_saved=readback)
    if not saved["success"]:
        return _problem("edit_conflict",paths=[c["path"] for c in saved["conflicts"]])
    result.update(success=True,state="planned" if preview else "applied",written=not preview,
                  files=len(saved["files"]),luaSyntax=dict(Counter(f["luaSyntax"] for f in saved["files"]
                                                                   if "luaSyntax" in f)))
    if preview:
        if pending_file_edit(args):
            return _problem("project_busy")
    else:
        result.update(integrity=saved["integrity"],readback=True,preview=preview_edits(edit,saved))
    return result


def _existing(args, snap, receipt):
    receipt_bytes = io._json_bytes(receipt)
    record = io.strict_json(receipt_bytes)
    if not isinstance(record,dict) or record.get("kind")!="hmi-file-apply" or record.get("success") is not True:
        return _problem("inspect_recovery_receipt")
    digest = record["planHash"]
    if not isinstance(digest,str) or len(digest)!=64 or any(c not in "0123456789abcdef" for c in digest):
        return _problem("invalid_receipt")
    plan_path = receipt.parent/(digest+".plan.json")
    raw = io._json_bytes(plan_path)
    plan = io.strict_json(raw)
    key = snap.entry["projectKey"]
    if (record["project"]!=key or plan["projectKey"]!=key or io.sha(raw)!=digest or
            plan["projectId"]!=snap.documents[snap.manifest]["projectId"] or
            (args.plan_hash is not None and digest!=args.plan_hash)):
        return _problem("receipt_mismatch")
    undone = receipt.with_name(receipt.name+".undone.json")
    info = dict(planHash=digest,revision=snap.revision,written=False)
    if io.regular(undone,exists=False).exists():
        undo = io.read_json(undone)
        if (undo.get("kind")!="hmi-file-undo" or undo.get("planHash")!=digest
                or undo.get("project")!=key or undo.get("success") is not True):
            return _problem("invalid_undo_receipt")
        return dict(info,automaticReplay=False,success=args.action in ("status","undo"),state="undone",
                    projectChanged=snap.revision!=undo["integrity"]["afterRevision"])
    if args.action=="undo":
        edit = SimpleNamespace(command="undo",project=snap.manifest,changes_file=plan_path,receipt=receipt,
                               designer=args.designer)
        if "templateRound" in plan:
            from template_sync import undo_sync
            saved = undo_sync(edit, check, workflow=plan)
        else:
            saved = file_round.edit_round(edit,check)
        if not saved["success"]:
            return _problem("undo_conflict",paths=[c["path"] for c in saved["conflicts"]])
        return dict(success=True,state="undone",written=True,planHash=digest,
                    integrity=saved["integrity"],preview=preview_edits(edit,saved))
    if "templateRound" in plan:
        info["templateRound"] = plan["templateRound"]
    if "changeImpact" in record:
        info["changeImpact"] = record["changeImpact"]
        info["changeImpactRevision"] = record["integrity"]["afterRevision"]
    changed = snap.revision!=record["integrity"]["afterRevision"]
    if args.action!="status":
        if changed:
            return _problem("already_saved_project_changed",**info)
        inputs = Inputs(receipt.parent,snap_from_plan(snap,plan))
        if inputs.stamp!=plan["workflow"]["inputs"]:
            return _problem("already_saved_inputs_changed",**info)
    count = _checks(snap,plan["workflow"]["tasks"])
    snap.verify(snap.hashes)
    result = dict(info,automaticReplay=False,success=True,state="applied",projectChanged=changed,checks=count,readback=True)
    if args.action=="verify-saved":
        from workflow_cycle import verify_saved
        if inputs.work_hash != args.work_hash:
            return _problem("work_changed")
        result["workHash"] = inputs.work_hash
        return verify_saved(args, snap, result, receipt, io.sha(receipt_bytes), record.get("undoSha256"),
                            {**inputs.hashes, plan_path: digest})
    return result


def snap_from_plan(snap,plan):
    # A repeated apply compares worker results to the original input revision.
    return SimpleNamespace(entry=snap.entry,documents=snap.documents,manifest=snap.manifest,revision=plan["revision"])


def run(args):
    root,manifest,_,_ = io.source_root(args.project)
    folder = io.regular(args.work_dir,exists=False)
    if not folder.is_dir() or folder.is_relative_to(root) or folder.is_relative_to(io.SKILL):
        raise ValueError("Choose a dedicated existing work directory outside the project and skill")
    if getattr(args,"repair",False) and args.action!="recover":
        raise ValueError("Only workflow recover accepts --repair")
    if args.action=="verify-saved":
        if not args.work_hash or not args.plan_hash:
            return _problem("pin_saved_work_and_plan")
        if args.designer is None:
            return _problem("designer_required")
    elif getattr(args,"work_hash",None) is not None and args.action!="advance":
        raise ValueError("Only workflow advance and verify-saved accept --work-hash")
    step = getattr(args,"_step_snapshots",None)
    if step is not None and (not isinstance(step,_StepSnapshots) or step.before.manifest != manifest
                             or args.action not in ("prepare","apply")):
        raise ValueError("Expected private snapshots for the current sequence step")
    if args.action=="prepare":
        return _prepare(args,folder,step.before if step is not None else None)
    if args.request or args.requests_file or getattr(args,"goal",None) is not None or getattr(args,"operations_file",None) is not None:
        raise ValueError("Use requests with prepare only")
    if args.action=="advance":
        from workflow_cycle import advance
        return advance(args,folder,manifest)
    receipt = folder/"workflow.receipt.json"
    if args.action=="recover":
        choices = [record for record in (receipt,folder/"workflow.receipt.json.undone.json")
                   if io.regular(record.with_name(record.name+".recovery.json"),exists=False).exists()]
        if len(choices)!=1:
            return _problem("missing_or_ambiguous_journal")
        return io.recover_files(manifest,choices[0],repair=args.repair)
    snap = Snapshot(manifest) if step is None else step.before
    try:
        if step is not None:
            try:
                snap.verify(snap.hashes)
            except ValueError:
                return _problem("stale_workspace")
        if io.regular(receipt,exists=False).exists():
            return _existing(args,snap,receipt)
        if args.action in ("undo","verify-saved"):
            return _problem("not_saved")
        inputs = Inputs(folder,snap)
        if getattr(args,"pinned_work",inputs.work_hash)!=inputs.work_hash:
            return _problem("work_changed")
        if getattr(args,"pinned_inputs",inputs.stamp)!=inputs.stamp:
            return _problem("inputs_changed")
        if args.action=="status" or inputs.pending:
            inputs.verify()
            snap.verify(snap.hashes)
            return dict(success=args.action=="status",state="pending" if inputs.pending else "ready",
                        written=False,revision=snap.revision,waves=inputs.waves,ready=inputs.ready,
                        pending=inputs.pending,unresolved=inputs.unresolved)
        raw = inputs.compile(snap)
        digest = io.sha(raw)
        if args.plan_hash is not None and digest!=args.plan_hash:
            return _problem("plan_changed")
        if args.action=="plan":
            # Use the exact bytes already hashed above. A read-only preview must
            # not depend on creating or removing directories in the workspace.
            return _execute(args,snap,inputs,receipt,None,digest,preview_bytes=raw)
        path = folder/(digest+".plan.json")
        if not path.exists():
            io.write_new(path,raw)
        return _execute(args,snap,inputs,receipt,path,digest,step=step)
    except workflow_merge.Conflict as exc:
        return _problem(exc.code,taskIds=exc.task_ids,path=exc.path)
    except io.TaskError as exc:
        details = {k:v for k,v in exc.details.items() if k in ("taskId","failures","failed","reasons","pending")}
        return _problem(exc.code,**details)
    except (ValueError,KeyError,TypeError,AttributeError,RecursionError):
        return _problem("invalid_workflow_or_edit",nextAction="Check tasks, native operations and expected values.")
