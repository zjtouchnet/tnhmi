"""Offline read binding tests over native project snapshots."""

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

import test_modbus_tcp_address_check as modbus
from test_project_changes import build, put

import hmi_tasks as io
from object_binding import compile_binding, render_bindings
from object_catalog import Catalog
from project_changes import Snapshot
import workflow_checks


def operation(widget="title_label", point="2002", device="0"):
    return dict(id=widget, op="bindRead", target=dict(kind="widget", id=widget, pageId="home"),
                point=dict(kind="point", id=point, deviceId=device))


class ObjectBindingTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.site = Path(directory.name).resolve() / "project"
        self.entry = build(self.site)
        self.path = self.site / "pages/home.tui"
        self.device = self.site / "device/local_hmi.json"

    def capture(self, entry=None):
        snapshot = Snapshot(entry or self.entry)
        return snapshot, Catalog(snapshot)

    def assert_rejected(self, code, request=None):
        with self.assertRaises(io.TaskError) as caught:
            compile_binding(*self.capture(), request or operation())
        self.assertEqual(caught.exception.code, code)

    def test_create_missing_read_map_and_update_existing_on_real_snapshot(self):
        baseline = self.path.read_bytes()
        source = self.path.with_suffix(".lua").read_bytes()
        snapshot, catalog = self.capture()
        operations = [operation(), operation("description_label")]
        plans = [compile_binding(snapshot, catalog, item) for item in operations]
        name = plans[0]["files"][0]["path"]
        changes = [plan["files"][0]["changes"][0] for plan in plans]
        raw = render_bindings(snapshot, catalog, name, changes, baseline)
        parsed = io.strict_json(raw)
        original = snapshot.documents[self.path]
        self.assertNotIn("readDevice", original["widgets"][0]["props"])
        self.assertEqual(original["widgets"][1]["props"]["readDevice"]["address"], "0")
        for before, after in zip(original["widgets"], parsed["widgets"]):
            self.assertEqual(after["props"]["readDevice"],
                             dict(enabled=True, deviceId="0", segment="LW", address="2",
                                  type="UINT16", length=1, bitStart=-1))
            after["props"].pop("readDevice")
            expected = deepcopy(before)
            expected["props"].pop("readDevice", None)
            self.assertEqual(after, expected)
        tasks = [dict(id=item["id"], checks=plan["checks"]) for item, plan in zip(operations, plans)]
        self.assertEqual([row["kind"] for row in workflow_checks.evaluate(snapshot, tasks, {self.path: raw})],
                         ["widget", "link", "widget", "link"])
        self.assertTrue(all(row["passed"] for row in workflow_checks.evaluate(snapshot, tasks, {self.path: raw})))
        self.assertEqual(snapshot.compare({self.path: raw})["after"]["errors"], 0)
        self.assertEqual(self.path.read_bytes(), baseline)
        self.assertEqual(self.path.with_suffix(".lua").read_bytes(), source)
        with self.assertRaisesRegex(io.TaskError, "distinct widget"):
            render_bindings(snapshot, catalog, name, [changes[0]] * 2, baseline)
        with self.assertRaisesRegex(io.TaskError, "changed since"):
            render_bindings(snapshot, catalog, name, changes, baseline + b" ")

    def test_native_sample_rebind_reads_exact_fields_and_link(self):
        repository = Path(__file__).resolve().parents[4]
        project = next((repository / "doc/new_sample").glob("01_*")) / "project.tnp"
        snapshot, catalog = self.capture(project)
        request = operation("flow_val", "1004")
        output = compile_binding(snapshot, catalog, request)
        entry, = output["files"]
        path = snapshot.root / entry["path"]
        raw = path.read_bytes()
        rendered = render_bindings(snapshot, catalog, entry["path"], entry["changes"], raw)
        results = workflow_checks.evaluate(snapshot, [dict(id=request["id"], checks=output["checks"])],
                                           {path: rendered})
        self.assertTrue(all(row["passed"] for row in results))
        page = io.strict_json(rendered)
        display = next(widget for widget in page["widgets"] if widget["widgetId"] == "flow_val")
        self.assertEqual(display["props"]["readDevice"]["address"], "3")
        self.assertEqual(display["props"]["writeDevice"], {"enabled": False})
        display["props"]["readDevice"]["type"] = "INT16"
        changed = json.dumps(page).encode()
        incorrect = workflow_checks.evaluate(snapshot, [dict(id=request["id"], checks=output["checks"])],
                                             {path: changed})
        self.assertEqual([(row["kind"], row["passed"]) for row in incorrect],
                         [("widget", False), ("link", True)])
        self.assertEqual(path.read_bytes(), raw)

    def test_existing_mirror_updated_and_disagreement_rejected(self):
        native = io.read_json(self.path)
        props = native["widgets"][1]["props"]
        read = dict(props["readDevice"], pointId="1001")
        props["readDevice"] = read
        props["dataBindingConfig"] = dict(readDevice=read, source=dict(type="UINT16", length=1,
            bitStart=-1), formatConfig=dict(type="integer"))
        put(self.path, native)
        snapshot, catalog = self.capture()
        request = operation("description_label")
        plan = compile_binding(snapshot, catalog, request)
        entry, = plan["files"]
        staged = render_bindings(snapshot, catalog, entry["path"], entry["changes"], self.path.read_bytes())
        resulting = io.strict_json(staged)["widgets"][1]["props"]
        self.assertEqual(resulting["readDevice"]["pointId"], "2002")
        self.assertEqual(resulting["dataBindingConfig"]["readDevice"], resulting["readDevice"])
        self.assertEqual(resulting["dataBindingConfig"]["formatConfig"], {"type": "integer"})
        self.assertTrue(all(row["passed"] for row in workflow_checks.evaluate(
            snapshot, [dict(id=request["id"], checks=plan["checks"])], {self.path: staged})))
        props["dataBindingConfig"]["source"]["bitStart"] = 2
        put(self.path, native)
        self.assert_rejected("binding_conflict", request)

    def test_refuses_buttons_writes_explicit_sources_and_custom_properties(self):
        initial = io.read_json(self.path)
        for config, code in [
            (dict(widgetType="button"), "unsupported_binding_target"),
            (dict(props=dict(writeDevice=dict(enabled=True, useDiffAddress=False))), "unsafe_binding_target"),
            (dict(props=dict(bitWriteDevice=dict(enabled=True))), "unsafe_binding_target"),
            (dict(props=dict(interactions=dict(events=[dict(steps=[{"actionType": "variable.write"}])]))),
             "unsafe_binding_target"),
            (dict(props=dict(readDevice=dict(enabled=False, propertyName="visibility"))), "binding_conflict"),
            (dict(props=dict(dataBindingConfig=dict(expressionEnabled=True))), "unsafe_binding_target"),
        ]:
            with self.subTest(code=code, config=config):
                doc = deepcopy(initial)
                doc["widgets"][0].update(config)
                put(self.path, doc)
                self.assert_rejected(code)
        doc = dict(initial, bindings=[dict(controlId="title_label", propertyName="value", variableId="LW5")])
        put(self.path, doc)
        self.assert_rejected("binding_conflict")

    def test_batch_preserves_bytes_order_and_rechecks_numeric_aliases(self):
        raw = b"\xef\xbb\xbf" + self.path.read_bytes().replace(b"\n", b"\r\n")
        self.path.write_bytes(raw)
        snapshot, catalog = self.capture()
        original = deepcopy(snapshot.documents[self.path])
        jobs = [compile_binding(snapshot, catalog, operation(key))["files"][0]
                for key in ("description_label", "title_label")]
        changes = [job["changes"][0] for job in jobs]
        name = jobs[0]["path"]
        combined = render_bindings(snapshot, catalog, name, changes, raw)
        self.assertEqual(combined, render_bindings(snapshot, catalog, name, changes[::-1], raw))
        self.assertTrue(combined.startswith(b"\xef\xbb\xbf"))
        # The replaced readDevice object may have spanned several lines.
        self.assertIn(b"\r\n", combined)
        self.assertNotIn(b"\n", combined.replace(b"\r\n", b""))
        self.path.write_bytes(render_bindings(snapshot, catalog, name, changes[:1], raw))
        sequential = render_bindings(*self.capture(), name, changes[1:], self.path.read_bytes())
        self.assertEqual(combined, sequential)
        self.path.write_bytes(raw)
        self.assertEqual(original,snapshot.documents[self.path])
        device = io.read_json(self.device)
        device["points"][0]["address"] = "02"
        put(self.device,device)
        with self.assertRaises(io.TaskError) as err:
            render_bindings(*self.capture(),name,changes,raw)
        self.assertEqual(err.exception.code,"ambiguous_binding_point")

    def test_refuses_non_read_points_and_unproven_layouts(self):
        initial = io.read_json(self.device)
        for point_fields, code in [
            (dict(accessMode="write"), "point_unreadable"),
            (dict(fields=dict(read_write_type=5)), "point_unreadable"),
            (dict(fields=dict(read_write_type=2)), "point_unreadable"),
            (dict(enabled=False), "point_unreadable"),
            (dict(address="524288"), "invalid_binding_address"),
            (dict(address="2|other"), "invalid_binding_address"),
            (dict(address=2), "invalid_binding_address"),
            (dict(address="0"), "ambiguous_binding_point"),
            (dict(length=2), "invalid_binding_layout"),
            (dict(fields=dict(bit_start=16)), "invalid_binding_layout"),
        ]:
            with self.subTest(point=point_fields):
                device = deepcopy(initial)
                device["points"][1].update(point_fields)
                put(self.device, device)
                self.assert_rejected(code)
        put(self.device, initial)
        doc = io.read_json(self.path)
        doc["widgets"][0]["widgetType"] = "bit_lamp"
        put(self.path, doc)
        self.assert_rejected("incompatible_binding_point")

    def test_generic_modbus_read_uses_the_saved_base_and_checks_span(self):
        fixture = modbus.GenericModbusTcpAddressCheckTests.fixture(address="40002", address_base="1")
        fixture.update(enabled=True, featureFlags=1)
        fixture["driverProperties"]["extProperties"]["tcp_ip"] = "127.0.0.1"
        point = fixture["points"][0]
        other = self.device.with_name("1001.json")
        put(other, fixture)
        request = operation(point=point["pointId"], device="1001")
        snapshot, catalog = self.capture()
        plan = compile_binding(snapshot, catalog, request)
        entry, = plan["files"]
        staged = render_bindings(snapshot, catalog, entry["path"], entry["changes"], self.path.read_bytes())
        self.assertTrue(all(row["passed"] for row in workflow_checks.evaluate(
            snapshot, [dict(id=request["id"], checks=plan["checks"])], {self.path: staged})))
        point["address"] = "2"
        put(other, fixture)
        self.assert_rejected("invalid_binding_address", request)
        point.update(address="65535", dataType="REAL32")
        fixture["driverProperties"]["extProperties"]["address_base"] = "0"
        put(other, fixture)
        self.assert_rejected("invalid_binding_address", request)


if __name__ == "__main__":
    unittest.main()
