"""Exercises persisted picture props, using only a temporary metadata-only gallery."""
import copy
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import project_picture_data as pictures


def table(columns=("label", "实测", "目标"), rows=(("A", 0, None),)):
    return json.dumps(dict(columns=columns, rows=rows), ensure_ascii=False)


def picture(data, source="chart.svg"):
    return dict(widgetType="picture", props=dict(imageSource=source, pic_options={"json-value": data}))


class PictureDataTests(unittest.TestCase):
    def setUp(self):
        gallery = patch.object(pictures, "database_path", return_value=None)
        gallery.start()
        self.addCleanup(gallery.stop)

    def check(self, widget, old=None):
        errors, warnings = [], []
        pictures.validate_picture_data(widget, old, "home.tui/meter", errors, warnings)
        return errors, warnings

    def test_static_single_value_and_container_do_not_require_table_or_binding(self):
        for kind, props in (("picture", dict(imageSource="pump.png")),
                            ("svg", dict(value=0, pic_options=dict(svgParameters=dict(value=0)))),
                            ("container", dict(value=55, maximum=100, imageStates=[dict(pic_options=dict(value="0.55"))]))):
            self.assertEqual(self.check(dict(widgetType=kind, props=props)), ([], []))
        pictures.database_path.assert_not_called()

    def test_single_image_and_state_table_with_unknown_renderer(self):
        for raw in (table(), table(["value"], [["1.5"]]), table(["text"], [["流量"]]),
                    '{"nodes":{"n1":{"text":"A"}}}'):
            errors, warnings = self.check(picture(raw))
            self.assertEqual(errors, [])
            self.assertTrue(warnings)
        state = dict(value="1", **picture(table())["props"])
        widget = dict(widgetType="picture", props=dict(imageStates=[state]))
        self.assertEqual(self.check(widget)[0], [])
        state["pic_options"]["json-value"] = table(rows=[["A", 0]])
        self.assertIn("imageStates[0].pic_options.json-value", self.check(widget)[0][0])

    def test_wrong_key_position_and_table_inputs(self):
        for props in ({"json-value": table()}, {"pic_options": {"json_value": table()}},
                      {"imageStates": [{"json_value": table()}]}):
            self.assertTrue(self.check(dict(widgetType="picture", props=props))[0])
        for raw in ({}, "", "[]", "{}", "not JSON", '{"rows":[]}', '{"columns":["a"]}',
                    table(["x"," x "], []), table([" "], []), table(["x"], [[True]]),
                    table(["value"], [["NaN"]]), table(["value"], [["oops"]]),
                    table(["value"], [[1e16]]), table(rows=[["A", 1]]),
                    table(["text"], [["量"*22000]]), table(["x"], [[0]]*257),
                    table([str(n) for n in range(33)], [])):
            with self.subTest(value=str(raw)[:45]):
                self.assertTrue(self.check(picture(raw))[0])

    def test_existing_invalid_state_survives_reorder_and_unrelated_edits(self):
        old = dict(widgetType="picture", props=dict(imageStates=[
            dict(value="1", **picture("bad")["props"]), dict(value="2", imageSource="other.svg")]))
        widget = copy.deepcopy(old)
        widget["props"]["imageStates"].reverse()
        widget["props"]["value"] = "2"
        self.assertEqual(self.check(widget, old), ([], []))
        widget["props"]["imageStates"][1]["imageSource"] = "changed.svg"
        self.assertTrue(self.check(widget, old)[0])
        self.assertEqual(self.check(picture(table()), picture(table())), ([], []))

    def test_file_check_reports_new_bad_column_but_preserves_untouched_data(self):
        import hmi
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "source"
            shutil.copytree(Path(__file__).resolve().parents[2] / "assets/starter", root)
            manifest = root / "project.tnp"
            file = root / "pages/home.tui"
            page = hmi.read_json(file)
            widget = dict(picture(table(rows=[["A", 1]])), widgetId="new_chart")
            page["widgets"].append(widget)
            def check():
                return hmi.check(manifest, staged={file: json.dumps(page).encode()})
            with patch.object(hmi, "common_picture_file_names", return_value={"chart.svg": ("system", None)}):
                result = check()
                self.assertFalse(result["success"])
                self.assertTrue(any("home.tui/new_chart" in e and "rows[0]" in e for e in result["errors"]))
                file.write_text(json.dumps(page), encoding="utf-8")
                widget["x"] = 20
                self.assertTrue(check()["success"])
                widget["props"] = picture(table())["props"]
                self.assertTrue(check()["success"])

    def test_registered_format_beats_filename_and_user_gallery_is_independent(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"test.db"
            db = sqlite3.connect(path)
            try:
                db.execute("CREATE TABLE bs_file (file_name, file_ext)")
                db.executemany("INSERT INTO bs_file VALUES (?,?)",
                               [(b"chart.svg","png"), ("pump.png","svg")])
                db.commit()
            finally:
                db.close()
            pictures.database_path.return_value = path
            self.assertIn("not an SVG", self.check(picture(table()))[0][0])
            self.assertEqual(self.check(picture(table(), "pump.png"))[0], [])
            self.assertEqual(self.check(picture(table(), "@chart.svg"))[0], [])

    def test_root_table_inherits_single_frame_source_only_for_empty_options(self):
        pictures.database_path.return_value = Path(__file__)
        with patch.object(pictures, "_registered_formats", return_value={"png"}) as formats:
            for key, source in (("imageStates", "imageSource"), ("stateImages", "imageSrc")):
                frame = {source: "pump.png", "pic_options": {}}
                widget = dict(widgetType="picture", props={key: [frame], "pic_options": {"json-value": table()}})
                self.assertIn("props.pic_options.json-value: The registered resource is not an SVG", self.check(widget)[0][0])
                self.assertEqual(formats.call_args.args[-1], "pump.png")
                formats.reset_mock()
                self.assertEqual(self.check(widget, copy.deepcopy(widget)), ([], []))
                for frames in ([frame, dict(imageSource="other.svg")], [dict(frame, useImage=False)],
                               [dict(frame, pic_options=dict(state=0))]):
                    widget["props"][key] = frames
                    errors, warnings = self.check(widget)
                    self.assertFalse(errors)
                    self.assertTrue(warnings)
                formats.assert_not_called()

    def test_batches_deduplicate_while_retaining_errors_by_widget(self):
        pending, errors, warnings = [], [], []
        pictures.database_path.return_value = Path(__file__)
        with patch.object(pictures, "_registered_formats", return_value={"svg"}):
            for i in [0, *range(31)]:
                pictures.validate_picture_data(picture(table(), f"r{i}.svg"), None,
                                               f"page/c{len(pending)}", errors, warnings, pending)
        def answer(requests, database):
            return [dict(valid=item["shortFileName"] != "r0.svg", error="Invalid pie chart columns.")
                    for item in requests]
        with patch.object(pictures.picture_data, "query", side_effect=answer) as reader:
            summary = pictures.validate_pending(pending, errors, warnings)
        self.assertEqual(summary, dict(passed=30, rejected=1, unavailable=0))
        self.assertEqual([len(call.args[0]) for call in reader.call_args_list], [30, 1])
        self.assertEqual([e.split(":")[0] for e in errors], ["page/c0", "page/c1"])
        self.assertTrue(all("Invalid pie chart columns." in e for e in errors))
        self.assertEqual(warnings, [])

    def test_portable_picture_uses_exact_project_database_for_native_check(self):
        pending, errors, warnings = [], [], []
        project = Path(__file__)
        catalog = {"local.svg": ("project", project)}
        with patch.object(pictures, "_registered_formats", return_value={"svg"}) as formats:
            pictures.validate_picture_data(picture(table(), "@local.svg"), None, "page/chart",
                                           errors, warnings, pending, catalog)
            self.assertEqual(formats.call_args.args[0], project)
            self.assertEqual(pending[0][:3], (project, "local.svg", table()))
            self.assertEqual((errors, warnings), ([], []))
        pictures.database_path.assert_not_called()

    def test_native_unsupported_svg_and_unverified_source_are_distinct(self):
        pending = [(Path(__file__), name, table(), f"{name}: ") for name in ["no.svg", "gone.svg"]]
        errors, warnings = [], []
        with patch.object(pictures.picture_data, "query", return_value=[
                dict(valid=False, error="No editable json-value."), dict(error="Cannot read source.")]):
            summary = pictures.validate_pending(pending, errors, warnings)
        self.assertEqual(summary, dict(passed=0, rejected=1, unavailable=1))
        self.assertEqual(errors, ["no.svg: No editable json-value."])
        self.assertEqual(warnings, ["gone.svg: Cannot read source."])
        errors.clear()
        with patch.object(pictures.picture_data, "query", side_effect=ValueError("old designer")):
            summary = pictures.validate_pending(pending, errors, warnings)
        self.assertEqual(summary, dict(passed=0, rejected=0, unavailable=2))
        self.assertEqual(errors, [])
        self.assertIn("old designer", warnings[-1])

    def test_no_probe_launch_and_exact_batch_identity(self):
        native = pictures.picture_data
        req = [dict(shortFileName="示例.svg", jsonValue=table())]
        with tempfile.TemporaryDirectory() as tmp, patch.object(native.subprocess, "run") as run:
            app = Path(tmp).resolve() / "hmi_designer-qa.exe"
            db = app.with_name("gallery.db")
            db.write_bytes(b"fixture")
            app.write_bytes(b"old --picture-data-other\0")
            with self.assertRaisesRegex(ValueError, "does not support"):
                native.query(req, db, app)
            run.assert_not_called()
            app.write_bytes(b"fixture --picture-data\0")
            response = dict(success=True, readOnly=True, results=[dict(shortFileName="示例.svg", valid=True)])
            run.return_value = SimpleNamespace(returncode=0, stdout=json.dumps(response).encode())
            self.assertTrue(native.query(req, db, app)[0]["valid"])
            self.assertEqual(json.loads(run.call_args.kwargs["input"])["requests"], req)
            self.assertNotIn(req[0]["jsonValue"], run.call_args.args[0])
            response["results"][0]["shortFileName"] = "other.svg"
            run.return_value.stdout = json.dumps(response).encode()
            with self.assertRaisesRegex(ValueError, "mismatched"):
                native.query(req, db, app)


if __name__ == "__main__":
    unittest.main()
