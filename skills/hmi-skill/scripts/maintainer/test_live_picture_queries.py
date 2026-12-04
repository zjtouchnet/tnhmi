"""No model/app launch: live native gallery changes and validation contracts."""
import importlib.util
import os
from pathlib import Path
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

    def insert(self, name="new_live_valve.svg"):
        with self.connection() as db:
            db.execute('INSERT INTO bs_file VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (name,'normal','svg',1,b'<svg xmlns="http://www.w3.org/2000/svg"/>',
                        'live valve','valve','valve','','green','', 'current fixture','reviewed-appearance',name,''))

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
