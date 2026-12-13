"""Build captured template plans and exercise them with native synchronization."""

from copy import deepcopy
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_template_sync import SCRIPTS, controls, hmi, save

import hmi_tasks as io
from object_catalog import Catalog
from project_changes import Snapshot
from template_operations import build_plan
import template_sync


class TemplateOperationTests(unittest.TestCase):
    def setUp(self):
        owner = tempfile.TemporaryDirectory()
        self.addCleanup(owner.cleanup)
        self.folder = Path(owner.name).resolve()
        self.root = self.folder / "project"
        shutil.copytree(SCRIPTS.parent / "assets/examples/local-monitoring", self.root)
        self.pages = self.root / "pages"
        self.master = self.pages / "overview.tui"
        self.saved = self.root / ".tn-ai/templates"
        self.sources = dict(pressure="1001", command="1002")
        self.labels = dict(title="{{displayName}}")
        self.count = 0

    def capture(self):
        snapshot = Snapshot(self.root)
        return snapshot, Catalog(snapshot)

    def operation(self, **fields):
        return {**dict(id="sync", op="template.sync", target=dict(kind="page", id="overview")), **fields}

    def build(self, **fields):
        return build_plan(*self.capture(), self.operation(**fields))

    def sync(self, plan):
        self.count += 1
        path = self.folder / "plan.json"
        save(path, plan)
        return template_sync.sync(SimpleNamespace(project=self.root, changes_file=path, dry_run=False,
                                                  receipt=self.folder / f"receipt-{self.count}.json"), hmi.check)

    def page(self, name, **fields):
        path = self.pages / f"{name}.tui"
        save(path, dict(hmi.read_json(self.master), ui_code=name, **fields))
        return path

    def register(self, *page_ids):
        return self.sync(self.build(sources=self.sources, labels=self.labels, instances=[
            dict(pageId=name, create=True, points=self.sources) for name in page_ids]))

    def test_identity_and_mapping_come_only_from_snapshot(self):
        self.register("Unit_A")
        snapshot, catalog = self.capture()
        before = deepcopy(snapshot.documents)
        operation = self.operation(sources=self.sources, labels=self.labels,
                                   edits=[dict(target=dict(kind="page", id="overview"), set=dict(displayName="新模板"))])
        original = deepcopy(operation)
        record_path = self.saved / "unit_a.json"
        save(record_path, dict(hmi.read_json(record_path), points=dict(pressure="wrong")))
        with (patch.object(Path, "resolve", side_effect=AssertionError("resolved a live path")),
              patch.object(Path, "stat", side_effect=AssertionError("read live metadata")),
              patch.object(Path, "open", side_effect=AssertionError("opened a live file"))):
            plan = build_plan(snapshot, catalog, operation)
        self.assertEqual(plan, dict(projectId=before[snapshot.manifest]["projectId"],
                                    projectKey=snapshot.entry["projectKey"], template="overview",
                                    sources=self.sources, labels=self.labels,
                                    instances=[dict(pageId="Unit_A", displayName="Unit_A", points=self.sources)]))
        plan["sources"]["pressure"] = "changed"
        plan["instances"][0]["points"]["command"] = "changed"
        self.assertEqual(snapshot.documents, before)
        self.assertEqual(operation, original)

    def test_native_partial_sync_creates_ready_instance(self):
        instances = [dict(pageId="unit_a", create=True, points=self.sources),
                     dict(pageId="unit_b", create=True),
                     dict(pageId="unit_c", create=True, points=dict(pressure="missing", command="1002"))]
        result = self.sync(self.build(sources=self.sources, instances=instances))
        self.assertTrue(result["success"])
        self.assertFalse(result["allRequestedResolved"])
        self.assertEqual([row["pageId"] for row in result["instances"]], ["unit_a"])
        self.assertEqual([row["pageId"] for row in result["pending"]], ["unit_b", "unit_c"])
        self.assertIn("missing:", result["pending"][0]["reason"])
        self.assertIn("Unresolved point", result["pending"][1]["reason"])
        self.assertTrue((self.pages / "unit_a.tui").is_file())
        self.assertFalse((self.pages / "unit_b.tui").exists())
        self.assertFalse((self.pages / "unit_c.tui").exists())

    def test_saved_mappings_and_one_page_restore(self):
        self.register("unit_a", "unit_b")
        for page_id in ("unit_a", "unit_b"):
            path = self.pages / (page_id + ".tui")
            current = hmi.read_json(path)
            controls(current)["title"]["props"]["text"] = "单机标题"
            save(path, current)
        restore = [["page", "widgets", "title", "props", "text"]]
        plan = self.build(overrides=[dict(pageId="unit_b", restore=restore)])
        self.assertNotIn("restore", plan["instances"][0])
        self.assertEqual(plan["instances"][1]["restore"], restore)
        self.assertTrue(self.sync(plan)["success"])
        for page_id, title in (("unit_a", "单机标题"), ("unit_b", "unit_b")):
            current = hmi.read_json(self.pages / (page_id + ".tui"))
            self.assertEqual(controls(current)["title"]["props"]["text"], title)
        self.assertTrue(all("restore" not in spec for spec in self.build()["instances"]))

    def test_exact_page_and_template_ownership(self):
        self.page("Standalone")
        self.register("unit_a")
        self.page("other_master")
        self.sync(self.build(target=dict(kind="page", id="other_master"), sources=self.sources,
                             instances=[dict(pageId="other_instance", create=True, points=self.sources)]))
        checks = [
            (dict(target=dict(kind="page", id="Overview")), "exact target"),
            (dict(target=dict(kind="page", id="unit_a")), "not an instance"),
            (dict(instances=[dict(pageId="Standalone")]), "explicit adopt"),
            (dict(instances=[dict(pageId="standalone", adopt=True)]), "exact native page ID"),
            (dict(instances=[dict(pageId="other_instance", adopt=True)]), "belongs to another template"),
            (dict(instances=[dict(pageId="other_master", adopt=True)]), "template source"),
            (dict(instances=[dict(pageId="fresh", create=True), dict(pageId="Fresh", create=True)]), "repeated"),
            (dict(overrides=[dict(pageId="UNIT_A", restore=[["lua"]])]), "existing selected instance"),
        ]
        for fields, message in checks:
            with self.subTest(fields=fields), self.assertRaisesRegex(io.TaskError, message):
                self.build(**fields)
        result = self.sync(self.build(sources=self.sources, instances=[
            dict(pageId="Standalone", adopt=True, points=self.sources)]))
        self.assertTrue(result["success"])
        self.assertTrue((self.saved / "standalone.json").is_file())

    def test_saved_mapping_cannot_change_without_explicit_scope(self):
        self.register("unit_a", "unit_b")
        with self.assertRaisesRegex(io.TaskError, "explicit instance plan"):
            self.build(sources=dict(pressure="1002"))
        with self.assertRaisesRegex(io.TaskError, "explicit instance plan"):
            self.build(labels={})
        record = self.saved / "unit_b.json"
        save(record, dict(hmi.read_json(record), labels={}))
        with self.assertRaisesRegex(io.TaskError, "different mappings"):
            self.build()
        with self.assertRaisesRegex(io.TaskError, "different mappings"):
            self.build(instances=[dict(pageId="unit_a")])
        plan = self.build(sources=self.sources, labels=self.labels,
                          instances=[dict(pageId="unit_b", points=self.sources)])
        self.assertEqual([spec["pageId"] for spec in plan["instances"]], ["unit_b"])
        self.assertTrue(self.sync(plan)["success"])
        self.assertEqual(self.build()["labels"], self.labels)

    def test_explicit_subset_preserves_previously_saved_names_labels_and_points(self):
        device_path = self.root / "device/local_hmi.json"
        device = hmi.read_json(device_path)
        device["points"] += [dict(point, pointId=str(2001 + i), name=point["name"] + "_b", address=str(20 + i * 2))
                             for i, point in enumerate(device["points"])]
        save(device_path, device)
        mapped = dict(pressure="2001", command="2002")
        self.sync(self.build(sources=self.sources, labels=self.labels, instances=[
            dict(pageId="unit_b", create=True, displayName="二号机", points=mapped)]))
        plan = self.build(instances=[dict(pageId="unit_b"), dict(pageId="unit_c", create=True)])
        self.assertEqual(plan["sources"], self.sources)
        self.assertEqual(plan["labels"], self.labels)
        self.assertEqual(plan["instances"][0], dict(pageId="unit_b", displayName="二号机", points=mapped))
        self.assertEqual(plan["instances"][1]["points"], {})
        result = self.sync(plan)
        self.assertEqual([row["pageId"] for row in result["pending"]], ["unit_c"])
        self.assertEqual(hmi.read_json(self.saved / "unit_b.json")["points"], mapped)
        self.assertEqual(controls(hmi.read_json(self.pages / "unit_b.tui"))["title"]["props"]["text"], "二号机")

    def test_invalid_plan_shapes_and_orphaned_lua_are_rejected(self):
        (self.pages / "orphan.lua").write_text("-- orphan", encoding="utf-8")
        invalid = [
            dict(projectKey="supplied"),
            dict(sources={"displayName": "1001"}),
            dict(sources=dict(pressure=False)),
            dict(labels=dict(title=["text"])),
            dict(instances=[]),
            dict(instances=[dict(pageId="fresh", create=1)]),
            dict(instances=[dict(pageId="fresh", create=True, adopt=True)]),
            dict(instances=[dict(pageId="fresh", create=True, folder="other")]),
            dict(instances=[dict(pageId="fresh", create=True, points=dict(pressure={"guess": "1001"}))]),
            dict(instances=[dict(pageId="fresh", create=True, restore=[["page", "widgets", 0]])]),
            dict(instances=[dict(pageId="fresh", create=True, restore=[["lua"]])]),
            dict(instances=[dict(pageId="orphan", create=True)]),
        ]
        for fields in invalid:
            with self.subTest(fields=fields), self.assertRaises(io.TaskError):
                self.build(**fields)


if __name__ == "__main__":
    unittest.main()
