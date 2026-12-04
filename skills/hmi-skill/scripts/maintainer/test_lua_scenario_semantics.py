"""Regression checks for generated Lua tree and worker-thread scenarios."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

SKILL = Path(__file__).resolve().parents[2]
ROOT = Path(__file__).resolve().parents[4]
AFFECTED = {"tree_list", "background", "long_report"}
GENERATED_ROOTS = (
    ROOT / "assets/help/lua/scenarios_v2",
    ROOT / "assets/help/lua/examples_v2",
    SKILL / "catalogs/lua/scenarios_v2",
    SKILL / "catalogs/lua/examples_v2",
)
SCENARIO_JSONS = (
    ROOT / "assets/help/lua/scenarios_v2.json",
    SKILL / "catalogs/lua/scenarios_v2.json",
)
SOURCE_FILES = (
    ROOT / "src/editor/lua/build_lua_scenarios_v2.py",
    ROOT / "src/editor/lua/scenario_overrides_v2.py",
)


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def scenario_map(path: Path):
    data = read_json(path)
    documents = data.get("documents")
    if not isinstance(documents, list):
        raise AssertionError(f"{path} has no documents array")
    return {item["id"].removeprefix("scenario."): item for item in documents}


def override_map():
    source = ROOT / "src/editor/lua/scenario_overrides_v2.py"
    spec = importlib.util.spec_from_file_location("scenario_overrides_v2_test", source)
    if spec is None or spec.loader is None:
        raise AssertionError(f"cannot load {source}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.OVERRIDES


def generated_hashes():
    all_files: dict[str, str] = {}
    for directory in GENERATED_ROOTS:
        for path in sorted(directory.rglob("*")):
            if path.is_file() and path.suffix in {".md", ".lua"}:
                key = path.relative_to(ROOT).as_posix()
                all_files[key] = hashlib.sha256(path.read_bytes()).hexdigest()
    for path in SCENARIO_JSONS:
        key = path.relative_to(ROOT).as_posix()
        all_files[key] = hashlib.sha256(path.read_bytes()).hexdigest()
    return all_files


def hash_groups():
    hashes = generated_hashes()
    selected = {}
    untouched = {}
    for key, value in hashes.items():
        path = Path(key)
        if key.endswith("scenarios_v2.json") or path.stem in AFFECTED:
            selected[key] = value
        else:
            untouched[key] = value
    for path in SOURCE_FILES:
        selected[path.relative_to(ROOT).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return selected, untouched


def nonselected_documents(path: Path):
    documents = scenario_map(path)
    return {key: value for key, value in documents.items() if key not in AFFECTED}


def nonselected_overrides():
    return {key: value for key, value in override_map().items() if key not in AFFECTED}


def record_baseline(path: Path):
    selected, untouched = hash_groups()
    payload = {
        "selectedHashes": selected,
        "unselectedHashes": untouched,
        "unselectedOverrides": nonselected_overrides(),
        "unselectedAssetDocuments": nonselected_documents(SCENARIO_JSONS[0]),
        "unselectedSkillDocuments": nonselected_documents(SCENARIO_JSONS[1]),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"success": True, "selectedFiles": len(selected), "unselectedFiles": len(untouched),
                      "baseline": str(path.resolve())}, ensure_ascii=False))


def compare_baseline(path: Path):
    before = read_json(path)
    selected, untouched = hash_groups()
    differences = [key for key, digest in before["unselectedHashes"].items()
                   if untouched.get(key) != digest]
    missing = sorted(set(before["unselectedHashes"]) - set(untouched))
    differences.extend(missing)
    if nonselected_overrides() != before["unselectedOverrides"]:
        differences.append("src/editor/lua/scenario_overrides_v2.py:nonselected-overrides")
    if nonselected_documents(SCENARIO_JSONS[0]) != before["unselectedAssetDocuments"]:
        differences.append("assets/help/lua/scenarios_v2.json:nonselected-documents")
    if nonselected_documents(SCENARIO_JSONS[1]) != before["unselectedSkillDocuments"]:
        differences.append("doc/hmi-skill/catalogs/lua/scenarios_v2.json:nonselected-documents")
    changed_selected = sorted(key for key, digest in before["selectedHashes"].items()
                              if selected.get(key) != digest)
    print(json.dumps({"success": not differences, "changedSelected": changed_selected,
                      "unselectedDifferences": differences}, ensure_ascii=False, indent=2))
    if differences:
        raise SystemExit(1)


class LuaScenarioSemanticsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.asset = scenario_map(SCENARIO_JSONS[0])
        cls.skill = scenario_map(SCENARIO_JSONS[1])

    def test_runtime_tree_control_uses_five_positional_columns(self):
        expected_fields = "name,id,parentId,isforder,img"
        runtime_path = ROOT.parent / "tn_ai_app/src/runtime/tn_lua_old_function.cpp"
        runtime = runtime_path.read_text(encoding="utf-8-sig")
        start = runtime.index("bool legacyTreeBuildNodesFromHelp")
        opening = runtime.index("{", start)
        depth = 0
        end = opening
        for end in range(opening, len(runtime)):
            if runtime[end] == "{":
                depth += 1
            elif runtime[end] == "}":
                depth -= 1
                if depth == 0:
                    end += 1
                    break
        body = runtime[start:end]
        self.assertIn("if (fieldOrder.size() < 5)", body)
        for field, index in (("name", 0), ("id", 1), ("parentId", 2),
                             ("isforder", 3), ("img", 4)):
            self.assertIn(f'node.insert(QStringLiteral("{field}"), rowValues.value({index}))', body)

        code = self.asset["tree_list"]["code"]
        self.assertIn(f"addFieldMult('{expected_fields}')", code)
        self.assertGreaterEqual(code.count("addStringLine5("), 3)
        self.assertNotIn("id,pid,name,is_folder", code)
        self.assertNotIn("addStringLine4(", code)
        self.assertEqual(code, self.skill["tree_list"]["code"])

    def test_background_thread_checks_cancellation_from_worker_only(self):
        self._assert_worker_cancellation("background", "refresh_task")

    def test_long_report_thread_checks_cancellation_from_worker_only(self):
        self._assert_worker_cancellation("long_report", "demo_long_report")
        code = self.asset["long_report"]["code"]
        self.assertIn("ui:set('status_text', '正在生成报表')", code)
        self.assertNotIn("openWaitingDialog", code)
        self.assertNotIn("closeWaitingDialog", code)

    def _assert_worker_cancellation(self, scenario_id: str, task_id: str):
        document = self.asset[scenario_id]
        code = document["code"]
        worker_start = code.find("local worker = [[")
        self.assertGreaterEqual(worker_start, 0)
        worker_end = code.find("]]", worker_start + len("local worker = [["))
        self.assertGreater(worker_end, worker_start)
        worker = code[worker_start:worker_end]
        self.assertIn("ui:allThreadStop()", worker)
        self.assertEqual(code.count("ui:allThreadStop()"), 1)
        self.assertIn(task_id, code)
        self.assertNotRegex(code, r"function\s+cancel_\w+")
        self.assertIn("page close", document["summaryEn"].casefold())
        self.assertIn("cooperative", document["summaryEn"].casefold())
        self.assertEqual(code, document["codeEn"])
        self.assertEqual(code, self.skill[scenario_id]["code"])
        self.assertEqual(code, self.skill[scenario_id]["codeEn"])

    def test_english_tree_docs_explain_input_and_output_contract(self):
        document = self.asset["tree_list"]
        english_markdown = document["markdownEnContent"]
        self.assertIn("five columns", english_markdown.casefold())
        self.assertIn("CTNTreeUtil", english_markdown)
        self.assertIn("name,id,parentId,isforder,img", english_markdown)
        self.assertEqual(document["summaryEn"], self.skill["tree_list"]["summaryEn"])

    def test_tree_helper_keeps_its_explicit_custom_field_arguments(self):
        owner = read_json(SKILL / "catalogs/lua/api_examples_v2_src/CTNTreeUtil.json")
        code = "\n".join(item.get("code", "") for item in owner.get("examples", []))
        self.assertIn("setHelp(nodes, 'id', 'pid')", code)
        index = read_json(SKILL / "catalogs/lua-api/index.json")
        tree_record = next(item for item in index["namespaces"] if item["namespace"] == "CLuaTreeUtil")
        tree_api = read_json(SKILL / "catalogs/lua-api" / tree_record["file"])
        tree_names = {item["name"] for item in tree_api.get("entries", [])}
        self.assertNotIn("getNodeByID", tree_names)
        self.assertIn("getValueByName", tree_names)

    def test_english_worker_docs_do_not_claim_ui_call_cancels_task(self):
        for scenario_id in ("background", "long_report"):
            document = self.asset[scenario_id]
            self.assertIn("page close", document["summaryEn"].casefold())
            self.assertIn("does not cancel", document["summaryEn"].casefold())
            english_markdown = (ROOT / "assets/help/lua" / document["markdownEn"]).read_text(encoding="utf-8")
            self.assertIn("allThreadStop", english_markdown)
            self.assertIn("does not cancel", english_markdown.casefold())
            skill_markdown = SKILL / "catalogs/lua" / document["markdownEn"]
            self.assertEqual(english_markdown, skill_markdown.read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record-baseline", type=Path)
    parser.add_argument("--compare-baseline", type=Path)
    args = parser.parse_args()
    if args.record_baseline:
        record_baseline(args.record_baseline)
        return 0
    if args.compare_baseline:
        compare_baseline(args.compare_baseline)
        return 0
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(LuaScenarioSemanticsTest)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
