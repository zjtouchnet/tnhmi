"""One private folder per user request. Only explicitly enrolled saves belong to it."""
from datetime import datetime, timezone
import json
from types import SimpleNamespace
import uuid

import hmi_tasks as io


def _digest(data):
    return io.sha(data) if data is not None else None


def _read(path):
    return path.read_bytes() if io.regular(path,exists=False).exists() else None


class RequestHistory:
    def __init__(self, project, directory):
        self.root,self.manifest,self.pages,self.devices = io.source_root(project)
        self.folder = io.regular(directory,exists=False)
        if (not self.folder.is_dir() or self.folder.is_relative_to(self.root)
                or self.folder.is_relative_to(io.SKILL)):
            raise ValueError("Use a dedicated existing request directory outside the project and skill")
        self.project = io.project_key(self.manifest)
        self.manifest_bytes = self.manifest.read_bytes()
        self.project_id = io.strict_json(self.manifest_bytes)["projectId"]
        self.output = self.folder/"request.undone.json"
        self.batches = []
        self.inputs = {}
        self.head = None
        self.id = None
        for index,path in enumerate(sorted(self.folder.glob("*.receipt.json")),1):
            if path.name != f"{index:04}.receipt.json":
                raise ValueError("Missing or unexpected receipt in request history")
            raw = io.regular(path).read_bytes()
            record = io.strict_json(raw)
            tag = record.get("request",{})
            if not isinstance(tag,dict) or not isinstance(tag.get("id"),str):
                raise ValueError("Expected a grouped request receipt")
            if index == 1:
                self.id = uuid.UUID(hex=tag["id"]).hex
            if (not record.get("success") or record.get("project") != self.project
                    or record.get("kind") not in ("hmi-file-apply","hmi-template-sync")
                    or tag != self.tag()):
                raise ValueError("Request order, receipt or project changed")
            self.head = self.inputs[path] = io.sha(raw)
            if record["kind"] == "hmi-file-apply":
                self.inputs[self.plan(index)] = record["planHash"]
            if record.get("undoSha256"):
                self.inputs[path.with_name(path.name+".undo.json")] = record["undoSha256"]
            self.batches.append((path,record))
        self.undone = self.output.exists()
        if self.undone:
            raw = io.regular(self.output).read_bytes()
            receipt = io.strict_json(raw)
            self.inputs[self.output] = io.sha(raw)
            if (not receipt.get("success") or receipt.get("kind") != "hmi-request-undo"
                    or receipt.get("project") != self.project or receipt.get("head") != self.head):
                raise ValueError("Unexpected request undo receipt")

    def plan(self,index):
        return self.folder/f"{index:04}.plan.json"

    def tag(self):
        return dict(id=self.id,projectId=self.project_id,index=len(self.batches)+1,previous=self.head)

    def verify(self,*,allow_undone=False):
        if self.undone != self.output.exists() or (self.undone and not allow_undone):
            raise ValueError("This request has already been undone")
        if _read(self.manifest) != self.manifest_bytes:
            raise ValueError("Project manifest changed during request preparation")
        if len(list(self.folder.glob("*.receipt.json"))) != len(self.batches):
            raise ValueError("Request history changed during preparation")
        for path,digest in self.inputs.items():
            if _digest(_read(path)) != digest:
                raise ValueError("Missing or changed request evidence: "+path.name)

    def enroll(self,args):
        if self.undone or len(self.batches) >= 9999:
            raise ValueError("This request cannot accept another batch")
        index = len(self.batches)+1
        if args.command == "apply" and io.regular(args.changes_file) != self.plan(index):
            raise ValueError("Use the next plan in this request folder: "+self.plan(index).name)
        self.id = self.id or uuid.uuid4().hex
        args.receipt = self.folder/f"{index:04}.receipt.json"
        args.journal = self

    def describe(self,details=False):
        # Only report confirmed revisions and native object IDs. Never expose
        # parameter values, source text or free-form prompts in public history.
        latest, outside, rows = {}, set(), []
        for _,record in self.batches:
            batch = dict(index=record["request"]["index"],kind=record["kind"],
                         utc=record.get("utc"),fileCount=len(record["files"]))
            if record.get("baselineUpdates"):
                batch["templateBaselineCount"] = len(record["baselineUpdates"])
            if details:
                batch["files"] = []
            for row in record["files"]:
                name = row["path"]
                if name in latest and latest[name] != row["before"]:
                    outside.add(name)
                latest[name] = row["after"]
                if details:
                    batch["files"].append({k:row[k] for k in ("path","before","after","changes",
                                            "addedWidgetIds","removedWidgetIds","luaSyntax") if k in row})
            rows.append(batch)
        changed = []
        evidence = []
        if not self.undone:
            for path,digest in self.inputs.items():
                if _digest(_read(path)) != digest:
                    evidence.append(path.name)
            for name,digest in latest.items():
                file = io.target_path(self.root,self.manifest,self.pages,self.devices,name,exists=False)
                if _digest(_read(file)) != digest:
                    changed.append(name)
        return dict(success=True,kind="hmi-request-history",project=self.project,requestId=self.id,
                    state="undone" if self.undone else "saved" if rows else "empty",
                    batches=rows,files=sorted(latest),changedBetweenBatches=sorted(outside),
                    changedSinceLastSave=sorted(changed),missingOrChangedEvidence=evidence,
                    nextPlan=None if self.undone or evidence else self.plan(len(rows)+1).name,
                    scope="Enrolled source edits only. Other file changes have unknown authorship.")

    def handoff(self):
        """Export revision hints only. Do not copy private plans or infer who wrote a file."""
        if not self.batches:
            raise ValueError("No saved request to hand off")
        self.verify(allow_undone=True)
        files = {}
        for _,record in self.batches:
            for row in record["files"]:
                name = row["path"]
                io.target_path(self.root,self.manifest,self.pages,self.devices,name,exists=False)
                item = files.setdefault(name,dict(path=name,after=row["before"],saves=0,changedBetweenBatches=False))
                item["changedBetweenBatches"] |= item["after"] != row["before"]
                item["after"] = row["after"]
                item["saves"] += 1
        if self.undone:
            for row in io.read_json(self.output)["files"]:
                files[row["path"]]["after"] = row["after"]
        summary = dict(kind="hmi-source-handoff",schemaVersion=1,projectId=self.project_id,
                       requestId=self.id,state="undone" if self.undone else "saved",
                       batchCount=len(self.batches),files=list(files.values()))
        raw = (json.dumps(summary,ensure_ascii=False,indent=2)+"\n").encode("utf-8")
        if len(raw)>512*1024 or any(len(name.encode("utf-8"))>1024 for name in files):
            raise ValueError("Request exceeds the portable handoff limit")
        folder = io.regular(self.root/".tn-ai",exists=False)
        path = folder/"source-handoff.json"
        old = _read(path)
        if old is not None:
            existing = io.strict_json(old)
            if (existing.get("kind") != summary["kind"] or existing.get("schemaVersion") != 1
                    or existing.get("projectId") != self.project_id):
                raise ValueError("Preserve unrelated handoff data")
        result = dict(success=True,kind="hmi-handoff-export",requestId=self.id,state=summary["state"],
                      fileCount=len(files),written=raw!=old,automaticReplay=False)
        if raw == old:
            return result
        folder.mkdir(exist_ok=True)
        receipt = self.folder/("handoff-"+uuid.uuid4().hex+".json")
        target = (path,old,raw,dict(path=path.relative_to(self.root).as_posix(),expectedSha256=_digest(old)))
        return io.commit_files(self.root,[target],receipt,round_result=result,
                               preflight=lambda:self.verify(allow_undone=True))


