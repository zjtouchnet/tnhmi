"""Public CLI integration for shared pages, AI edits and manual overrides."""
import json
import unittest

import test_project_objects as base


def edit(text):
    return dict(target=dict(kind="widget", pageId="overview", id="title"), set=dict(text=text))


def family(**extra):
    return dict(id="group", op="template.sync", target=dict(kind="page", id="overview"), **extra)


def first():
    points = dict(pressure="1001", command="1002")
    return family(sources=points, edits=[edit("Shared A")], instances=[
        dict(pageId=name, create=True, points=points.copy()) for name in ("unit_a", "unit_b")])


def title(path):
    return next(w for w in json.loads(path.read_bytes())["widgets"] if w["widgetId"] == "title")["props"]["text"]


class TemplateRoundTests(unittest.TestCase):
    setUp = base.ProjectObjects.setUp
    snapshot = base.ProjectObjects.snapshot
    run_cli = base.ProjectObjects.run_cli
    flow = base.ProjectObjects.flow
    prepare = base.ProjectObjects.prepare

    def new(self, name):
        self.work = self.root / name
        self.work.mkdir()

    def start(self, op):
        rev = self.run_cli("objects")["revision"]
        return self.prepare(rev, [op])["workHash"]

    def apply(self, op):
        before = self.snapshot()
        digest = self.start(op)
        plan = self.flow("plan")
        self.assertEqual(before, self.snapshot())
        saved = self.flow("advance", "--work-hash", digest)
        self.assertTrue(saved["readback"])
        self.assertEqual(saved["planHash"], plan["planHash"])
        return saved

    def test_master_instances_and_selective_restore(self):
        self.assertEqual(self.apply(first())["files"], 7)
        a, b = [self.page.with_name(name+".tui") for name in ("unit_a", "unit_b")]
        self.assertEqual([title(p) for p in (self.page, a, b)], ["Shared A"]*3)
        self.assertEqual(self.run_cli("objects", "--kind", "page", "--id", "overview")["items"][0]
                         ["inheritance"]["template"]["instanceCount"], 2)
        ui = json.loads(b.read_bytes())
        widget = next(w for w in ui["widgets"] if w["widgetId"] == "title")
        widget.update(x=52)
        widget["props"]["text"] = "Private B"
        base.put(b, ui)
        b.with_suffix(".lua").write_bytes(b"-- local B\n")
        manual = self.snapshot()
        self.new("changes")
        result = self.apply(family(edits=[edit("Shared B")]))
        self.assertTrue(result["templateRound"]["allRequestedResolved"])
        self.assertEqual([title(p) for p in (self.page, a, b)], ["Shared B", "Shared B", "Private B"])
        self.assertEqual(b.with_suffix(".lua").read_bytes(), b"-- local B\n")
        saved = self.snapshot()
        field = ["page","widgets","title","props","text"]
        info = self.run_cli("objects", "--kind", "widget", "--page", "unit_b", "--id", "title")
        row = info["items"][0]["inheritance"]["instance"]
        self.assertIn(field, row["savedOverridePaths"])
        self.new("restore")
        self.apply(family(overrides=[dict(pageId="unit_b", restore=[field])]))
        self.assertEqual(title(b), "Shared B")
        self.assertEqual(next(w for w in json.loads(b.read_bytes())["widgets"] if w["widgetId"]=="title")["x"],52)
        self.flow("undo")
        self.assertEqual(self.snapshot(), saved)
        self.work = self.root / "changes"
        self.flow("undo")
        self.assertEqual(self.snapshot(), manual)

    def test_partial_followed_by_retry_idempotence_and_undo(self):
        op = first()
        del op["instances"][1]["points"]["command"]
        digest = self.start(op)
        saved = self.flow("advance", "--work-hash", digest)
        self.assertTrue(saved["saved"])
        self.assertEqual(saved["state"], "partial")
        self.assertEqual(saved["templateRound"]["pending"][0]["pageId"], "unit_b")
        self.assertFalse(self.page.with_name("unit_b.tui").exists())
        partial = self.snapshot()
        replay = self.flow("advance", "--work-hash", digest)
        self.assertEqual(replay["state"], "partial")
        self.assertFalse(replay["written"])
        self.new("retry")
        self.assertTrue(self.apply(first())["templateRound"]["allRequestedResolved"])
        complete = self.snapshot()
        self.new("noop")
        self.assertEqual(self.apply(family())["state"], "unchanged")
        self.assertEqual(complete, self.snapshot())
        self.work = self.root / "retry"
        self.flow("undo")
        self.assertEqual(self.snapshot(), partial)
        self.work = self.root / "job"
        self.flow("undo")
        self.assertEqual(self.snapshot(), self.before)
        self.assertFalse(self.flow("undo")["written"])

    def test_all_pending_and_wrong_scope_never_edit_master(self):
        op = first()
        for instance in op["instances"]:
            instance["points"] = {}
        self.start(op)
        failure = self.flow("plan", ok=False)
        self.assertEqual(failure["code"], "template_pending")
        self.assertEqual(len(failure["pending"]), 2)
        self.new("scope")
        op = first()
        op["edits"] = [dict(target=dict(kind="point",deviceId="0",id="1001"),set=dict(description="No"))]
        result = self.prepare(self.run_cli("objects")["revision"], [op], ok=False)
        self.assertEqual(result["code"], "wrong_template_scope")
        self.assertEqual(self.before, self.snapshot())

    def test_adopt_compares_against_original_master_before_inline_edit(self):
        page = self.page.with_name("prior.tui")
        document = json.loads(self.page.read_bytes())
        document["ui_code"] = "prior"
        next(w for w in document["widgets"] if w["widgetId"] == "title")["x"] = 54
        base.put(page, document)
        page.with_suffix(".lua").write_bytes(self.page.with_suffix(".lua").read_bytes())
        initial = self.snapshot()
        op = first()
        op["instances"] = [dict(pageId="prior", adopt=True, points=op["sources"])]
        self.apply(op)
        self.assertEqual(title(page), "Shared A")
        self.assertEqual(next(w for w in json.loads(page.read_bytes())["widgets"] if w["widgetId"]=="title")["x"],54)
        self.flow("undo")
        self.assertEqual(initial, self.snapshot())

    def test_manual_changes_while_pending_and_after_commit(self):
        digest = self.start(first())
        self.page.write_bytes(self.page.read_bytes()+b"\n")
        before = self.snapshot()
        self.assertEqual(self.flow("advance","--work-hash",digest,ok=False)["code"],"stale_workspace")
        self.assertEqual(before, self.snapshot())
        self.new("fresh")
        self.apply(first())
        page = self.page.with_name("unit_b.tui")
        page.write_bytes(page.read_bytes()+b"\n")
        modified = self.snapshot()
        self.assertEqual(self.flow("undo",ok=False)["code"],"undo_conflict")
        self.assertEqual(self.snapshot(), modified)


if __name__ == "__main__":
    unittest.main()
