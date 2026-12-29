"""Exercise sequence validation reuse and current-input dependency checks."""
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import hmi
import sequence_cache


def encode(document):
    return json.dumps(document).encode("utf-8")


def rewrite_with_same_metadata(path, content):
    previous = path.stat()
    if len(content) != previous.st_size:
        raise AssertionError("the test rewrite must preserve size")
    path.write_bytes(content)
    os.utime(path, ns=(previous.st_atime_ns, previous.st_mtime_ns))


class ValidationReuseTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="hmi-validation-reuse-")
        self.addCleanup(temp.cleanup)
        directory = Path(temp.name)
        self.project = directory / "project"
        self.skill = directory / "skill"
        shutil.copytree(hmi.SKILL / "assets/starter", self.project)
        self.manifest = self.project / "project.tnp"
        self.home = self.project / "pages/home.tui"
        self.details = self.project / "pages/details.tui"
        self.page = hmi.read_json(self.home)
        self.props = self.page["widgets"][0]["props"]

    def check(self, staged=None):
        return hmi.check(self.manifest, staged={} if staged is None else staged)

    def assert_success(self, result):
        self.assertTrue(result["success"], result["errors"])

    def assert_error(self, result, fragment):
        self.assertFalse(result["success"])
        self.assertTrue(any(fragment in error for error in result["errors"]), result["errors"])

    def test_reuses_facts_but_sees_staged_and_same_metadata_rewrites(self):
        self.props["qaAddress"] = {"deviceId": "0", "segment": "LW", "address": "0"}
        original = encode(self.page)
        self.home.write_bytes(original)
        changed = original.replace(b'"deviceId": "0"', b'"deviceId": "8"')
        expected = self.check()
        invalid = self.check({self.home: changed})
        self.assert_error(invalid, "qaAddress refers to a missing device")
        with sequence_cache.session():
            self.assertEqual(self.check(), expected)
            with patch.object(hmi, "address_targets", side_effect=AssertionError("address scan repeated")), \
                 patch.object(hmi, "catalog_type_differences", side_effect=AssertionError("type scan repeated")):
                self.assertEqual(self.check({self.home: original}), expected)
            self.assertEqual(self.check({self.home: changed}), invalid)
            self.assertEqual(self.check(), expected)
            rewrite_with_same_metadata(self.home, changed)
            result = self.check()
            self.assert_error(result, "qaAddress refers to a missing device")
            self.assertNotEqual(result, expected)
            rewrite_with_same_metadata(self.home, original)
            self.assertEqual(self.check(), expected)
        self.assertEqual(self.check(), expected)

    def test_malformed_staged_json_keeps_its_strict_error_and_can_be_repaired(self):
        original = self.home.read_bytes()
        malformed = '{"ui_code": "home", "ui_code": "home"}'
        with sequence_cache.session(), patch.object(hmi, "strict_json_loads", wraps=hmi.strict_json_loads) as parser:
            expected = self.check({self.home: original})
            for _ in range(2):
                with self.assertRaisesRegex(ValueError, "Duplicate JSON key: ui_code"):
                    self.check({self.home: malformed.encode("utf-8")})
            self.assertEqual(sum(call.args == (malformed,) for call in parser.call_args_list), 2)
            self.assertEqual(self.check({self.home: original}), expected)

    def test_device_page_and_event_dependencies_are_rechecked(self):
        self.props["qaAddress"] = {"deviceId": "8", "segment": "4x", "address": "1"}
        self.props["interactions"] = {"events": [{"id": "caller", "steps": [
            {"actionType": "event.invoke", "parameters": {"eventId": "child"}}
        ]}]}
        self.page["widgets"].append({"widgetId": "host", "widgetType": "tab", "props": {
            "value": [{"id": "details"}]
        }})
        self.home.write_bytes(encode(self.page))
        self.details.write_bytes(encode({"ui_code": "details", "widgets": [{
            "widgetId": "trigger", "widgetType": "label",
            "props": {"interactions": {"events": [{"id": "child", "steps": []}]}}
        }]}))
        device = self.project / "device/8.json"
        device.write_bytes(encode({
            "schemaVersion": 1, "deviceId": "8", "driverId": "modbus_tcp",
            "driver": {"companyName": "QA"}, "interface": {"mode": 2},
            "driverProperties": {"extProperties": {"model": "Modbus TCP"}},
            "connection": {"port": 502, "ipAddress": "127.0.0.1"},
        }))
        with sequence_cache.session():
            self.assert_success(self.check())
            self.assert_error(self.check({device: None}), "qaAddress refers to a missing device")
            self.assert_error(self.check({self.details: None}), "refers to missing page 'details'")
            self.assert_error(self.check({self.details: encode({"ui_code": "details", "widgets": []})}),
                              "event.invoke refers to removed event child")
            self.assert_success(self.check())
            self.details.rename(self.details.with_suffix(".bak"))
            self.assert_error(self.check(), "refers to missing page 'details'")

    def test_catalog_type_change_with_same_file_size_and_mtime(self):
        catalogs = self.skill / "catalogs"
        controls = catalogs / "controls"
        fields = controls / "fields"
        fields.mkdir(parents=True)
        original_catalogs = hmi.SKILL / "catalogs"
        shutil.copyfile(original_catalogs / "widget-types.json", catalogs / "widget-types.json")
        for name in ("generation-policy.json", "authoritative-index.json", "pipe-endpoints.json"):
            shutil.copyfile(original_catalogs / "controls" / name, controls / name)
        label = fields / "label.json"
        original = encode({"fields": [{"pathComponents": ["props", "text"], "type": "string"}]})
        label.write_bytes(original)
        fragment = "props.text differs from the catalog default type number"
        with patch.object(hmi, "SKILL", self.skill), sequence_cache.session():
            self.assertFalse(any(fragment in item for item in self.check()["warnings"]))
            rewrite_with_same_metadata(label, original.replace(b'"string"', b'"number"'))
            result = self.check()
            self.assert_success(result)
            self.assertTrue(any(fragment in item for item in result["warnings"]), result["warnings"])
            rewrite_with_same_metadata(label, original)
            self.assertFalse(any(fragment in item for item in self.check()["warnings"]))

    def test_resource_registration_is_rechecked_on_unchanged_page(self):
        self.page["backgroundImage"] = "asset.svg"
        self.home.write_bytes(encode(self.page))
        gallery = self.project / "resources/hmi_picture_custom.db"
        gallery.parent.mkdir()
        with closing(sqlite3.connect(gallery)) as db, db:
            db.execute("CREATE TABLE bs_file (file_name TEXT)")
            db.execute("INSERT INTO bs_file VALUES ('asset.svg')")
        with sequence_cache.session():
            initial = self.check()
            self.assert_success(initial)
            self.assertEqual(initial["pictureReferenceCounts"], {"project": 1})
            before = gallery.stat()
            with closing(sqlite3.connect(gallery)) as db, db:
                db.execute("UPDATE bs_file SET file_name = 'Asset.svg'")
            os.utime(gallery, ns=(before.st_atime_ns, before.st_mtime_ns))
            self.assert_error(self.check(), "picture file name case does not match")


