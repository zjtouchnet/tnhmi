"""Read-only regressions for exact, bounded interaction-action catalog queries."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SKILL = Path(__file__).resolve().parents[2]
CATALOG = SKILL / "scripts" / "catalog.py"
ACTION_CATALOG = SKILL / "catalogs" / "config" / "interaction_actions_v2.json"
PARAMETER_CATALOG = SKILL / "catalogs" / "config" / "interaction_parameter_values_v2.json"
ACTION_IDS = (
    "recipe.manage",
    "variable.write",
    "records.export_csv",
    "control.update",
)


def run_query(ids: tuple[str, ...], output: Path, *, isolated: bool) -> subprocess.CompletedProcess[str]:
    flags = ["-I", "-B"] if isolated else ["-B"]
    return subprocess.run(
        [sys.executable, *flags, str(CATALOG), "actions", "show-many", *ids,
         "--output", str(output)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def pyc_snapshot() -> dict[str, str]:
    scripts = SKILL / "scripts"
    return {
        path.relative_to(SKILL).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in scripts.rglob("*.pyc")
    }


class ActionCatalogQueryTests(unittest.TestCase):
    def test_query_returns_full_selected_native_definitions_and_referenced_contracts(self):
        before_pyc = pyc_snapshot()
        with tempfile.TemporaryDirectory(prefix="hmi-action-catalog-") as directory:
            root = Path(directory)
            isolated_path = root / "isolated.json"
            normal_path = root / "normal.json"
            isolated = run_query(ACTION_IDS, isolated_path, isolated=True)
            normal = run_query(ACTION_IDS, normal_path, isolated=False)

            self.assertEqual(isolated.returncode, 0, isolated.stderr + isolated.stdout)
            self.assertEqual(normal.returncode, 0, normal.stderr + normal.stdout)
            isolated_summary = json.loads(isolated.stdout)
            normal_summary = json.loads(normal.stdout)
            for summary, output in ((isolated_summary, isolated_path), (normal_summary, normal_path)):
                self.assertEqual(summary["count"], len(ACTION_IDS))
                self.assertEqual(summary["output"], str(output.resolve()))
                raw = output.read_bytes()
                self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
                self.assertEqual(summary["sha256"], hashlib.sha256(raw).hexdigest())

            document = read_json(isolated_path)
            self.assertEqual(document, read_json(normal_path))
            self.assertEqual(document["requestedIds"], list(ACTION_IDS))
            self.assertEqual(
                {item["requestedActionId"] for item in document["results"]},
                set(ACTION_IDS),
            )
            self.assertEqual(len(document["results"]), len(ACTION_IDS))
            self.assertEqual(
                document["sourceCatalogs"]["actions"]["path"],
                "catalogs/config/interaction_actions_v2.json",
            )
            self.assertEqual(
                document["sourceCatalogs"]["parameterValueContracts"]["path"],
                "catalogs/config/interaction_parameter_values_v2.json",
            )
            self.assertNotIn("allActions", document)
            self.assertNotIn("luaApi", document)

            actions = read_json(ACTION_CATALOG)
            parameter_catalog = read_json(PARAMETER_CATALOG)
            by_id = {item["id"]: item for item in actions["actions"]}
            results = {item["requestedActionId"]: item for item in document["results"]}
            for action_id in ACTION_IDS:
                result = results[action_id]
                definition = by_id[action_id]
                referenced_types = list(dict.fromkeys(
                    parameter["type"] for parameter in definition.get("parameters", [])
                ))
                expected_rules = {
                    key: value for key, value in parameter_catalog["actionKeyRules"].items()
                    if key == action_id or key.startswith(action_id + ".")
                }
                self.assertEqual(result["actionDefinition"], definition)
                self.assertEqual(
                    result["parameterTypeContracts"],
                    {name: parameter_catalog["types"][name] for name in referenced_types},
                )
                self.assertEqual(
                    result["parameterTypeAuthoring"],
                    {name: actions["authoringContract"]["parameterTypes"][name]
                     for name in referenced_types},
                )
                self.assertEqual(result["actionKeyRules"], expected_rules)
                self.assertEqual(
                    result["runtimeEffects"],
                    actions["authoringContract"]["runtimeEffectsByActionId"].get(action_id, []),
                )
                self.assertTrue(result["semanticRoutes"])
                for route in result["semanticRoutes"]:
                    reference = SKILL / route["path"]
                    self.assertTrue(reference.is_file(), route["path"])
                    content = reference.read_text(encoding="utf-8-sig")
                    for section in route["sections"]:
                        self.assertIn(section, content, route["path"])

            self.assertEqual(before_pyc, pyc_snapshot())

    def test_exact_unknown_action_fails_without_partial_output(self):
        with tempfile.TemporaryDirectory(prefix="hmi-action-catalog-") as directory:
            output = Path(directory) / "must-not-exist.json"
            result = run_query(("recipe.manage", "recipe.manage.typo"), output, isolated=True)
            self.assertEqual(result.returncode, 1)
            self.assertFalse(output.exists())
            summary = json.loads(result.stdout)
            self.assertFalse(summary["success"])
            self.assertEqual(summary["queryErrors"], [{
                "requestedActionId": "recipe.manage.typo",
                "error": "Unknown exact action ID",
            }])

    def test_duplicate_ids_are_deduplicated_and_the_batch_limit_is_enforced(self):
        with tempfile.TemporaryDirectory(prefix="hmi-action-catalog-") as directory:
            root = Path(directory)
            output = root / "duplicate.json"
            result = run_query(("recipe.manage", "recipe.manage"), output, isolated=True)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            self.assertEqual(read_json(output)["requestedIds"], ["recipe.manage"])

            rejected_output = root / "too-many.json"
            many = tuple(f"unknown.action.{index}" for index in range(21))
            result = run_query(many, rejected_output, isolated=True)
            self.assertEqual(result.returncode, 1)
            self.assertFalse(rejected_output.exists())
            self.assertIn("1..20 exact action IDs", result.stdout)

    def test_output_is_new_and_must_be_outside_the_skill(self):
        with tempfile.TemporaryDirectory(prefix="hmi-action-catalog-") as directory:
            output = Path(directory) / "prior.json"
            original = b"owned prior file\n"
            output.write_bytes(original)
            result = run_query(("recipe.manage",), output, isolated=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn("already exists", result.stdout + result.stderr)
            self.assertEqual(output.read_bytes(), original)

        inside_skill = SKILL / "action-query-must-not-be-created.json"
        self.assertFalse(inside_skill.exists())
        result = run_query(("recipe.manage",), inside_skill, isolated=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("outside the read-only HMI skill", result.stdout + result.stderr)
        self.assertFalse(inside_skill.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
