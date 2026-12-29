"""No model/app launch: live native gallery changes and validation contracts."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
from contextlib import closing, contextmanager

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import picture_lookup
import picture_db
import hmi


class LivePictureQueries(unittest.TestCase):
    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.db)) as db:
            with db:
                yield db

    def setUp(self):
        self.room = tempfile.TemporaryDirectory()
        self.addCleanup(self.room.cleanup)
        self.db = Path(self.room.name) / "gallery.db"
        with self.connection() as db:
            db.executescript('''CREATE TABLE bs_dir(dir_id TEXT,dir_name TEXT,parent_dir_id TEXT,dir_key TEXT);
                INSERT INTO bs_dir VALUES('normal','Normal','','normal');
                CREATE TABLE bs_file(file_name BLOB,dir_id TEXT,file_ext TEXT,file_count INT,file_cont BLOB,
                ai_name TEXT,ai_subject TEXT,ai_aliases TEXT,ai_features TEXT,ai_main_color TEXT,ai_style TEXT,
                ai_description TEXT,ai_review_status TEXT,picture_display_name TEXT,picture_usages TEXT);
                CREATE INDEX files_by_name ON bs_file(file_name COLLATE NOCASE);''')

    def test_path_rechecks_symlinks_and_windows_reparse_points(self):
        import stat
        from types import SimpleNamespace
        original = Path.lstat
        for mode, attributes in ((stat.S_IFLNK, 0), (stat.S_IFDIR, 0x400)):
            def fake(path):
                if path == self.db.parent:
                    return SimpleNamespace(st_mode=mode, st_file_attributes=attributes)
                return original(path)
            with patch.object(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400, create=True), \
                    patch.object(Path, "lstat", fake):
                with self.assertRaisesRegex(ValueError,"reparse point"):
                    picture_db.database_path(self.db)
            self.assertEqual(picture_db.database_path(self.db), self.db.resolve())

    def insert(self, name="new_live_valve.svg"):
        with self.connection() as db:
            db.execute('INSERT INTO bs_file VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (name,'normal','svg',1,b'<svg xmlns="http://www.w3.org/2000/svg"/>',
                        'live valve','valve','valve','','green','', 'current fixture','reviewed-appearance',name,''))

    def check_widgets(self, *widgets):
        root = Path(self.room.name).resolve() / "source"
        if not root.exists():
            shutil.copytree(Path(__file__).resolve().parents[2] / "assets/starter", root)
        page = root / "pages/home.tui"
        layout = hmi.read_json(page)
        layout["widgets"] = [dict(layout["widgets"][0], widgetId=f"w{idx}", widgetType=kind, props=props)
                             for idx, (kind, props) in enumerate(widgets)]
        with patch.dict(os.environ, {"TN_HMI_PICTURE_DATABASE": str(self.db),
                                     "TN_HMI_USER_PICTURE_DATABASE": str(root / "absent.db")}):
            return hmi.check(root / "project.tnp", deep=False, staged={page: json.dumps(layout).encode()})

    def test_viewer_sources_are_external_but_explicit_icons_and_picture_paths_are_checked(self):
        self.insert("stock.svg")
        props = {"imageSource": "https://example.invalid/a", "imageStates": [{"imageSource": "assets/movie.mp4"}],
                 "iconSource": {"image": "@stock.svg"}, "fileName": "manual.pdf", "resourceKey": "unrelated",
                 "data": {"imageSource": "ignored.svg", "img": "ignored.svg", "image": "ignored.svg"}}
        result = self.check_widgets(*[(kind, props) for kind in ("web", "pdf", "cad", "inference", "map_view", "video")])
        self.assertTrue(result["success"], result["errors"])
        self.assertEqual(result["pictureReferenceCounts"], {"system": 1})
        self.assertTrue(result["pictureReferencesPortable"] and result["pictureReferencesVerified"])
        props.update(fallbackImageSource="absent.svg", iconSource={"imageStates": [{"imageSource": "missing.svg"}]})
        result = self.check_widgets(("web", props), ("picture", {"imageSource": props["imageSource"]}))
        self.assertEqual(len(result["errors"]), 3, result["errors"])
        for field in ("w0: props.fallbackImageSource", "w0: props.iconSource.imageStates[0].imageSource",
                      "w1: props.imageSource"):
            self.assertTrue(any(field in error for error in result["errors"]), result["errors"])
        self.assertFalse(result["pictureReferencesVerified"])

    def test_embedded_tree_toolbar_switch_and_state_references_report_exact_locations(self):
        self.insert("ok.svg")
        switch = {"enabled": True, "params": {"startImageSource": "start.svg", "endImageSource": "end.svg",
                                              "imageSource": "unused.svg"}}
        widgets = [("edit", {"iconSource": {"image": "icon.svg", "imageSource": "source.svg",
                                            "fallbackImageSource": "fallback.svg"}}),
                   ("tree", {"treeIcons": {"folder": "folder.svg", "child": "child.svg"},
                             "nodes": [{"img": "parent.svg", "children": [{"img": "nested.svg"}]}]}),
                   ("toolbar", {"buttons": [{"image": "button.svg"}]}),
                   ("picture", {"imageStates": [{"imageSource": "state.svg"}], "animations": {"image_switch": switch}})]
        result = self.check_widgets(*widgets)
        paths = ["iconSource.image", "iconSource.imageSource", "iconSource.fallbackImageSource",
                 "treeIcons.folder", "treeIcons.child", "nodes[0].img", "nodes[0].children[0].img",
                 "buttons[0].image", "imageStates[0].imageSource", "animations.image_switch.params.startImageSource",
                 "animations.image_switch.params.endImageSource"]
        self.assertEqual(result["pictureReferenceCounts"], {"missing": len(paths)})
        for path in paths:
            self.assertTrue(any("props." + path + ":" in e for e in result["errors"]), result["errors"])
        del switch["params"]["endImageSource"]
        self.assertIn(("props.animations.image_switch.params.imageSource", "unused.svg"),
                      list(hmi.picture_references(widgets[-1][1])))
        switch["enabled"] = "false"
        result = self.check_widgets(("picture", {"imageSource": "ok.svg", "animations": {"image_switch": switch}}))
        self.assertTrue(result["success"], result["errors"])
        self.assertEqual(result["pictureReferenceCounts"], {"system": 1})

    def test_legacy_toolbar_aliases_are_system_only_after_an_exact_miss(self):
        for name in ("debug_base.svg", "legacy_user_om_tool_save_static.svg", "legacy_user_com_tool_run_static.svg"):
            self.insert(name)
        toolbar = ("toolbar", {"buttons": [{"image": "@com_tool_debug.png"}, {"image": "com_tool_save.png"},
                                          {"image": "com_tool_run.png"}]})
        result = self.check_widgets(toolbar)
        self.assertTrue(result["success"] and result["pictureReferencesVerified"], result["errors"])
        self.assertEqual(result["pictureReferenceCounts"], {"system": 3})
        result = self.check_widgets(toolbar, ("picture", {"imageSource": "com_tool_debug.png"}))
        self.assertEqual(len(result["errors"]), 1, result["errors"])
        self.assertIn("w1: props.imageSource", result["errors"][0])
        self.assertFalse(result["pictureReferencesVerified"])
        self.insert("com_tool_debug.png")
        with self.connection() as db:
            db.execute("DELETE FROM bs_file WHERE file_name='debug_base.svg'")
        self.assertTrue(self.check_widgets(toolbar)["success"])
        self.assertFalse(self.check_widgets(("toolbar", {"buttons": [{"image": "com_tool_missing.png"}]}))["success"])

    def test_picture_case_mismatch_is_located_and_not_verified(self):
        self.insert("Valve.svg")
        result = self.check_widgets(("picture", {"imageSource": "@valve.svg"}))
        self.assertFalse(result["success"])
        self.assertFalse(result["pictureReferencesVerified"])
        self.assertFalse(result["pictureReferencesPortable"])
        self.assertEqual(result["pictureReferenceCounts"], {"caseMismatch": 1})
        self.assertTrue(any("w0: props.imageSource" in err and "case" in err for err in result["errors"]))
        self.assertTrue(self.check_widgets(("picture", {"imageSource": "@Valve.svg"}))["pictureReferencesVerified"])
        mixed = self.check_widgets(("picture", {"imageSource": "@Valve.svg"}),
                                   ("picture", {"imageSource": "@valve.svg"}))
        self.assertEqual(mixed["pictureReferenceCounts"], {"system": 1, "caseMismatch": 1})
        self.assertEqual(len(mixed["errors"]), 1)
        self.assertIn("w1: props.imageSource", mixed["errors"][0])

    def test_no_native_tool_never_reads_a_skill_snapshot(self):
        with patch.object(picture_lookup, "native_helper_path", return_value=None), \
                patch.object(Path, "read_text", side_effect=AssertionError("No skill catalog reads")):
            lookup = picture_lookup.Lookup()
            with self.assertRaisesRegex(ValueError, "snapshot fallback"):
                lookup.search("valve image")

    def test_database_existence_tracks_add_delete_and_is_separate_from_ai_policy(self):
        self.insert()
        self.insert("material_existing.svg")
        with self.connection() as db:
            db.execute("INSERT INTO bs_dir VALUES('material','Material','','icon_library.material')")
            db.execute("UPDATE bs_file SET dir_id='material' WHERE file_name='material_existing.svg'")
        with patch.dict(os.environ, {"TN_HMI_PICTURE_DATABASE":str(self.db)}):
            names = picture_db.registered_names(["new_live_valve.svg","material_existing.svg","missing.svg"])
            self.assertEqual(names, {"new_live_valve.svg","material_existing.svg"})
            with self.connection() as db:
                db.execute('DELETE FROM bs_file WHERE file_name=?', ('new_live_valve.svg',))
            self.assertEqual(picture_db.registered_names(["new_live_valve.svg"]), set())

    def test_checker_distinguishes_missing_from_unverified(self):
        errors, warnings = [], []
        hmi.validate_picture_reference('missing.svg','field',None,errors,warnings)
        self.assertFalse(errors)
        self.assertIn('not verified',warnings[0])
        hmi.validate_picture_reference('missing.svg','field',set(),errors,[])
        self.assertTrue(errors)

    def test_live_name_validation_preserves_utf8_gbk_and_ascii_case(self):
        original = "old_ascii_\u56fe\u7247.svg"
        self.insert(original.encode("gbk"))
        with patch.dict(os.environ, {"TN_HMI_PICTURE_DATABASE":str(self.db)}):
            self.assertEqual(picture_db.registered_names(["OLD_ASCII_\u56fe\u7247.SVG"]), {original})
        errors = []
        hmi.validate_picture_reference('assets/image.svg','field',None,errors,[])
        self.assertTrue(errors)

    def test_project_user_and_system_references_resolve_by_location_not_prefix(self):
        root = Path(self.room.name).resolve() / "source"
        shutil.copytree(Path(__file__).resolve().parents[2] / "assets/starter", root)
        project = root / "resources/hmi_picture_custom.db"
        project.parent.mkdir(exist_ok=True)
        user = root.parent / "user.db"
        self.insert("shared.svg")
        self.insert("same.svg")
        self.insert("stock.svg")
        for path, entries in [(user, [(b"personal.svg", b"my copy"), (b"shared.svg", b"different"),
                                     (b"same.svg", b'<svg xmlns="http://www.w3.org/2000/svg"/>')]),
                              (project, [("shared.svg", b"project copy"), ("local.svg", b"local")])]:
            with closing(sqlite3.connect(path)) as db, db:
                db.execute("CREATE TABLE bs_file(file_name, file_cont, file_ext)")
                db.executemany("INSERT INTO bs_file VALUES (?,?,'svg')", entries)
        manifest = root / "project.tnp"
        page = root / "pages/home.tui"
        doc, layout = hmi.read_json(manifest), hmi.read_json(page)
        doc["settings"]["site"]["sys_logo_icon"] = "@stock.svg"
        layout["backgroundImage"] = "@@local.svg"
        props = layout["widgets"][0]["props"]
        props.update(iconSource="shared.svg", imageSource="@same.svg")
        def check():
            return hmi.check(manifest, staged={manifest: json.dumps(doc).encode(), page: json.dumps(layout).encode()})
        with patch.dict(os.environ, {"TN_HMI_PICTURE_DATABASE": str(self.db),
                                     "TN_HMI_USER_PICTURE_DATABASE": str(user)}):
            result = check()
            self.assertTrue(result["success"], result["errors"])
            self.assertTrue(result["pictureReferencesVerified"] and result["pictureReferencesPortable"])
            self.assertEqual(result["pictureReferenceCounts"], dict(project=2, system=2))
            props["iconSource"] = "personal.svg"
            result = check()
            self.assertTrue(result["success"] and result["pictureReferencesVerified"])
            self.assertFalse(result["pictureReferencesPortable"])
            self.assertTrue(any("iconSource" in w and "personal.svg" in w for w in result["warnings"]))
            props["iconSource"] = "@missing.svg"
            doc["settings"]["site"]["sys_logo_icon"] = "@also_missing.svg"
            result = check()
            self.assertFalse(result["success"])
            for field in ("iconSource", "settings.site.sys_logo_icon"):
                self.assertTrue(any(field in e for e in result["errors"]), result["errors"])
            other = root.parent / "without_resources"
            self.assertEqual(picture_db.resolve_references(other, {"@shared.svg"})["shared.svg"],
                             ("conflict", None))
            with patch.dict(os.environ, {"TN_HMI_PICTURE_DATABASE": str(root / "absent.db")}):
                names = picture_db.resolve_references(root, {"@local.svg", "stock.svg"})
                self.assertEqual(names["local.svg"], ("project", project))
                self.assertEqual(names["stock.svg"], ("unverified", None))

    def test_equivalent_legacy_rows_cannot_hide_an_unresolved_reference(self):
        self.insert("duplicate.svg")
        self.insert(b"duplicate.svg")
        original = "old_\u56fe\u7247.svg"
        self.insert(original.encode("gbk"))
        with patch.dict(os.environ, {"TN_HMI_PICTURE_DATABASE":str(self.db)}):
            self.assertEqual(picture_db.registered_names(["duplicate.svg", "OLD_\u56fe\u7247.SVG"]),
                             {"duplicate.svg", original})

    def test_native_lookup_sees_post_install_additions_and_metadata_changes(self):
        if picture_lookup.native_helper_path() is None:
            self.skipTest('Supply the installed native query tool for live acceptance')
        lookup = picture_lookup.Lookup(database=self.db)
        self.assertFalse(lookup.search('valve image')['items'])
        self.insert()
        first = lookup.search('valve image',limit=1)['items'][0]
        self.assertEqual(first['picture'], 'new_live_valve.svg')
        self.assertTrue(first['presetComplete'])
        with self.connection() as db:
            db.execute("UPDATE bs_file SET ai_name='live pump',ai_subject='pump',ai_aliases='pump'")
        self.assertFalse(lookup.search('valve image')['items'])
        self.assertEqual(lookup.search('pump image')['items'][0]['picture'], first['picture'])
        with self.connection() as db:
            db.execute('DELETE FROM bs_file')
        with self.assertRaises(ValueError):
            lookup.show('new_live_valve.svg')


if __name__ == '__main__':
    unittest.main()
