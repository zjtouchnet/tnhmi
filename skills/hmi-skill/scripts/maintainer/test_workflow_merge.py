"""Exercise ordered native-plan merging without opening a project."""

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from file_round import _json_patch
from workflow_merge import Conflict, merge


BASELINE = "1" * 64
PAGE = "pages/Status.tui"
LUA = "pages/Status.lua"


def replace(path, old="before", new="after"):
    return dict(op="replace", pathComponents=path, oldValue=old, newValue=new)


def file(name, *changes, baseline=BASELINE):
    return dict(path=name, expectedSha256=baseline, changes=list(changes))


def task(name, *files):
    return dict(id=name, files=list(files))


class WorkflowMergeTests(unittest.TestCase):
    def conflict(self, tasks, code, owners, path):
        with self.assertRaises(Conflict) as raised:
            merge(tasks)
        self.assertEqual((raised.exception.code, raised.exception.task_ids, raised.exception.path),
                         (code, owners, path))
        return raised.exception

    def test_order_type_and_input_independence_with_native_json_patch(self):
        first = replace(["widgets", 0, "props", "text"], "旧", "新")
        second = replace(["widgets", 0, "props", "on"], 0, True)
        third = replace(["meta.width"], 1, 2)
        tasks = [task("z-first", file(PAGE, first), file("simulation.json", replace(["enabled"]))),
                 task("a-second", file(PAGE, second, deepcopy(first), third))]
        original = deepcopy(tasks)
        merged = merge(tasks)
        self.assertEqual(merged, [file(PAGE, first, second, third), tasks[0]["files"][1]])
        raw = json.dumps({"widgets": [{"props": {"text": "旧", "on": 0}}], "meta.width": 1}).encode()
        patched, _ = _json_patch(raw, merged[0]["changes"], False, None)
        result = json.loads(patched)
        self.assertEqual(result, {"widgets": [{"props": {"text": "新", "on": True}}], "meta.width": 2})
        self.assertIs(result["widgets"][0]["props"]["on"], True)
        merged[0]["changes"][0]["pathComponents"].append("unrelated")
        self.assertEqual(tasks, original)

    def test_identical_path_requires_typed_values_and_hides_payload(self):
        old = "private-old"
        a = task("a", file(PAGE, replace(["value"], old, False)))
        for value in (0, 0.0, "private-new"):
            with self.subTest(value=value):
                b = task("b", file(PAGE, replace(["value"], old, value)))
                error = self.conflict([a, b], "overlapping_changes", ["a", "b"], PAGE)
                self.assertNotIn("private", str(error))
        b = task("b", file(PAGE, replace(["value"], "different precondition", False)))
        self.conflict([a, b], "overlapping_changes", ["a", "b"], PAGE)
        extra = task("extra", file(PAGE, replace(["sibling"])))
        self.conflict([a, extra, b], "overlapping_changes", ["a", "b"], PAGE)

    def test_parent_child_paths_conflict_and_siblings_merge(self):
        item = replace(["widgets", 0])
        child = replace(["widgets", 0, "props", "text"])
        self.conflict([task("a", file(PAGE, item)), task("b", file(PAGE, child))],
                      "overlapping_changes", ["a", "b"], PAGE)
        sibling = replace(["widgets", 1, "props", "text"])
        self.assertEqual(merge([task("a", file(PAGE, child)), task("b", file(PAGE, sibling))]),
                         [file(PAGE, child, sibling)])

    def test_source_baseline_duplicate_files_and_paths(self):
        a = task("a", file(PAGE, replace(["x"])))
        self.conflict([a, task("b", file(PAGE, replace(["y"]), baseline="2" * 64))],
                      "baseline_conflict", ["a", "b"], PAGE)
        self.conflict([task("a", *a["files"], *a["files"])], "duplicate_file", ["a"], PAGE)
        for alias in ("pages/status.tui", "Pages/Another.tui", "pages/Status.tui/Status.tui", "pages/status.lua"):
            with self.subTest(alias=alias):
                change = dict(op="appendText", newText="-- note\n") if alias.endswith(".lua") else replace(["x"])
                self.conflict([a, task("b", file(alias, change))], "path_alias", ["a", "b"], alias)

    def test_noncanonical_paths_are_rejected(self):
        for name in ("../Status.tui", "pages//Status.tui", "pages/./Status.tui", "pages/../Status.tui",
                     "/pages/Status.tui", "C:/pages/Status.tui", "C:Status.tui", "pages\\Status.tui",
                     "pages/Status.tui:ads", "pages/Status.tui.", "pages /Status.tui", "pages/NUL.tui",
                     "pages/LPT²/Status.tui", "pages/COM1 .tui", "pages/Status\x00.tui"):
            with self.subTest(name=name):
                self.conflict([task("a", file(name, replace(["x"])))], "invalid_path", ["a"], "")
        self.conflict([task("a", file("pages/Legacy.xui", replace(["x"])))],
                      "invalid_path", ["a"], "pages/Legacy.xui")

    def test_distinct_structure_or_lua_plans_are_not_interleaved(self):
        scalar = replace(["pageWidth"], 800, 1000)
        add = dict(op="addWidget", widget=dict(type="Label", x=1, y=2), tempRef="label")
        a = task("a", file(PAGE, scalar, add))
        self.assertEqual(merge([a, task("b", deepcopy(a["files"][0]))]), a["files"])
        self.conflict([a, task("b", file(PAGE, replace(["pageHeight"], 600, 800)))],
                      "unsafe_combination", ["a", "b"], PAGE)
        first = dict(op="appendText", newText="-- first\n")
        second = dict(op="appendText", newText="-- second\n")
        a = task("a", file(LUA, first, second))
        self.assertEqual(merge([a, task("b", deepcopy(a["files"][0]))]), a["files"])
        self.conflict([a, task("b", file(LUA, second, first))], "unsafe_combination", ["a", "b"], LUA)

    def test_paired_lua_allows_independent_scalar_replacements(self):
        page = file(PAGE, replace(["widgets", 0, "props", "text"]))
        for edit in (dict(op="appendText", newText="-- note\n"),
                     dict(op="replaceText", oldText="-- old\n", newText="-- new\n")):
            script = file(LUA, edit)
            self.assertEqual(merge([task("script", script), task("layout", page)]), [script, page])
        script = file(LUA, dict(op="appendText", newText="function onClick{{cid:label}}() end"))
        self.conflict([task("script", script), task("layout", page)],
                      "paired_page_conflict", ["script", "layout"], PAGE)

    def test_paired_action_and_binding_changes_are_coupled_to_lua(self):
        script = file(LUA, dict(op="appendText", newText="-- changed handler\n"))
        for path in (["bindings", 0, "expression"], ["widgets", 0, "props", "interactions", "enabled"]):
            page = file(PAGE, replace(path))
            self.conflict([task("layout", page), task("script", script)],
                          "paired_page_conflict", ["layout", "script"], PAGE)
            self.assertEqual(merge([task("pair", page, script)]), [page, script])
            text = replace(["widgets", 0, "props", "text"])
            self.assertEqual(merge([task("pair", page, script), task("label", file(PAGE, text))]),
                             [file(PAGE, *page["changes"], text), script])

    def test_paired_structure_and_lua_require_one_complete_task(self):
        page = file(PAGE, dict(op="addWidget", widget=dict(type="Label", x=1, y=2), tempRef="label"))
        for text in ("function onClick{{cid:label}}() end", "-- changed callback\n"):
            script = file(LUA, dict(op="appendText", newText=text))
            self.conflict([task("layout", page), task("script", script)],
                          "paired_page_conflict", ["layout", "script"], PAGE)
            self.assertEqual(merge([task("pair", page, script), task("repeat", deepcopy(page))]), [page, script])
        created = file(PAGE, dict(op="createPage", page=dict(ui_code="Status", pageWidth=800,
                                                           pageHeight=600, widgets=[])), baseline=None)
        script = file(LUA, dict(op="appendText", newText="-- opening script\n"), baseline=None)
        self.assertEqual(merge([task("create", created, script)]), [created, script])

    def test_cross_page_copy_dependencies_include_source_lua(self):
        source = "pages/Source.tui"
        source_lua = "pages/Source.lua"
        copy = file(PAGE, dict(op="copyWidgets", sourcePath=source, expectedSourceSha256=BASELINE,
                               sources={"label1": "status"}, dx=0, dy=0))
        for edit in (file(source, replace(["widgets", 0, "props", "text"])),
                     file(source_lua, dict(op="appendText", newText="-- note\n"))):
            self.conflict([task("copy", copy), task("edit", edit)],
                          "copy_source_conflict", ["copy", "edit"], edit["path"])
            self.assertEqual(merge([task("transfer", copy, edit)]), [copy, edit])
        alias = file("pages/source.lua", dict(op="appendText", newText="-- note\n"))
        self.conflict([task("transfer", copy, alias)], "path_alias", ["transfer"], alias["path"])
        self.assertEqual(merge([task("copy", copy), task("other", file("pages/Other.tui", replace(["x"])))])[0], copy)

    def test_create_and_manifest_structure_are_not_scalar_combinations(self):
        order = replace(["settings", "pageOrder"], [PAGE], ["pages/Other.tui", PAGE])
        a = task("a", file("plant.tnp", order))
        b = task("b", file("plant.tnp", replace(["settings", "theme"])))
        self.conflict([a, b], "unsafe_combination", ["a", "b"], "plant.tnp")
        home = replace(["homePageId"], "Other", "Status")
        self.assertEqual(merge([task("a", file("plant.tnp", home)), b]),
                         [file("plant.tnp", home, b["files"][0]["changes"][0])])
        other = task("b", file("other.tnp", home))
        self.conflict([a, other], "multiple_manifests", ["a", "b"], "other.tnp")

    def test_limits_apply_to_unique_files_and_each_merged_change_set(self):
        many_files = [file(f"pages/Page{index}.tui", replace(["x"])) for index in range(32)]
        self.assertEqual(merge([task("a", *many_files), task("b", many_files[-1])]), many_files)
        extra = file("pages/Extra.tui", replace(["x"]))
        self.conflict([task("a", *many_files), task("b", extra)], "file_limit", ["a", "b"], extra["path"])
        changes = [replace(["widgets", index, "x"], 1, 2) for index in range(256)]
        tasks = [task("a", file(PAGE, *changes[:128])), task("b", file(PAGE, *changes[127:]))]
        self.assertEqual(merge(tasks), [file(PAGE, *changes)])
        tasks.append(task("c", file(PAGE, replace(["widgets", 256, "x"], 1, 2))))
        self.conflict(tasks, "change_limit", ["a", "b", "c"], PAGE)
        self.assertEqual(len(merge([task("a", file(PAGE, *changes), file("pages/Extra.tui", *changes))])), 2)

    def test_rejects_special_rounds_and_malformed_fragments(self):
        moved = file(PAGE, dict(op="movePage", targetPath="pages/Elsewhere.tui"))
        self.conflict([task("mover", moved)], "unsupported_operation", ["mover"], PAGE)
        relink = task("relink", file(PAGE, replace(["bindings", 0, "pointId"])))
        relink["pointRelink"] = {}
        self.conflict([relink], "unsupported_operation", ["relink"], "")
        self.conflict([task("a", file(PAGE, replace(["x"]), baseline="not a digest"))],
                      "invalid_baseline", ["a"], PAGE)
        self.conflict([task("a", file(PAGE))], "invalid_changes", ["a"], PAGE)
        self.conflict([task("a"), task("a")], "duplicate_task", ["a"], "")
        self.conflict([], "invalid_files", [], "")


if __name__ == "__main__":
    unittest.main()
