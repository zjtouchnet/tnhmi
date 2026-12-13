"""Consumer ZIP keeps example screenshots and excludes all static gallery data."""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

spec = importlib.util.spec_from_file_location("skill_package", Path(__file__).with_name("package.py"))
MODULE = importlib.util.module_from_spec(spec)
spec.loader.exec_module(MODULE)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from maintainer import refresh_package_manifest, verify_package


class PackageTest(unittest.TestCase):
    def test_gallery_previews_excluded_examples_preserved_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            skill = root / "skill"
            contents = {"SKILL.md": b"portable",
                        "assets/picture-previews/pump.png": b"curated",
                        "assets/examples/sample/preview.png": b"example screenshot",
                        "catalogs/pictures/previews/pump.png": b"full-cache",
                        "catalogs/pictures/unified-library.json": b"obsolete inventory",
                        "catalogs/pictures/ai/search-index.json": b"obsolete semantics",
                        "scripts/__pycache__/old.pyc": b"generated"}
            for relative, content in contents.items():
                file = skill / relative
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(content)
            names = {"SKILL.md", "assets/examples/sample/preview.png"}
            manifest = {"filesSha256": {name: hashlib.sha256(contents[name]).hexdigest()
                                        for name in names}}
            (skill / "catalogs/package.json").write_text(json.dumps(manifest), encoding="utf-8")
            archive = root / "skill.zip"
            with patch.object(MODULE, "SKILL", skill), patch.object(sys, "argv", ["package.py", "--output", str(archive)]):
                with contextlib.redirect_stdout(io.StringIO()):
                    MODULE.main()
                with self.assertRaises(FileExistsError):
                    MODULE.main()
            with zipfile.ZipFile(archive) as packaged:
                self.assertEqual(set(packaged.namelist()),
                                 {"hmi-skill/" + name for name in names | {"catalogs/package.json"}})
                self.assertEqual(packaged.read("hmi-skill/assets/examples/sample/preview.png"), b"example screenshot")

    def test_unreviewed_file_still_enters_stale_manifest_check(self):
        with tempfile.TemporaryDirectory() as directory:
            skill = Path(directory)
            (skill / "unknown.txt").write_text("review required", encoding="utf-8")
            self.assertEqual([p.name for p in MODULE.consumer_files(skill)], ["unknown.txt"])

    def test_private_files_rejected_even_with_matching_hashes(self):
        for name in ("tn-mes-schema/SKILL.md", "references/TN-MES-SCHEMA/catalogs/tables.json",
                     "assets/tn-mes-schema.zip", "AI/data/dsh/harness/.credentials.yaml",
                     "AI/DSH/data/harness/sessions/session.jsonl.zstd",
                     "AI/DSH/data/hmi-plugin/composer/draft.json", "open/session.sqlite3",
                     "ini/hmi_picture_user.db", "ini/hmi_picture_user.db-wal"):
            with self.subTest(path=name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                skill = root / "skill"
                file = skill / name
                file.parent.mkdir(parents=True)
                file.write_bytes(b"private fixture")
                manifest = skill / "catalogs/package.json"
                manifest.parent.mkdir()
                original = json.dumps({"filesSha256": {name: hashlib.sha256(file.read_bytes()).hexdigest()}})
                manifest.write_text(original, encoding="utf-8")
                archive = root / "skill.zip"
                with patch.object(MODULE, "SKILL", skill), patch.object(sys, "argv", ["package.py", "--output", str(archive)]):
                    with self.assertRaisesRegex(ValueError, "Private Designer data"):
                        MODULE.main()
                self.assertFalse(archive.exists())
                with patch.object(refresh_package_manifest, "SKILL", skill), \
                     patch.object(refresh_package_manifest, "PACKAGE", manifest), \
                     patch.object(sys, "argv", ["refresh_package_manifest.py", "--skill-version", "2"]):
                    with self.assertRaisesRegex(ValueError, "Private Designer data"):
                        refresh_package_manifest.main()
                self.assertEqual(manifest.read_text(encoding="utf-8"), original)

    def test_standalone_uses_empty_profile_without_tool_overrides(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.dict(os.environ, {"DSH_HOME": "outside", "TN_HMI_LUA_PATH": "outside",
                                         "TN_HMI_PICTURE_DATABASE": "outside", "HOME": "outside"}):
                env = verify_package.standalone_environment(root)
                for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME"):
                    self.assertTrue(Path(env[key]).is_relative_to(root))
                self.assertFalse(any(k.upper().startswith(("TN_HMI_", "DSH_")) for k in env))
                self.assertEqual(os.environ["HOME"], "outside")


if __name__ == "__main__":
    unittest.main()