class _Undo:
    """Compute all inverse edits against one in-memory version of each source."""
    def __init__(self):
        self.initial = {}
        self.staged = {}
        self.home_pages = []
        self.relocated = set()

    def read(self,path):
        if path not in self.initial:
            self.initial[path] = _read(path)
        return self.staged.get(path,self.initial[path])

    def capture(self,targets,result):
        for path,old,new,_ in targets:
            if old != self.read(path):
                raise ValueError("Inconsistent undo revision: "+path.name)
            self.staged[path] = new
        return result


def undo_request(journal,validate):
    from file_round import edit_round, _home_pages, _page_set
    from template_sync import undo_sync, validate_restoration
    journal.verify()
    if not journal.batches:
        raise ValueError("No saved batches in this request")
    batch = _Undo()
    for path,record in reversed(journal.batches):
        index = record["request"]["index"]
        args = SimpleNamespace(project=journal.manifest,receipt=path,command="undo",
                               changes_file=journal.plan(index))
        if record["kind"] == "hmi-file-apply":
            result = edit_round(args,validate,batch=batch)
        else:
            result = undo_sync(args,validate,batch=batch)
        if not result["success"]:
            return dict(success=False,written=False,conflicts=result["conflicts"],batch=index)
    targets,files = [],[]
    for path,new in batch.staged.items():
        old = batch.initial[path]
        if old == new:
            continue
        name = path.relative_to(journal.root).as_posix()
        targets.append((path,old,new,dict(path=name,expectedSha256=_digest(old))))
        if path.parent != journal.root/".tn-ai"/"templates":
            item = dict(path=name,before=_digest(old),after=_digest(new))
            if path == journal.manifest and batch.home_pages:
                code = io.strict_json(new)["homePageId"]
                page = batch.home_pages[-1][0][code]
                if code in batch.relocated:
                    page = next((p for p, data in batch.staged.items()
                                 if data is not None and p.suffix == ".tui" and p.stem == code), page)
                item.update(homePageId=code, homePagePaths={code:page.relative_to(journal.root).as_posix()},
                            homePageSha256=_digest(batch.read(page)))
            files.append(item)
    page_set = None
    def preflight():
        nonlocal page_set
        from project_monitoring import copy_history_warnings
        page_set = _page_set(journal.manifest, targets)
        checked = validate_restoration(journal.manifest,batch.staged,validate,relocated=batch.relocated)
        copy_history_warnings(result, checked)
        verify_inputs()
    def verify_inputs():
        journal.verify()
        if page_set is not None and _page_set(journal.manifest, targets) != page_set:
            raise ValueError("Page set changed during request undo")
        for pages, visible, absent in batch.home_pages:
            if _home_pages(journal.root / journal.pages, pages, visible, absent) != pages:
                raise ValueError("Startup page location changed during request undo")
        for path,data in batch.initial.items():
            if _read(path) != data:
                raise ValueError("Source changed during request undo: "+path.name)
    result = dict(kind="hmi-request-undo",success=True,project=journal.project,requestId=journal.id,
                  head=journal.head,batchCount=len(journal.batches),files=files,
                  utc=datetime.now(timezone.utc).isoformat(),automaticReplay=False)
    return io.commit_files(journal.root,targets,journal.output,round_result=result,preflight=preflight,
                           verify_inputs=verify_inputs, manifest_path=journal.manifest,
                           expected_revision=getattr(batch, "relink_revision", None))
