"""Static change reports on real saved and staged project snapshots."""

from copy import copy, deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from test_project_changes import build, put

import hmi_tasks as io
from project_changes import Snapshot
from workflow_delta import SAMPLE_LIMIT, compare


def address(offset, **fields):
    return dict(deviceId="0", segment="LW", address=str(offset), type="UINT16", length=1, **fields)


def series(identifier, offset):
    return dict(id=identifier, binding=dict(readDevice=address(offset, enabled=True)))


def widget(identifier, kind, **props):
    return dict(widgetId=identifier, widgetType=kind, props=props)


def staged(snapshot, documents):
    payload = {path: (json.dumps(doc).encode("utf-8") if isinstance(doc, dict) else doc)
               for path, doc in documents.items()}
    candidate = copy(snapshot)
    candidate.documents = snapshot.overlay(payload)
    return candidate


class WorkflowDeltaTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve() / "line"
        self.manifest = build(self.root, pages=2)
        self.page = self.root / "pages/home.tui"
        self.script = self.page.with_suffix(".lua")
        self.device = self.root / "device/local_hmi.json"

    def test_reorder_and_lua_line_shifts_preserve_existing_relationships(self):
        page = io.read_json(self.page)
        page["widgets"].append(widget("trend", "chart", chartBindings=[series("a", 0), series("b", 2)]))
        page["bindings"] = [dict(controlId="title_label", propertyName=prop, variableId=point)
                            for prop, point in (("text", "1001"), ("visible", "2002"))]
        put(self.page, page)
        self.script.write_bytes(b'ui:readByID("1001")\nui:readByID(dynamic)\n')
        snapshot = Snapshot(self.manifest)
        page["widgets"][-1]["props"]["chartBindings"].reverse()
        page["bindings"].reverse()
        page["widgets"].reverse()
        device = deepcopy(snapshot.documents[self.device])
        device["points"].reverse()
        other = staged(snapshot, {self.page: page, self.device: device,
                                  self.script: b'-- moved\n\n' + snapshot.documents[self.script]})
        self.assertFalse(compare(snapshot, other)["changed"])
        self.assertEqual(compare(snapshot, snapshot), compare(snapshot, other))
        self.assertEqual(compare(snapshot, snapshot), compare(other, snapshot))

    def test_repeated_lua_links_and_reviews_keep_multiplicity(self):
        self.script.write_bytes(b'ui:writeByID("1001", 8)\nui:writeByID("1001", 9)\n'
                                b'ui:readByID(dynamic)\nui:readByID(dynamic)\n')
        snapshot = Snapshot(self.manifest)
        other = staged(snapshot, {self.script: b'-- keep-private-comment\nui:writeByID("1001", 9)\n'
                                              b'ui:readByID(dynamic)\n'})
        delta = compare(snapshot, other)
        self.assertTrue(delta["changed"])
        self.assertFalse(delta["crossModule"])
        self.assertEqual(delta["modules"], ["script"])
        self.assertEqual((delta["references"]["removed"], delta["references"]["added"]), (1, 0))
        self.assertEqual(delta["writeImpact"]["removed"], 1)
        self.assertEqual(delta["reviews"]["byCategory"], {"luaDynamicPoint": {"removed": 1}})
        sample, = delta["references"]["samples"]
        self.assertEqual(sample["target"], dict(kind="point", id="1001", deviceId="0"))
        self.assertNotIn("keep-private", json.dumps(delta))
        self.assertNotIn(str(self.root), json.dumps(delta))

    def test_series_binding_swap_is_visible_despite_identical_targets_in_aggregate(self):
        page = io.read_json(self.page)
        page["widgets"].append(widget("TrendDisplay", "chart", chartBindings=[series("one", 0), series("two", 2)]))
        put(self.page, page)
        snapshot = Snapshot(self.manifest)
        page["widgets"][-1]["props"]["chartBindings"] = [series("two", 0), series("one", 2)]
        delta = compare(snapshot, staged(snapshot, {self.page: page}))
        self.assertEqual(delta["references"]["byCategory"], {"chart": dict(added=2, removed=2)})
        self.assertEqual({row["source"]["id"] for row in delta["references"]["samples"]}, {"TrendDisplay"})
        self.assertEqual(delta["writeImpact"]["byCategory"], {})

    def test_point_address_access_and_layout_change_propagate_to_lua_write(self):
        self.script.write_bytes(b'ui:writeByID("1001", 1)\n')
        snapshot = Snapshot(self.manifest)
        device = deepcopy(snapshot.documents[self.device])
        point = device["points"][0]
        point.update(address="42", dataType="INT32", accessMode="read")
        point["fields"]["read_write_type"] = 0
        other = staged(snapshot, {self.device: device})
        delta = compare(snapshot, other)
        self.assertEqual(delta["objects"]["byCategory"], {"point": {"modified": 1}})
        self.assertEqual(delta["writeImpact"]["byCategory"], {"script": dict(added=1, removed=1)})
        writes = delta["writeImpact"]["samples"]
        self.assertEqual(writes[0]["target"], writes[1]["target"])
        self.assertNotEqual(writes[0]["targetStateFingerprint"], writes[1]["targetStateFingerprint"])

    def test_cross_module_relink_matches_saved_snapshot_and_omits_content(self):
        page = io.read_json(self.page)
        page["widgets"].append(widget("trend", "chart", chartBindings=[series("pressure", 0)]))
        put(self.page, page)
        manifest = io.read_json(self.manifest)
        manifest["history"]["groups"] = [dict(groupId="archive", points=[dict(deviceId="0", pointId="1001")])]
        manifest["events"]["events"] = [dict(eventId="alarm", source=dict(deviceId="0", pointId="1001"),
                                             notification=address(0, enabled=True), message="keep-private-message")]
        manifest["security"]["users"] = [dict(userId="keep-private-user", password="keep-private-password")]
        put(self.manifest, manifest)
        template = self.root / ".tn-ai/templates/unit_1.json"
        template.parent.mkdir(parents=True)
        inheritance = dict(projectId=manifest["projectId"], pageId="unit_1", template="home", points={"role":"1001"})
        put(template, inheritance)
        device_path = self.device.with_name("bus.json")
        device = dict(deviceId="bus", connection=dict(password="keep-private-device"), points=[
            dict(pointId="start", segment="4x", address="10"), dict(pointId="stop", segment="4x", address="11")],
            members=[dict(pointId="start")])
        put(device_path, device)
        snapshot = Snapshot(self.manifest)
        page["widgets"][-1]["props"]["chartBindings"][0] = series("pressure", 2)
        page["widgets"].pop(0)
        page["widgets"].append(widget("new_label", "label", text="keep-private-widget"))
        manifest["history"]["groups"][0]["points"][0]["pointId"] = "2002"
        manifest["events"]["events"][0]["source"]["pointId"] = "2002"
        manifest["events"]["events"][0]["notification"]["address"] = "2"
        inheritance["points"]["role"] = "2002"
        device["members"][0]["pointId"] = "stop"
        script = b'ui:readByID("2002")\n-- keep-private-comment'
        documents = {self.page: page, self.manifest: manifest, template: inheritance, device_path: device,
                     self.script: script}
        planned = compare(snapshot, staged(snapshot, documents))
        for path, doc in documents.items():
            if isinstance(doc, dict):
                put(path, doc)
            else:
                path.write_bytes(doc)
        self.assertEqual(planned, compare(snapshot, Snapshot(self.manifest)))
        self.assertTrue(planned["crossModule"])
        for category in ("alarm", "chart", "device", "history", "script", "template"):
            self.assertIn(category, planned["references"]["byCategory"])
        self.assertEqual(planned["objects"]["byCategory"], {"widget": dict(added=1, removed=1)})
        self.assertEqual(planned["writeImpact"]["byCategory"], {"alarm": dict(added=1, removed=1)})
        rendered = json.dumps(planned)
        self.assertNotIn("keep-private", rendered)
        self.assertNotIn(json.dumps(str(self.root))[1:-1], rendered)
        self.assertNotIn(self.root.as_posix(), rendered)

    def test_unpaired_script_object_and_bounded_complete_fingerprint(self):
        snapshot = Snapshot(self.manifest)
        new_script = self.script.with_name("new.lua")
        fresh = staged(snapshot, {new_script: b'-- keep-private'})
        self.assertEqual(compare(snapshot, fresh)["objects"]["byCategory"], {"script": {"added": 1}})
        self.assertEqual(compare(fresh, snapshot)["objects"]["byCategory"], {"script": {"removed": 1}})

        page = deepcopy(snapshot.documents[self.page])
        page["widgets"].extend(widget(f"additional{i:02d}", "label") for i in range(SAMPLE_LIMIT + 2))
        first = compare(snapshot, staged(snapshot, {self.page: page}))
        page["widgets"][-1]["widgetId"] = "zzz_different"
        second = compare(snapshot, staged(snapshot, {self.page: page}))
        self.assertEqual(first["objects"], second["objects"])
        self.assertGreater(first["objects"]["omitted"], 0)
        self.assertEqual(len(first["objects"]["samples"]), SAMPLE_LIMIT)
        self.assertNotEqual(first["fingerprint"], second["fingerprint"])


if __name__ == "__main__":
    unittest.main()
