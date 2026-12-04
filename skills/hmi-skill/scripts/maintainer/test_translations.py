"""Regression tests for source-exact lang_tr editing and recovery."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile


SCRIPT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPT_DIR))
import translations  # noqa: E402

TRANSLATIONS_SCRIPT = SCRIPT_DIR / "translations.py"


class TranslationHelperTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="hmi-translation-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.page = self.root / "home.tui"
        self.input_path = self.root / "translations.json"

    def write_page(self, page):
        self.page.write_text(
            json.dumps(page, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    def write_input(self, items, **root_fields):
        self.input_path.write_text(
            json.dumps({"items": items, **root_fields}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    def page_hash(self):
        return hashlib.sha256(self.page.read_bytes()).hexdigest()

    def read_page(self):
        return json.loads(self.page.read_text(encoding="utf-8"))

    @staticmethod
    def encode_table(table):
        raw = json.dumps(table, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return base64.b64encode(raw).decode("ascii")

    @staticmethod
    def decode_table(value):
        raw = base64.b64decode(value, validate=True)
        return json.loads(raw.decode("utf-8"))

    def test_exact_source_merge_preserves_unknown_fields_and_unrequested_languages(self):
        old_table = {
            "version": 1,
            "unknownRoot": {"keep": [1, {"x": True}]},
            "items": [
                {
                    "source": "Start",
                    "desc": "button",
                    "translations": {"en": "Start", "cn": "启动", "fr": "Démarrer"},
                    "unknownItem": {"keep": "old"},
                },
                {
                    "source": "Pressure",
                    "translations": {"en": "Pressure", "cn": "压力"},
                    "anotherUnknown": 17,
                },
            ],
        }
        self.write_page({
            "ui_code": "home",
            "unknownPageField": {"mustStay": ["exact"]},
            "widgets": [{"widgetId": "start", "props": {"text": "Start"}}],
            "lang_tr": self.encode_table(old_table),
        })
        before_page = self.read_page()
        self.write_input([
            {"source": "Start", "translations": {"tr": "Başlat"}},
            {"source": " Start ", "desc": "separate exact source",
             "translations": {"zh-CN": " Farklı ", "en-US": "Different"}},
        ])

        result = translations.apply_translations(
            self.page, self.page_hash(), self.input_path
        )
        after_page = self.read_page()
        merged = self.decode_table(after_page["lang_tr"])

        self.assertEqual(result["sourcesAdded"], 1)
        self.assertEqual(result["sourcesUpdated"], 1)
        self.assertEqual(result["translationsMerged"], 3)
        self.assertEqual({k: v for k, v in before_page.items() if k != "lang_tr"},
                         {k: v for k, v in after_page.items() if k != "lang_tr"})
        self.assertEqual(merged["unknownRoot"], old_table["unknownRoot"])
        self.assertEqual(merged["items"][0]["unknownItem"], {"keep": "old"})
        self.assertEqual(merged["items"][0]["translations"],
                         {"en": "Start", "cn": "启动", "fr": "Démarrer", "tr": "Başlat"})
        self.assertEqual(merged["items"][1], old_table["items"][1])
        self.assertEqual(merged["items"][2]["source"], " Start ")
        self.assertEqual(merged["items"][2]["translations"],
                         {"cn": " Farklı ", "en": "Different"})
        self.assertEqual(base64.b64encode(
            base64.b64decode(after_page["lang_tr"], validate=True)
        ).decode("ascii"), after_page["lang_tr"])
        self.assertIsNone(result["backup"])

    def test_duplicate_or_conflicting_input_sources_are_rejected_without_writing(self):
        self.write_page({"ui_code": "home", "lang_tr": self.encode_table({"version": 1, "items": []})})
        self.write_input([
            {"source": "Start", "translations": {"tr": "Başlat"}},
            {"source": "Start", "translations": {"tr": "Başlat 2"}},
        ])
        original = self.page.read_bytes()
        with self.assertRaisesRegex(translations.TranslationError, "duplicate input source"):
            translations.apply_translations(self.page, self.page_hash(), self.input_path)
        self.assertEqual(self.page.read_bytes(), original)

    def test_language_alias_collisions_are_rejected(self):
        self.write_page({"ui_code": "home"})
        self.write_input([{
            "source": "Start",
            "translations": {"en": "Start", "en-US": "Begin"},
        }])
        original = self.page.read_bytes()
        with self.assertRaisesRegex(translations.TranslationError, "normalize to 'en'"):
            translations.apply_translations(self.page, self.page_hash(), self.input_path)
        self.assertEqual(self.page.read_bytes(), original)

    def test_invalid_existing_table_is_refused_without_explicit_replacement(self):
        self.write_page({"ui_code": "home", "lang_tr": "not-valid-base64!!"})
        self.write_input([{"source": "Start", "translations": {"tr": "Başlat"}}])
        original = self.page.read_bytes()
        with self.assertRaisesRegex(translations.TranslationError, "--replace-invalid"):
            translations.apply_translations(self.page, self.page_hash(), self.input_path)
        self.assertEqual(self.page.read_bytes(), original)
        self.assertFalse((self.root / ".tn-ai").exists())

    def test_explicit_invalid_replacement_creates_recoverable_full_page_backup(self):
        self.write_page({
            "ui_code": "home",
            "unknownPageField": {"keep": True},
            "lang_tr": "truncated-base64!",
        })
        original = self.page.read_bytes()
        self.write_input([{"source": "Start", "translations": {"tr": "Başlat"}}])
        result = translations.apply_translations(
            self.page, self.page_hash(), self.input_path, replace_invalid=True
        )
        backup = Path(result["backup"]["path"])
        self.assertTrue(backup.is_file())
        self.assertEqual(hashlib.sha256(backup.read_bytes()).hexdigest(),
                         result["backup"]["sha256"])
        with zipfile.ZipFile(backup) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(archive.read(self.page.name), original)
            record = json.loads(archive.read("backup.json").decode("utf-8"))
        self.assertEqual(record["targetSha256"], hashlib.sha256(original).hexdigest())
        self.assertTrue(record["originalLangTrPresent"])
        self.assertEqual(record["originalLangTrType"], "str")

        final_page = self.read_page()
        self.assertEqual(final_page["unknownPageField"], {"keep": True})
        self.assertEqual(self.decode_table(final_page["lang_tr"])["items"], [
            {"source": "Start", "translations": {"tr": "Başlat"}}
        ])

    def test_explicit_replacement_can_recover_a_non_string_lang_tr_value(self):
        self.write_page({"ui_code": "home", "lang_tr": {"corrupt": ["old"]}})
        original = self.page.read_bytes()
        self.write_input([{"source": "Ready", "translations": {"tr": "Hazır"}}])
        result = translations.apply_translations(
            self.page, self.page_hash(), self.input_path, replace_invalid=True
        )
        with zipfile.ZipFile(result["backup"]["path"]) as archive:
            self.assertEqual(archive.read(self.page.name), original)
        self.assertEqual(self.decode_table(self.read_page()["lang_tr"])["items"], [
            {"source": "Ready", "translations": {"tr": "Hazır"}}
        ])

    def test_recovery_archive_is_written_under_project_root_not_pages_directory(self):
        project = self.root / "project"
        pages = project / "pages"
        pages.mkdir(parents=True)
        self.page = pages / "home.tui"
        (project / "project.tnp").write_text('{"projectId":"keep"}\n', encoding="utf-8")
        self.write_page({"ui_code": "home", "lang_tr": "corrupt"})
        self.write_input([{"source": "Ready", "translations": {"tr": "Hazır"}}])
        result = translations.apply_translations(
            self.page, self.page_hash(), self.input_path, replace_invalid=True
        )
        self.assertEqual(
            Path(result["backup"]["path"]).parent,
            project / ".tn-ai" / "translation-backups",
        )

    def test_stale_hash_refuses_before_backup_or_write(self):
        self.write_page({"ui_code": "home", "lang_tr": "bad-base64!"})
        self.write_input([{"source": "Start", "translations": {"tr": "Başlat"}}])
        original = self.page.read_bytes()
        with self.assertRaisesRegex(translations.TranslationError, "SHA-256 changed"):
            translations.apply_translations(
                self.page, "0" * 64, self.input_path, replace_invalid=True
            )
        self.assertEqual(self.page.read_bytes(), original)
        self.assertFalse((self.root / ".tn-ai").exists())

    def test_absent_lang_tr_is_added_and_page_fields_remain_identical(self):
        before = {"ui_code": "home", "widgets": [], "extra": {"preserve": 9}}
        self.write_page(before)
        self.write_input([{"source": "Alarm", "translations": {"tr": "Alarm"}}])
        translations.apply_translations(self.page, self.page_hash(), self.input_path)
        after = self.read_page()
        self.assertEqual({k: v for k, v in after.items() if k != "lang_tr"}, before)
        self.assertEqual(self.decode_table(after["lang_tr"]), {
            "version": 1,
            "items": [{"source": "Alarm", "translations": {"tr": "Alarm"}}],
        })

    def test_command_line_applies_real_utf8_json_with_required_page_hash(self):
        before = {"ui_code": "home", "widgets": [], "unknown": {"keep": True}}
        self.write_page(before)
        self.write_input([{"source": "Ready", "translations": {"tr": "Hazır"}}])
        command = [
            sys.executable,
            "-B",
            str(TRANSLATIONS_SCRIPT),
            str(self.page),
            "--expected-sha256",
            self.page_hash(),
            "--input",
            str(self.input_path),
        ]
        result = subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8", check=False
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        summary = json.loads(result.stdout)
        self.assertTrue(summary["success"])
        self.assertEqual(summary["target"], str(self.page.resolve()))
        self.assertEqual(summary["sourcesAdded"], 1)
        final = self.read_page()
        self.assertEqual({key: value for key, value in final.items() if key != "lang_tr"}, before)
        self.assertEqual(self.decode_table(final["lang_tr"])["items"][0]["translations"]["tr"],
                         "Hazır")

    def test_conflicting_existing_description_is_rejected(self):
        table = {
            "version": 1,
            "items": [{
                "source": "Start", "desc": "button",
                "translations": {"en": "Start"},
            }],
        }
        self.write_page({"lang_tr": self.encode_table(table)})
        self.write_input([{
            "source": "Start", "desc": "not the same description",
            "translations": {"tr": "Başlat"},
        }])
        original = self.page.read_bytes()
        with self.assertRaisesRegex(translations.TranslationError, "desc conflicts"):
            translations.apply_translations(self.page, self.page_hash(), self.input_path)
        self.assertEqual(self.page.read_bytes(), original)


if __name__ == "__main__":
    unittest.main(verbosity=2)
