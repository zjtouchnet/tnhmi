"""Exercise index repair with pinned sources and the native staged verifier."""

from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from test_project_changes import build, put
import file_round
import hmi_tasks as io
from project_changes import Snapshot
from workflow_checks import evaluate
from workflow_merge import merge
from workflow_repair import repair


TEXT = ["props", "text"]


def replace(index, old, new, parts=TEXT):
    return dict(op="replace", pathComponents=["widgets", index, *parts], oldValue=old, newValue=new)


def anchor(new, *, page="Home", widget="description_label", parts=TEXT):
    return dict(kind="widget", pageId=page, widgetId=widget, pathComponents=list(parts), equals=new)


class WorkflowRepairTests(unittest.TestCase):
    def setUp(self):
        owner = tempfile.TemporaryDirectory()
        self.addCleanup(owner.cleanup)
        self.site = Path(owner.name).resolve() / "line"
        self.entry = build(self.site)
        self.page = self.site / "pages/home.tui"
        self.document = io.read_json(self.page)
        self.old = self.document["widgets"][1]["props"]["text"]
        self.new = "新文案"
        self.snapshot = Snapshot(self.entry)

    def capture(self):
        put(self.page, self.document)
        self.snapshot = Snapshot(self.entry)

    def task(self, changes=None, checks=None, *, name="label", **file_fields):
        checks = [anchor(self.new)] if checks is None else checks
        changes = [replace(0, self.old, self.new)] if changes is None else changes
        return dict(id=name, checks=deepcopy(checks), acceptance=deepcopy(checks), files=[dict(
            dict(path="pages/home.tui", expectedSha256=self.snapshot.hashes[self.page], changes=changes),
            **file_fields)])

    def assert_unchanged(self, *tasks):
        self.assertEqual(repair(self.snapshot, list(tasks)), (list(tasks), []))

    def test_shifted_index_passes_the_real_staged_check_without_writing(self):
        original = self.page.read_bytes()
        tasks = [self.task()]
        saved_tasks = deepcopy(tasks)
        before = deepcopy(self.snapshot.documents)
        with self.assertRaisesRegex(ValueError, "oldValue precondition"):
            file_round._json_patch(original, tasks[0]["files"][0]["changes"], False, None)
        corrected, fixes = repair(self.snapshot, tasks)
        self.assertEqual(fixes, [dict(taskId="label", path="pages/home.tui", fromIndex=0, toIndex=1,
                                      widgetId="description_label")])
        expected = deepcopy(tasks)
        expected[0]["files"][0]["changes"][0]["pathComponents"][1] = 1
        self.assertEqual(corrected, expected)
        self.assertEqual(tasks, saved_tasks)
        self.assertEqual(self.snapshot.documents, before)
        self.assertIsNot(corrected[0]["acceptance"], tasks[0]["acceptance"])
        merged = merge(corrected)
        staged, _ = file_round._json_patch(original, merged[0]["changes"], False, None)
        self.assertTrue(evaluate(self.snapshot, corrected, {self.page: staged})[0]["passed"])
        self.assertEqual(io.strict_json(staged)["widgets"][0], self.document["widgets"][0])
        self.assertEqual(self.page.read_bytes(), original)
        self.assertEqual(repair(self.snapshot, corrected), (corrected, []))

    def test_equal_old_values_do_not_hide_the_wrong_widget(self):
        self.document["widgets"][0]["props"]["text"] = self.old
        self.capture()
        corrected, fixes = repair(self.snapshot, [self.task()])
        self.assertEqual(len(fixes), 1)
        self.assertEqual(corrected[0]["files"][0]["changes"][0]["pathComponents"], ["widgets", 1, *TEXT])

    def test_positive_index_beyond_current_array_can_be_repaired(self):
        corrected, fixes = repair(self.snapshot, [self.task([replace(15, self.old, self.new)])])
        self.assertEqual(fixes[0]["fromIndex"], 15)
        self.assertEqual(corrected[0]["files"][0]["changes"][0]["pathComponents"][1], 1)

    def test_checks_do_not_authorize_a_repair_and_anchors_belong_to_their_tasks(self):
        unanchored = self.task()
        unanchored.pop("acceptance")
        self.assert_unchanged(unanchored, dict(id="other", files=[], acceptance=[anchor(self.new)]))
        self.assert_unchanged(dict(unanchored, acceptance=[dict(kind="widget", pageId="Home",
                                                               widgetId="description_label")]))

    def test_requires_exact_source_old_value_anchor_type_and_property_path(self):
        cases = (
            self.task(expectedSha256="0" * 64),
            self.task(path="Pages/Home.tui"),
            self.task([replace(0, "stale old", self.new)]),
            self.task([replace(0, self.old, self.new)], [anchor("different new")]),
            self.task([replace(0, self.old, self.new)], [anchor(self.new, parts=["text"])]),
            self.task([replace(0, self.old, self.new)], [anchor(self.new, page="other")]),
            self.task([replace(0, self.old, self.new)], [anchor(self.new, widget="missing")]),
            self.task([replace(0, self.old, self.old)], [anchor(self.old)]),
            self.task([replace(True, self.old, self.new)]),
        )
        for task in cases:
            with self.subTest(task=task):
                self.assert_unchanged(task)
        parts = ["props", "number"]
        self.document["widgets"][1]["props"]["number"] = 1
        self.capture()
        self.assert_unchanged(self.task([replace(0, True, 2, parts)], [anchor(2, parts=parts)]))
        self.assert_unchanged(self.task([replace(0, 1, 2, parts)], [anchor(2.0, parts=parts)]))

    def test_declared_widget_type_and_non_widget_edits_cannot_be_retargeted(self):
        page_property = dict(op="replace", pathComponents=["displayName"], oldValue="首页", newValue=self.new)
        widget_type = ["widgetType"]
        self.assert_unchanged(self.task([page_property]),
                              self.task([replace(0, "label", "button", widget_type)],
                                        [anchor("button", parts=widget_type)], name="widget-type"))

    def test_duplicate_page_widget_and_competing_anchors_are_ambiguous(self):
        self.document["widgets"][0]["props"]["text"] = self.old
        self.capture()
        self.assert_unchanged(self.task(checks=[anchor(self.new), anchor(self.new, widget="title_label")]))
        self.document["widgets"].append(dict(self.document["widgets"][1], widgetId="DESCRIPTION_LABEL"))
        self.capture()
        self.assert_unchanged(self.task())
        self.document["widgets"].pop()
        put(self.page.with_name("duplicate.tui"), dict(self.document, ui_code="HOME"))
        self.capture()
        self.assert_unchanged(self.task())

    def test_structure_change_or_colliding_destination_blocks_repair(self):
        move = replace(0, self.old, self.new)
        structure = dict(op="removeWidget", widgetId="title_label")
        self.assert_unchanged(self.task([move, structure]))
        self.assert_unchanged(self.task(), self.task([structure], [], name="structural"))
        another_edit = replace(1, self.old, "other new text")
        self.assert_unchanged(self.task(), self.task([another_edit], [], name="unanchored"))
        self.assert_unchanged(self.task(), self.task([replace(4, self.old, self.new)], name="collision"))


if __name__ == "__main__":
    unittest.main()
