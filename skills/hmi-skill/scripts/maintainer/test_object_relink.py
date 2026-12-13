"""Native point replacement, independent acceptance, and an offline workflow preview."""

from base64 import b64encode
import json
from pathlib import Path
import shutil
import tempfile
from types import SimpleNamespace
import unittest

from test_project_changes import SCRIPTS, build, put
import hmi_tasks as io
from object_catalog import Catalog
from object_relink import compile_relink
from project_changes import Snapshot
import project_workflow
import workflow_checks


def operation(source="1001", replacement="2002", task="relink", **extra):
    return dict(id=task, op="points.relink", target=dict(kind="point", deviceId="0", id=source),
                replacement=dict(kind="point", deviceId="0", id=replacement), **extra)


def chart(page, *addresses):
    widget = dict(page["widgets"][0], widgetId="trend", widgetType="chart", props={})
    widget["props"]["chartBindings"] = [dict(id=f"series{i}", binding=dict(readDevice=dict(
        enabled=True, deviceId="0", segment="LW", address=address, type="UINT16", length=1, bitStart=-1)))
        for i, address in enumerate(addresses)]
    page["widgets"].append(widget)


class ObjectRelinkTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.project = self.root / "test"
        self.entry = build(self.project)
        self.page = self.project / "pages/home.tui"
        self.device = self.project / "device/local_hmi.json"

    def compile(self, operations):
        snapshot = Snapshot(self.entry)
        return snapshot, compile_relink(snapshot, Catalog(snapshot), operations)

    def reject(self, operations, code, reason=None):
        originals = self.state()
        with self.assertRaises(io.TaskError) as caught:
            self.compile(operations)
        self.assertEqual(caught.exception.code, code)
        if reason:
            self.assertIn(reason, caught.exception.details["reasons"])
        self.assertNotIn("keep-private", json.dumps(caught.exception.details))
        self.assertEqual(self.state(), originals)

    def state(self):
        return {file: file.read_bytes() for file in self.project.rglob("*") if file.is_file()}

    def add_point(self, identifier, address):
        device = io.read_json(self.device)
        original = device["points"][0]
        name = f"spare_{identifier}"
        device["points"].append(dict(original, pointId=identifier, address=address, name=name,
                                     displayName=name, fields=dict(original["fields"], var_name=name)))
        put(self.device, device)

    def monitor(self):
        self.project = self.root / "monitor"
        shutil.copytree(SCRIPTS.parent / "assets/examples/local-monitoring", self.project)
        self.entry = self.project / "project.tnp"
        self.page = self.project / "pages/overview.tui"
        self.device = self.project / "device/local_hmi.json"
        put(self.project / "simulation.json", dict(schemaVersion=1, simulations=[]))

    def test_multimodal_tasks_pass_the_real_workflow_preview(self):
        self.monitor()
        self.add_point("2009", "8")
        self.add_point("2010", "9")
        page = io.read_json(self.page)
        chart(page, "0")
        put(self.page, page)
        self.page.with_suffix(".lua").write_text(
            '-- keep-private\nfunction readPressure() return ui:readByID("1001") end\n'
            'function runCommand() ui:writeByID("1002", 18765) end\n', encoding="utf-8")
        operations = [operation("1001", "2009", task="pressure"),
                      operation("1002", "2010", task="command", dependsOn=["pressure"])]
        originals = self.state()
        snapshot, tasks = self.compile(operations)
        reads, writes = tasks
        self.assertEqual(reads["pointRelink"], {"1001": "2009"})
        self.assertEqual(writes["dependsOn"], ["pressure"])
        self.assertEqual({check["source"]["kind"] for check in reads["checks"]},
                         {"widget", "alarm", "history", "page"})
        self.assertIn("trend", {check["source"]["id"] for check in reads["checks"]})
        self.assertFalse(reads["context"]["writeAddressChanged"])
        self.assertTrue(writes["context"]["writeAddressChanged"])
        self.assertGreaterEqual(writes["context"]["writeReferenceCount"], 3)
        for task in tasks:
            self.assertEqual(task["checks"], task["acceptance"])
            self.assertIsNot(task["checks"][0], task["acceptance"][0])
        self.assertTrue(all(result["code"] == "link_missing" for result in workflow_checks.evaluate(snapshot, tasks)))
        private_summary = json.dumps(tasks)
        for private in ("keep-private", "18765", "readPressure", "var_name", "ipAddress"):
            self.assertNotIn(private, private_summary)

        work = self.root / "round"
        work.mkdir()
        put(work / "workflow.json", dict(schemaVersion=1, source="objects", revision=snapshot.revision,
            projectKey=snapshot.entry["projectKey"], projectId=io.read_json(self.entry)["projectId"], tasks=tasks))
        result = project_workflow.run(SimpleNamespace(project=self.entry, command="workflow", action="plan",
            work_dir=work, designer=None, request=None, requests_file=None, plan_hash=None))
        self.assertTrue(result["success"], result)
        self.assertEqual(result["checks"], sum(len(task["checks"]) for task in tasks))
        self.assertEqual(result["waves"], [["pressure"], ["command"]])
        self.assertEqual(result["files"], 3)
        self.assertFalse(result["written"])
        self.assertEqual(self.state(), originals)

    def test_disabled_lifecycle_script_requires_review_with_other_active_references(self):
        page = io.read_json(self.page)
        lifecycle = dict(enable_init_script=False,
                         initScriptBase64=b64encode(b'ui:writeByID("1001", 18765)').decode("ascii"))
        page["lifecycle"] = lifecycle
        put(self.page, page)
        self.reject([operation()], "relink_requires_review", "unverified_change_scope")

        page["lifecycle"]["enable_init_script"] = True
        put(self.page, page)
        _, tasks = self.compile([operation()])
        context = tasks[0]["context"]
        self.assertTrue(context["writeAddressChanged"])
        self.assertIn(["lifecycle", "initScriptBase64"], [ref["pathComponents"] for ref in context["references"]])
        self.assertNotIn(lifecycle["initScriptBase64"], json.dumps(tasks))

    def test_pid_target_needs_review_even_with_a_verifiable_widget(self):
        doc = io.read_json(self.entry)
        example = io.read_json(SCRIPTS.parent / "assets/examples/pump-station-business/project.tnp")
        loop = dict(example["pidLoops"][0], enabled=True)
        loop["pv"] = dict(loop["pv"], address="0", type="UINT16")
        doc["pidLoops"] = [loop]
        put(self.entry, doc)
        self.reject([operation()], "relink_requires_review", "unverified_change_scope")

    def test_preexisting_destination_on_other_chart_series_is_not_acceptance(self):
        page = io.read_json(self.page)
        del page["widgets"][1]["props"]["readDevice"]
        chart(page, "0", "2")
        put(self.page, page)
        self.page.with_suffix(".lua").write_text('-- keep-private\n', encoding="utf-8")
        self.reject([operation()], "unverifiable_relink", "no_independent_acceptance")

    def test_two_sources_cannot_share_one_new_existential_link(self):
        self.add_point("2003", "3")
        page = io.read_json(self.page)
        del page["widgets"][1]["props"]["readDevice"]
        chart(page, "0", "3")
        put(self.page, page)
        self.page.with_suffix(".lua").write_text('-- keep-private\n', encoding="utf-8")
        self.reject([operation(), operation("2003", task="other")], "unverifiable_relink",
                    "no_independent_acceptance")

    def test_unreferenced_or_native_review_does_not_generate_tasks(self):
        self.reject([operation("2002", "1001")], "no_references")
        self.add_point("2003", "3")
        self.reject([operation(), operation("2003", "2002", task="unused")], "relink_requires_review", "unused_source")
        self.page.with_suffix(".lua").write_text('-- keep-private\nui:readByID(someId)\n', encoding="utf-8")
        self.reject([operation()], "relink_requires_review", "luaDynamicPoint")

    def test_mapping_and_exact_identity_errors(self):
        self.add_point("2003", "3")
        self.reject([operation(), operation("2002", "2003", task="next")], "invalid_point_mapping")
        self.reject([operation(), operation("1001", "2003", task="next")], "invalid_point_mapping")
        self.reject([operation("1001", "1001")], "invalid_point_mapping")
        self.reject([operation(dependsOn=["missing"])], "invalid_operations")
        wrong_scope = operation()
        wrong_scope["target"]["deviceId"] = "other"
        self.reject([wrong_scope], "unknown_target")
        duplicate = io.read_json(self.device)
        put(self.device.with_name("duplicate.json"), dict(duplicate, deviceId="other"))
        self.reject([operation()], "ambiguous_target")


if __name__ == "__main__":
    unittest.main()