class RepeatedPageTest(unittest.TestCase):
    def test_page_strings_are_bounded_and_keep_strict_values(self):
        pool = hmi._PageStrings()
        sample = '{"WidgetTitle":["x",false,null,3],"other":"WidgetTitle","a":"1","b":1}'
        a = hmi.strict_json_loads(sample, strings=pool)
        b = hmi.strict_json_loads(sample, strings=pool)
        self.assertEqual(a, hmi.strict_json_loads(sample))
        self.assertIs(next(iter(a)), next(iter(b)))
        self.assertIs(a["other"], b["other"])
        a["WidgetTitle"][0] = "changed"
        self.assertEqual(b["WidgetTitle"][0], "x")
        for text in ('{"x":true,"x":false}', '{"x":NaN}', '{"x":-Infinity}'):
            with self.assertRaises(ValueError):
                hmi.strict_json_loads(text, strings=pool)
        src = {str(i):"q"*100 for i in range(1024)}
        self.assertEqual(hmi.strict_json_loads(json.dumps(src), strings=pool), src)
        self.assertLessEqual(len(pool), 512)
        self.assertNotIn("q"*100, pool)

    def test_type_checks_always_use_current_values_and_camera_scope(self):
        for expected, good, bad in (
                ("boolean", False, 0), ("integer", 1, True), ("integer", 2, 2.0),
                ("number", 0.1, True), ("number", 5, float("inf")),
                ("string", "", None), ("array", [], {}), ("object", {}, []),
                ("null", None, 0)):
            self.assertTrue(hmi.matches_catalog_type(good, expected))
            self.assertFalse(hmi.matches_catalog_type(bad, expected))
        self.assertTrue(hmi.matches_catalog_type([], "unpublished"))
        fields = [dict(pathComponents=["props","scene3d","camera","yaw"], type="integer")]
        item = dict(widgetType="scene3d", props=dict(scene3d=dict(camera=dict(yaw=1.5))))
        self.assertFalse(list(hmi.catalog_type_differences(item, fields)))
        item["props"]["scene3d"]["camera"]["yaw"] = "1"
        self.assertEqual(list(hmi.catalog_type_differences(item, fields)),
                         [("props.scene3d.camera.yaw", "number")])

    def test_repeated_layout_preserves_order_names_and_reference_refresh(self):
        import example_layout as layout

        def make(kind, count=10):
            return dict(widgets=[dict(widgetType=kind, x=i*60, y=i*10) for i in range(count)])

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            examples = root/"samples"
            examples.mkdir()
            ref = examples/"base.tui"
            ref.write_bytes(encode(make("lcd")))
            original = make("lcd")
            reverse = dict(widgets=original["widgets"][::-1])
            pages = [make("label"), make("label"), original, original, reverse, make("lcd", 8), original]
            inputs = [(root/f"{i}.tui", page) for i,page in enumerate(pages)]
            with patch.object(layout, "EXAMPLES", examples):
                expected = [match for record in inputs for match in layout.review([record])][:5]
                with patch.object(layout, "matched_count", wraps=layout.matched_count) as compare:
                    actual = layout.review(inputs)
                    self.assertEqual(compare.call_count, 5)
                self.assertEqual(actual, expected)
                self.assertEqual([m["page"] for m in actual], ["2.tui","3.tui","4.tui","6.tui"])
                rewrite_with_same_metadata(ref, encode(make("alt")))
                self.assertEqual(layout.review(inputs), [])
                ref.write_bytes(encode(make("lcd")))
                self.assertEqual(len(layout.review([(root/f"{i}.tui",original) for i in range(10)])), 5)


if __name__ == "__main__":
    unittest.main()
