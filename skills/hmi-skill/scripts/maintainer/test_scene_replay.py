"""Read-only playback and comparison of isolated versioned scene inputs."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import scene_replay


def save(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def event(name, t, value, source="measured"):
    return dict(input=name, time=t, value=value, good=True, source=source)


class ReplayTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="scene-replay-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.manifest = save(self.root / "sample.tnp", dict(projectId="project", schemaVersion=1,
                             paths=dict(pages="screens", devices="drivers")))
        self.device = save(self.root / "drivers/controller.json", dict(id="controller", private="hidden"))
        self.program = dict(inputs={
            "temp": dict(valueSource=dict(sourceType="deviceVariable",
                                          deviceVariable=dict(deviceId="controller", address="private-123"))),
            "alarm": {}, "level": {}, "other": {}})
        self.page = self.root / "screens/sub/view.tui"
        self.write_page()
        self.parser = argparse.ArgumentParser()
        scene_replay.add_arguments(self.parser)
        self.args = [str(self.manifest), "--page", "view", "--control", "scene"]
        first = self.query()
        self.history = dict(sceneVersion=first["sceneVersion"],
                            bindings={r["input"]: r["bindingVersion"] for r in first["inputs"]}, events=[])

    def write_page(self, flat=False):
        props = {"scene3d.automation": self.program} if flat else dict(scene3d=dict(automation=self.program))
        save(self.page, dict(ui_code="view", widgets=[dict(widgetId="scene", widgetType="scene3d", props=props)]))

    def query(self, *options):
        return scene_replay.run(self.parser.parse_args([*self.args, *map(str, options)]))

    def replay(self, at=100, *options):
        return self.query("--history", save(self.root / "events.json", self.history), "--at", at, *options)

    @staticmethod
    def signals(result):
        return {s["input"]: s for s in result["inputs"]}

    def test_unsorted_samples_outage_recovery_and_freshness(self):
        self.history.update(maxAgeMs=30, events=[event("temp", 105, 0), event("temp", 55, 12),
                            dict(input="temp", time=70, good=False), event("temp", 55, 13)])
        self.assertEqual(self.signals(self.replay(54))["temp"]["status"], "notCollected")
        self.assertEqual(self.signals(self.replay(55))["temp"]["value"], 13)
        lost = self.replay(70)
        self.assertEqual(self.signals(lost)["temp"]["status"], "badQuality")
        self.assertIn(dict(time=0, input="temp", value=None, good=False), lost["simulate"]["events"])
        self.assertEqual(self.signals(self.replay(135))["temp"]["value"], 0)
        self.assertEqual(self.signals(self.replay(136))["temp"]["status"], "stale")

    def test_scenario_preserves_baseline_and_provenance(self):
        self.history["events"] = [event("temp", 5, 21), event("alarm", 10, False, "simulated"),
                                  event("level", 10, 3.5, "estimated"), event("other", 10, 4)]
        compare = save(self.root / "if.json", dict(temp=19.5, alarm=True))
        report = self.replay(10, "--assume", compare)
        signals = self.signals(report)
        self.assertEqual(signals["temp"]["scenario"], dict(assumed=True, value=19.5, source="simulated", delta=-1.5))
        self.assertEqual(signals["temp"]["source"], "measured")
        self.assertEqual(signals["level"]["scenario"]["source"], "estimated")
        self.assertIsNone(signals["alarm"]["scenario"]["delta"])
        self.assertEqual(signals["other"]["status"], "unbound")
        self.assertIn(dict(time=0, input="temp", good=True, value=21), report["simulate"]["events"])
        self.assertIn(dict(time=0, input="temp", good=True, value=19.5), report["scenarioSimulate"]["events"])
        self.assertNotIn("revision", report["simulate"])
        self.assertNotIn("private-123", json.dumps(report))
        self.assertFalse(report["nativeSimulationExecuted"])

    def test_drift_and_explicit_binding_snapshot(self):
        self.history["events"] = [event("temp", 1, 19)]
        self.write_page(flat=True)
        self.assertEqual(self.signals(self.replay())["temp"]["value"], 19)
        version = self.history["bindings"].pop("temp")
        self.assertEqual(self.signals(self.replay())["temp"]["status"], "bindingMismatch")
        self.history["bindings"]["temp"] = version
        save(self.device, dict(id="controller", address="changed"))
        self.assertEqual(self.signals(self.replay())["temp"]["status"], "bindingMismatch")
        self.program["inputs"]["temp"]["valueSource"]["deviceVariable"]["address"] = "different"
        self.write_page()
        report = self.replay(5, "--assume", save(self.root / "if.json", {"temp": 33}))
        self.assertFalse(report["sceneMatches"])
        self.assertNotIn("simulate", report)
        self.assertTrue(all(r["status"] == "sceneMismatch" and r["value"] is None
                            and r["scenario"]["value"] is None for r in report["inputs"]))

    def test_page_limit_and_unknown_input(self):
        self.history["events"] = [event("unknown", 1, 2)]
        result = self.replay(2, "--offset", 1, "--limit", 2)
        self.assertEqual((result["nextOffset"], result["unknownInputs"], result["partial"]), (3, 1, True))
        self.assertEqual(len(result["simulate"]["events"]), 2)
        with self.assertRaises(ValueError):
            self.query("--limit", 65)
        with self.assertRaises(ValueError):
            self.replay(2, "--assume", save(self.root / "if.json", {"unknown": True}))

    def test_reject_invalid_records(self):
        for change in (dict(good=1), dict(time=-1), dict(time=0.5), dict(source="guessed"),
                       dict(rule="start"), dict(control="resume"), dict(value="23")):
            self.history["events"] = [dict(event("temp", 0, 23), **change)]
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.replay()

    def test_cli_no_source_writes(self):
        self.history["events"] = [event("temp", 9, 23)]
        history = save(self.root / "events.json", self.history)

        def files():
            return {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

        before = files()
        command = [sys.executable, "-B", str(SCRIPTS / "hmi.py"), "scene-replay",
                   *self.args, "--history", str(history), "--at", "9"]
        run = subprocess.run(command, capture_output=True, timeout=90)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertEqual(self.signals(json.loads(run.stdout))["temp"]["value"], 23)
        self.assertEqual(before, files())


if __name__ == "__main__":
    unittest.main()
