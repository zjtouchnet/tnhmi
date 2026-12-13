"""Guarded commit, recovery, and exact sequence undo in an isolated project."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_project_changes import build
import hmi_tasks as io
import sequence_transaction as transaction
from device_defaults import create_defaults
from project_changes import Snapshot
from sequence_transaction import commit, undo


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\r\n").encode("utf-8")


def interrupted():
    raise SystemExit(17)


class SequenceTransactionTests(unittest.TestCase):
    def setUp(self):
        scratch = Path("F:/codex_temp")
        owner = tempfile.TemporaryDirectory(prefix="sequence-transaction-", dir=scratch if scratch.is_dir() else None)
        self.addCleanup(owner.cleanup)
        self.folder = Path(owner.name).resolve()
        self.site = self.folder / "project"
        self.entry = build(self.site)
        self.home = self.site / "pages/home.tui"
        self.lua = self.home.with_suffix(".lua")
        self.lua.write_bytes(b"\xef\xbb\xbf" + self.lua.read_bytes())
        self.receipt = self.folder / "sequence.receipt.json"
        self.private = self.receipt.with_name(self.receipt.name + ".undo.json")
        self.undone = self.receipt.with_name(self.receipt.name + ".undone.json")
        self.result = dict(planHash="1" * 64, workHash="2" * 64, steps=[dict(id="design"), dict(id="bind")],
                           changeImpact=dict(pages=2))
        self.baseline = Snapshot(self.entry)
        self.before = self.state()

    def state(self):
        return {p.relative_to(self.site): p.read_bytes() for p in self.site.rglob("*") if p.is_file()}

    def changes(self):
        home = io.read_json(self.home)
        home["widgets"][0]["props"]["text"] = "多步骤"
        return {self.home: encoded(home), self.lua: self.lua.read_bytes() + b"\n-- private change\n"}

    def save(self, changes=None, inputs=None, saved=None):
        return commit(self.baseline, self.changes() if changes is None else changes, self.receipt,
                      self.result, inputs, saved)

    def test_creates_native_files_and_restores_every_original_byte(self):
        changes = self.changes()
        page = self.site / "pages/added.tui"
        doc = dict(io.read_json(self.home), ui_code="added", widgets=[])
        changes[page] = encoded(doc)
        changes[page.with_suffix(".lua")] = b"-- private created source\r\n"
        device = create_defaults(io.SKILL, "modbus_tcp", "Modbus TCP", "Ethernet", "metadataPreset")["deviceDefaults"]
        device.update(deviceId="1001", deviceCode="PLC", displayName="Offline test", members=[], points=[], enabled=False)
        changes[self.site / "device/1001.json"] = encoded(device)
        project = io.read_json(self.entry)
        changes[self.entry] = encoded(dict(project, homePageId="added"))
        template = dict(projectId=project["projectId"], pageId="added", template="home")
        changes[self.site / ".tn-ai/templates/added.json"] = encoded(template)
        callbacks = []

        def verify_saved():
            for path, raw in changes.items():
                self.assertEqual(path.read_bytes(), raw)
            self.assertFalse(self.receipt.exists())
            callbacks.append("saved")

        saved = self.save(changes, lambda: callbacks.append("inputs"), verify_saved)
        self.assertEqual(callbacks, ["inputs", "saved"])
        self.assertEqual(saved, io.read_json(self.receipt))
        for key, value in self.result.items():
            self.assertEqual(saved[key], value)
        self.assertNotIn(b"private change", self.receipt.read_bytes())
        self.assertNotIn(b"keep-private", self.receipt.read_bytes())
        current = Snapshot(self.entry)
        self.assertEqual(current.revision, saved["integrity"]["afterRevision"])
        restored = undo(current, self.receipt, lambda: callbacks.append("undo"))
        self.assertEqual(restored, io.read_json(self.undone))
        self.assertEqual(restored["integrity"]["afterRevision"], self.baseline.revision)
        self.assertEqual(callbacks[-1], "undo")
        self.assertEqual(self.state(), self.before)
        self.assertEqual(Snapshot(self.entry).revision, self.baseline.revision)

    def test_rejects_manual_edit_on_commit_and_undo(self):
        self.home.write_bytes(self.home.read_bytes() + b" ")
        edited = self.state()
        with self.assertRaisesRegex(ValueError, "changed"):
            self.save()
        self.assertEqual(self.state(), edited)
        self.assertFalse(self.receipt.exists())
        self.home.write_bytes(self.before[self.home.relative_to(self.site)])
        self.save()
        simulation = self.site / "simulation.json"
        simulation.write_bytes(simulation.read_bytes() + b" ")
        edited = self.state()
        with self.assertRaises(io.TaskError) as error:
            undo(Snapshot(self.entry), self.receipt, None)
        self.assertEqual(error.exception.code, "stale_project")
        self.assertFalse(self.undone.exists())
        self.assertEqual(self.state(), edited)

    def test_tampering_breaks_both_record_bindings(self):
        saved = self.save()
        applied = self.state()
        content = self.private.read_bytes()
        self.private.write_bytes(content + b" ")
        with self.assertRaises(io.TaskError) as error:
            undo(Snapshot(self.entry), self.receipt, None)
        self.assertEqual(error.exception.code, "undo_changed")
        self.private.write_bytes(content)
        self.receipt.write_bytes(encoded(dict(saved, workHash="a" * 64)))
        with self.assertRaises(io.TaskError) as error:
            undo(Snapshot(self.entry), self.receipt, None)
        self.assertEqual(error.exception.code, "receipt_changed")
        self.assertFalse(self.undone.exists())
        self.assertEqual(self.state(), applied)

    def test_invalid_project_and_save_failure_leave_no_partial_changes(self):
        with self.assertRaises(ValueError):
            self.save({self.entry: encoded(dict(io.read_json(self.entry), homePageId="missing"))})
        with self.assertRaises(io.TaskError) as error:
            self.save(saved=lambda: False)
        self.assertEqual(error.exception.code, "commit_rolled_back")
        self.assertEqual(self.state(), self.before)
        self.assertFalse(self.receipt.exists())
        self.assertFalse(self.private.exists())

    def test_size_limits_and_case_aliases_are_rejected_before_writing(self):
        with patch.object(transaction, "MAX_FILES", 1):
            with self.assertRaises(io.TaskError) as error:
                self.save()
        self.assertEqual(error.exception.code, "invalid_target")
        with patch.object(transaction, "MAX_SOURCE_BYTES", len(self.home.read_bytes())):
            with self.assertRaises(io.TaskError) as error:
                self.save({self.home: self.home.read_bytes() + b" "})
        self.assertEqual(error.exception.code, "input_too_large")
        with self.assertRaises(io.TaskError) as error:
            self.save({self.home.with_name("Home.tui"): b"{}"})
        self.assertEqual(error.exception.code, "path_alias")
        self.assertEqual(self.state(), self.before)
        self.assertFalse(self.receipt.exists())

    def test_undo_fails_rolls_back_and_refuses_outside_target(self):
        with self.assertRaises(io.TaskError) as error:
            self.save({self.folder / "outside.tui": b"{}"})
        self.assertEqual(error.exception.code, "invalid_target")
        self.save()
        applied = self.state()
        with patch.object(io, "write_new", side_effect=OSError("simulated receipt write failure")):
            with self.assertRaises(io.TaskError) as error:
                undo(Snapshot(self.entry), self.receipt, None)
        self.assertEqual(error.exception.code, "commit_rolled_back")
        self.assertEqual(self.state(), applied)
        self.assertFalse(self.undone.exists())
        undo(Snapshot(self.entry), self.receipt, None)
        self.assertEqual(self.state(), self.before)

    def test_shared_journal_recovers_interrupted_commit_and_undo(self):
        with self.assertRaises(SystemExit):
            self.save(saved=interrupted)
        self.assertEqual(io.recover_files(self.entry, self.receipt)["state"], "pendingRollback")
        self.assertEqual(io.recover_files(self.entry, self.receipt, repair=True)["state"], "rolledBack")
        self.assertEqual(self.state(), self.before)
        page = self.site / "pages/added.tui"
        changes = self.changes()
        changes[page] = encoded(dict(io.read_json(self.home), ui_code="added", widgets=[]))
        self.save(changes)
        applied = self.state()
        with patch.object(io, "write_new", side_effect=SystemExit(17)):
            with self.assertRaises(SystemExit):
                undo(Snapshot(self.entry), self.receipt, None)
        self.assertEqual(io.recover_files(self.entry, self.undone)["state"], "pendingRollback")
        self.assertEqual(io.recover_files(self.entry, self.undone, repair=True)["state"], "rolledBack")
        self.assertEqual(self.state(), applied)
        undo(Snapshot(self.entry), self.receipt, None)
        self.assertEqual(self.state(), self.before)


if __name__ == "__main__":
    unittest.main()
