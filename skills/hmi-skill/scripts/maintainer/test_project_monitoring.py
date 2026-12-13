"""Offline event/history checks. Never start Designer, runtime or a PLC."""
import copy
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest


SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import file_round
import hmi
from project_monitoring import validate_monitoring
from request_history import RequestHistory, undo_request


EXAMPLE = SCRIPTS.parent / "assets/examples/local-monitoring"


class MonitoringTests(unittest.TestCase):
    def setUp(self):
        self.entry = EXAMPLE / "project.tnp"
        self.file = EXAMPLE / "device/local_hmi.json"
        self.doc = hmi.read_json(self.entry)
        self.device = hmi.read_json(self.file)
        self.group = self.doc["history"]["groups"][0]
        self.event = self.doc["events"]["events"][0]

    def check(self):
        staged = {path: json.dumps(data).encode() for path, data in
                  ((self.entry, self.doc), (self.file, self.device))}
        return hmi.check(self.entry, staged=staged)

    def test_staged_event_and_history_use_the_current_point_table(self):
        self.assertTrue(self.check()["success"])
        self.device["points"][0]["pointId"] = "3100"
        report = self.check()
        self.assertFalse(report["success"])
        self.assertTrue(any("history.groups[0].points[0].pointId" in e for e in report["errors"]))
        self.assertTrue(any("events.events[0].source.pointId" in e for e in report["errors"]))
        self.event["source"]["pointId"] = "3100"
        self.group["points"][0]["pointId"] = "3100"
        self.assertTrue(self.check()["success"])

    def test_history_rebind_only_warns_when_an_active_id_keeps_its_store(self):
        point = self.device["points"][0]
        point["address"] = "10"
        self.device["points"].reverse()
        report = self.check()
        self.assertTrue(report["success"],report)
        self.assertEqual(len(report["warnings"]), 1)
        self.assertIn("history_source_changed: Local HMI pointId='1001' LW/0 -> LW/10", report["warnings"][0])
        self.group["storage"]["directory"] = "new-store"
        self.assertFalse(self.check()["warnings"])
        # An explicit site setting overrides the group's edited directory.
        self.doc["settings"]["site"]["data_save_directory"] = "./data/history"
        self.assertEqual(self.check()["warnings"], report["warnings"])
        self.group["points"][0]["enabled"] = False
        self.assertFalse(self.check()["warnings"])
        self.group["points"][0]["enabled"] = True
        point["pointId"] = self.group["points"][0]["pointId"] = self.event["source"]["pointId"] = "3100"
        report = self.check()
        self.assertTrue(report["success"],report)
        self.assertFalse(report["warnings"])

    def test_no_history_warning_for_label_formatting_other_points_or_lcd_rebind(self):
        self.device["points"][0].update(displayName="Alias", address="00")
        self.device["points"][1]["address"] = "12"
        self.assertFalse(self.check()["warnings"])
        page = EXAMPLE / "pages/overview.tui"
        doc = hmi.read_json(page)
        doc["widgets"][3]["props"]["readDevice"]["address"] = "2"
        report = hmi.check(self.entry, staged={page:json.dumps(doc).encode()})
        self.assertTrue(report["success"],report)
        self.assertFalse(report["warnings"])

    def test_segment_move_preserves_id_and_does_not_infer_history_from_alarm(self):
        self.device["points"][0]["segment"] = "RW"
        self.assertIn("pointId='1001' LW/0 -> RW/0",self.check()["warnings"][0])
        self.doc["history"]["groups"] = []
        self.assertFalse(self.check()["warnings"])

    def test_saved_rebind_and_group_undo_warn_on_net_change_only(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder).resolve()
            project = folder / "project"
            shutil.copytree(EXAMPLE, project)
            history = folder / "receipts"
            history.mkdir()
            file = project / "device/local_hmi.json"
            original = file.read_bytes()
            for index, (old, new) in enumerate((("0","10"), ("10","20")), 1):
                journal = RequestHistory(project,history)
                args = SimpleNamespace(project=project, changes_file=journal.plan(index), command="apply")
                change = dict(op="replace",pathComponents=["points",0,"address"],oldValue=old,newValue=new)
                plan = dict(projectId=self.doc["projectId"],projectKey=journal.project,files=[
                    dict(path="device/local_hmi.json",expectedSha256=hashlib.sha256(file.read_bytes()).hexdigest(),
                         changes=[change])])
                args.changes_file.write_text(json.dumps(plan),encoding="utf-8")
                journal.enroll(args)
                result = file_round.edit_round(args,hmi.check)
                self.assertTrue(result["success"],result)
                self.assertEqual(result["warnings"],hmi.read_json(args.receipt)["warnings"])
                self.assertIn(f"LW/{old} -> LW/{new}", result["warnings"][0])
            self.assertFalse(hmi.check(project / "project.tnp")["warnings"])
            result = undo_request(RequestHistory(project,history),hmi.check)
            self.assertTrue(result["success"],result)
            self.assertEqual(len(result["warnings"]),1)
            self.assertIn("LW/20 -> LW/0",result["warnings"][0])
            self.assertEqual(file.read_bytes(),original)

    def test_native_write_only_cannot_be_used_for_feedback(self):
        self.device["points"][0]["fields"]["read_write_type"] = 5
        self.assertEqual(sum("write-only" in e for e in self.check()["errors"]), 2)

    def test_different_devices_and_disabled_tasks(self):
        self.group["points"][0]["deviceId"] = "42"
        self.assertFalse(self.check()["success"])
        devices = {"0": self.device, "42": {"points": [{"pointId": "1001", "accessMode": "read"}]}}
        for group_on, point_on, mode, valid in ((True, True, "periodic", False), (True, False, "periodic", True),
                                                (True, False, "triggered", False), (False, True, "triggered", True)):
            self.group.update(enabled=group_on, sampleMode=mode)
            self.group["points"][0]["enabled"] = point_on
            errors = []
            validate_monitoring(self.doc, devices, errors, hmi.validate_integer_bitfield)
            self.assertEqual(not errors, valid, errors)

    def test_duplicate_groups_and_points_are_not_silently_merged(self):
        self.doc["history"]["groups"].append(dict(self.group, groupId=self.group["groupId"].upper()))
        errors = self.check()["errors"]
        for field in ("groups[1].groupId", "groups[1].points[0].pointId"):
            self.assertTrue(any(field in e for e in errors), errors)

    def test_history_limits_and_types(self):
        for target, field, value in ((self.group, "samplePeriodMs", 99), (self.group, "samplePeriodMs", 86400001),
                                     (self.group, "enabled", "1"), (self.group["storage"], "retentionDays", 3651),
                                     (self.group["points"][0], "deadband", -1)):
            old = target[field]
            target[field] = value
            self.assertTrue(any(field in e for e in self.check()["errors"]), field)
            target[field] = old
        self.group.update(samplePeriodMs=100)
        self.group["storage"]["retentionDays"] = 3650
        self.assertTrue(self.check()["success"])

    def test_event_sources_thresholds_notification_and_custom_types(self):
        events = self.doc["events"]
        events["customEventTypes"].append({"eventTypeId": "second", "runtimeId": 16})
        events["customSubEventTypes"][0]["severity"] = 6
        events["events"].append(copy.deepcopy(self.event))
        self.event.update(source={"sourceKind": "pointId"}, trigger={"operator": ">=", "value": "foo()"},
                          notification={"enabled": True})
        errors = self.check()["errors"]
        for field in ("runtimeId", "severity", "eventId", "sourceKind", "trigger.value", "notification.address"):
            self.assertTrue(any(field in e for e in errors), (field, errors))

    def test_direct_bit_range_and_dynamic_comparison(self):
        address = dict(sourceKind="directAddress", deviceId="0", segment="LW",
                       address="0", dataType="UINT16", length=1, bitStart=0)
        self.event.update(source=address, trigger=dict(operator="ge", valueMode="dynamic_address",
                                                     source=dict(address, bitStart=3)),
                          notification=dict(address, bitStart=4, enabled=True, writeMode="triggerValue", resetEnabled=True))
        self.assertTrue(self.check()["success"])
        self.event["notification"]["bitStart"] = 16
        self.event["trigger"]["source"].pop("address")
        errors = self.check()["errors"]
        self.assertTrue(any("notification" in e and "bit range" in e for e in errors))
        self.assertTrue(any("trigger.source.address" in e for e in errors))

    def test_invalid_history_prevents_a_whole_file_round_then_valid_apply_and_undo(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder).resolve()
            project = folder / "project"
            shutil.copytree(EXAMPLE, project)
            args = SimpleNamespace(project=project, changes_file=folder/"changes.json",
                                   receipt=folder/"receipt.json", command="apply")
            entry, device = project / "project.tnp", project / "device/local_hmi.json"
            original = {p:p.read_bytes() for p in (entry, device)}
            def edit(file, path, before, after):
                return dict(path=file.relative_to(project).as_posix(),
                            expectedSha256=hashlib.sha256(original[file]).hexdigest(),
                            changes=[dict(op="replace", pathComponents=path, oldValue=before, newValue=after)])
            plan = dict(projectId=self.doc["projectId"], projectKey=hmi.inspect_project(project)["manifest"]["projectKey"],
                        files=[edit(device, ["points", 0, "displayName"], self.device["points"][0]["displayName"], "New display"),
                               edit(entry, ["history", "groups", 0, "samplePeriodMs"], 1000, 1)])
            args.changes_file.write_text(json.dumps(plan), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "samplePeriodMs"):
                file_round.edit_round(args, hmi.check)
            self.assertEqual(original, {p:p.read_bytes() for p in original})
            self.assertFalse(args.receipt.exists())
            plan["files"][-1]["changes"][0]["newValue"] = 2500
            args.changes_file.write_text(json.dumps(plan), encoding="utf-8")
            self.assertTrue(file_round.edit_round(args, hmi.check)["success"])
            self.assertEqual(hmi.read_json(entry)["history"]["groups"][0]["samplePeriodMs"], 2500)
            self.assertEqual(hmi.read_json(device)["points"][0]["displayName"], "New display")
            args.command = "undo"
            self.assertTrue(file_round.edit_round(args, hmi.check)["success"])
            self.assertEqual(original, {p:p.read_bytes() for p in original})


if __name__ == "__main__":
    unittest.main()
