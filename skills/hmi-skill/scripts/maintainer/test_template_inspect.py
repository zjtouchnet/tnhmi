"""Exercise the read-only inheritance view with real native sync state."""
import json
import unittest

import test_template_sync as native
from project_changes import Snapshot
from template_inspect import describe_inheritance


class TemplateInspectTests(unittest.TestCase):
    setUp = native.TemplateTests.setUp
    sync = native.TemplateTests.sync
    snapshot = native.TemplateTests.snapshot

    def inspect(self, kind, identifier, **scope):
        return describe_inheritance(Snapshot(self.root), dict(kind=kind, id=identifier, **scope))

    def widget(self, identifier="title"):
        return self.inspect("widget", identifier, pageId="unit_b")["instance"]

    def test_clean_scope_and_local_changes_before_and_after_native_sync(self):
        self.assertIsNone(self.inspect("page", "overview"))
        self.sync()
        clean = self.inspect("page", "overview")
        self.assertEqual(clean["scope"], "template")
        self.assertEqual(clean["template"]["instanceCount"], 2)
        self.assertEqual([row["pageId"] for row in clean["template"]["instances"]], ["unit_a", "unit_b"])
        self.assertEqual(self.inspect("page", "unit_b"), self.inspect("template", "unit_b"))
        self.assertEqual(self.widget()["widgetStatus"], "inherited")
        self.assertIsNone(self.inspect("device", "local_hmi"))

        page = native.hmi.read_json(self.b)
        native.controls(page)["title"]["props"]["text"] = "PRIVATE_INSTANCE_LABEL"
        native.save(self.b, page)
        self.b.with_suffix(".lua").write_bytes(b"-- PRIVATE_INSTANCE_LUA\n")
        before = self.snapshot()
        fresh = self.widget()
        self.assertEqual(fresh["changedSinceSync"], ["page", "lua"])
        self.assertEqual(fresh["status"], "changed")
        self.assertEqual(fresh["widgetStatus"], "review")
        self.assertEqual(fresh["savedOverridePaths"], [])
        self.assertEqual(before, self.snapshot())

        self.sync()
        title_path = ["page", "widgets", "title", "props", "text"]
        saved = self.widget()
        self.assertEqual(saved["changedSinceSync"], [])
        self.assertEqual(saved["widgetStatus"], "savedOverrides")
        self.assertEqual(saved["savedOverridePaths"], [title_path])
        self.assertEqual(self.widget("pressure_value")["widgetStatus"], "inherited")
        page_info = self.inspect("page", "unit_b")["instance"]
        self.assertEqual(set(map(tuple, page_info["savedOverridePaths"])), {tuple(title_path), ("lua",)})
        encoded = json.dumps(page_info)
        for forbidden in ("PRIVATE_INSTANCE", "2001", "pageSha256", "base", "labels", "points"):
            self.assertNotIn(forbidden, encoded)

        # Paths must round-trip into native restore without translating array positions.
        self.plan["instances"][1]["restore"] = saved["savedOverridePaths"]
        self.assertFalse(self.sync()["pending"])
        self.assertEqual(self.widget()["widgetStatus"], "inherited")
        self.assertEqual(self.inspect("page", "unit_b")["instance"]["savedOverridePaths"], [["lua"]])

    def test_source_changes_and_a_legacy_snapshot(self):
        self.sync()
        self.master.with_suffix(".lua").write_bytes(b"-- altered template\n")
        before = self.snapshot()
        data = self.widget()
        self.assertEqual(data["changedSinceSync"], [])
        self.assertTrue(data["sourceChangedSinceSync"])
        self.assertEqual(data["widgetStatus"], "review")
        self.assertEqual(before, self.snapshot())

        record = self.root / ".tn-ai/templates/unit_b.json"
        old = native.hmi.read_json(record)
        del old["snapshot"]
        native.save(record, old)
        data = self.widget()
        self.assertIsNone(data["changedSinceSync"])
        self.assertEqual(data["status"], "unknown")
        self.assertIn("missing_sync_snapshot", data["warnings"])

    def test_pinned_snapshot_and_inconsistent_baseline(self):
        self.sync()
        pinned = Snapshot(self.root)
        record = self.root / ".tn-ai/templates/unit_b.json"
        old = native.hmi.read_json(record)
        old["base"] = [entry for entry in old["base"] if entry[0] != ["page", "widgets", "title"]]
        native.save(record, old)
        data = describe_inheritance(pinned, dict(kind="widget", pageId="unit_b", id="title"))["instance"]
        self.assertEqual(data["widgetStatus"], "inherited")
        data = self.widget()
        self.assertEqual(data["widgetStatus"], "review")
        self.assertIn("widget_missing_from_baseline", data["warnings"])

    def test_missing_and_inconsistent_native_files(self):
        self.sync()
        self.b.with_suffix(".lua").unlink()
        data = self.widget()
        self.assertEqual(data["changedSinceSync"], ["lua"])
        self.assertIn("instance_lua_missing", data["warnings"])
        self.b.unlink()
        data = self.inspect("template", "unit_b")["instance"]
        self.assertIsNone(data["changedSinceSync"])
        self.assertIn("instance_page_missing", data["warnings"])
        self.master.unlink()
        data = self.inspect("page", "unit_a")["instance"]
        self.assertEqual(data["templatePageId"], "overview")
        self.assertIsNone(data["sourceChangedSinceSync"])
        self.assertIn("template_page_missing", data["warnings"])

        record = self.root / ".tn-ai/templates/unit_a.json"
        old = native.hmi.read_json(record)
        old["projectId"] = "foreign_project"
        old["overrides"] = [["page", "foreignProperty"]]
        native.save(record, old)
        data = self.inspect("page", "unit_a")["instance"]
        self.assertEqual(data["status"], "inconsistent")
        self.assertEqual(data["warnings"], ["project_mismatch"])
        self.assertEqual(data["savedOverridePaths"], [])

    def test_bounds_template_members_and_detects_filename_mismatch(self):
        for number in range(10):
            self.plan["instances"].append(dict(self.plan["instances"][0], pageId=f"unit_extra_{number}"))
        self.sync()
        family = self.inspect("page", "overview")["template"]
        self.assertEqual(family["instanceCount"], 12)
        self.assertEqual(len(family["instances"]), 8)
        self.assertNotIn("savedOverridePaths", family["instances"][0])
        record = self.root / ".tn-ai/templates/unit_a.json"
        extra = record.with_name("unit_other.json")
        extra.write_bytes(record.read_bytes())
        data = self.inspect("page", "unit_a")["instance"]
        self.assertEqual(data["warnings"], ["ambiguous_instance_metadata"])
        sample = self.inspect("page", "overview")["template"]["instances"][0]
        self.assertEqual(sample["warnings"], data["warnings"])
        record.unlink()
        data = self.inspect("page", "unit_a")["instance"]
        self.assertIn("instance_metadata_mismatch", data["warnings"])
        family = self.inspect("page", "overview")["template"]
        self.assertEqual(family["instanceCount"], 11)
        self.assertIn("template_metadata_mismatch", family["warnings"])

    def test_family_reports_differing_source_mappings_without_returning_them(self):
        self.sync()
        self.plan["instances"] = [self.plan["instances"][1]]
        self.plan["labels"] = {"title": "PRIVATE_LABEL_PATTERN {{displayName}}"}
        self.assertFalse(self.sync()["pending"])
        family = self.inspect("page", "overview")["template"]
        self.assertEqual(family["warnings"], ["template_mappings_differ"])
        self.assertNotIn("PRIVATE_LABEL_PATTERN", json.dumps(family))


if __name__ == "__main__":
    unittest.main(verbosity=2)
