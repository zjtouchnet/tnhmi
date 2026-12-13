"""Exercise only fresh project-local roots with synthetic offline archives."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import install_skill as cli


def package(path, version, extra=None, tamper=False):
    members = {"SKILL.md": b"---\nname: hmi-skill\ndescription: fixture\n---\n",
               "assets/starter/project.tnp": b"{}", "assets/starter/pages/home.tui": b"{}",
               "references/project/external-file-mode.md": b"offline", "scripts/hmi.py": b"# fixture"}
    if version == 2:
        members["scripts/new.py"] = b"# new"
    if extra:
        members[extra] = b"x"
    hashes = {name: cli.digest(data) for name, data in members.items()}
    if tamper:
        members["SKILL.md"] += b"changed"
    with zipfile.ZipFile(path, "w") as z:
        for name, data in members.items():
            z.writestr("hmi-skill/" + name, data)
        z.writestr("hmi-skill/catalogs/package.json", json.dumps({"skillVersion": version, "filesSha256": hashes}))
    return path


class InstallSkillTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.base = Path(work.name).resolve()
        self.root = self.base / ".agents/skills"
        self.root.mkdir(parents=True)
        self.live = self.root / "hmi-skill"
        self.first = package(self.base / "old.zip", 1)
        self.second = package(self.base / "new.zip", 2)

    def call(self, *args, root=None):
        return cli.run(cli.parse([*map(str, args), "--root", str(root or self.root)]))

    def test_upgrade_and_rollback_keep_local_changes_and_siblings(self):
        self.call("install", self.first, "--sha256", cli.digest(self.first.read_bytes()))
        note = self.live / "manual.txt"
        note.write_bytes(b"note one")
        (self.live / "scripts/hmi.py").write_bytes(b"local edit")
        original = cli.inventory(self.live)
        with self.assertRaisesRegex(ValueError, "replace"):
            self.call("install", self.second)
        sibling = self.base / ".dsh/skills/hmi-skill"
        sibling.mkdir(parents=True)
        (sibling / "SKILL.md").write_bytes(b"independent")
        upgraded = self.call("install", self.second, "--replace")
        self.assertEqual(upgraded["before"], original)
        self.assertEqual((original["modified"], original["extra"]), (1, 1))
        self.assertIn(".dsh/skills", upgraded["warnings"][0])
        snapshot = Path(upgraded["backupPath"])
        self.assertFalse(snapshot.is_relative_to(self.root))
        self.assertEqual(cli.inventory(snapshot), original)
        self.assertTrue((self.live / "scripts/new.py").is_file())
        self.assertFalse(note.exists())
        note.write_bytes(b"note two")
        restored = self.call("rollback", "--backup", upgraded["backup"])
        self.assertEqual(restored["installed"], original)
        self.assertEqual(note.read_bytes(), b"note one")
        self.assertEqual((Path(restored["backupPath"]) / note.name).read_bytes(), b"note two")
        self.assertFalse((self.live / "scripts/new.py").exists())
        self.assertEqual((sibling / "SKILL.md").read_bytes(), b"independent")

    def test_invalid_archives_and_targets_do_not_replace_anything(self):
        managed = self.base / "AI/resources"
        (managed / "skills").mkdir(parents=True)
        for folder in (managed, managed / "skills"):
            with self.assertRaisesRegex(ValueError, "Designer"):
                self.call("install", self.first, root=folder)
        for checksum in ("", "0" * 64):
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                self.call("install", self.first, "--sha256", checksum)
        for entry in ("../outside", "C:/junk", "a\\b", "AUX.txt", "skill.md"):
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                self.call("install", package(self.base / "bad.zip", 2, entry))
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            self.call("install", package(self.base / "changed.zip", 2, tamper=True))
        self.assertFalse(self.live.exists())
        self.live.mkdir()
        (self.live / "manual.txt").write_bytes(b"unmanaged")
        with self.assertRaises((OSError, ValueError)):
            self.call("install", self.first, "--replace")
        self.assertEqual((self.live / "manual.txt").read_bytes(), b"unmanaged")

    def test_failed_publish_restores_old_tree_even_after_new_directory_is_visible(self):
        self.call("install", self.first)
        inspect = cli.inventory
        before = inspect(self.live)

        def fail_readback(path):
            result = inspect(path)
            if path == self.live and result["version"] == 2:
                raise OSError("readback failed")
            return result

        with patch.object(cli, "inventory", fail_readback), self.assertRaisesRegex(OSError, "readback failed"):
            self.call("install", self.second, "--replace")
        self.assertEqual(inspect(self.live), before)

    def blocked_restoration(self):
        self.call("install", self.first)
        (self.live / "manual.txt").write_bytes(b"keep this")
        rename = Path.rename

        def blocked(source, target):
            if target == self.live:
                raise PermissionError("destination busy")
            return rename(source, target)

        with patch.object(Path, "rename", blocked), self.assertRaisesRegex(RuntimeError, "Manual recovery"):
            self.call("install", self.second, "--replace")
        self.assertFalse(self.live.exists())
        snapshot, = self.root.parent.glob(".skills-hmi-history/*/hmi-skill")
        return snapshot

    def test_interrupted_upgrade_blocks_fresh_install_until_recovery(self):
        snapshot = self.blocked_restoration()
        with self.assertRaisesRegex(ValueError, "rollback --root") as error:
            self.call("install", self.second)
        self.assertIn(snapshot.parent.name, str(error.exception))
        self.assertFalse(self.live.exists())
        restored = self.call("rollback", "--backup", snapshot.parent.name)
        self.assertEqual(restored["installed"]["version"], 1)
        self.assertEqual((self.live / "manual.txt").read_bytes(), b"keep this")

    def test_explicit_reinstall_warns_and_keeps_prior_backup(self):
        snapshot = self.blocked_restoration()
        result = self.call("install", self.second, "--replace")
        self.assertIn(snapshot.parent.name, result["warnings"][0])
        self.assertEqual((snapshot / "manual.txt").read_bytes(), b"keep this")
        self.call("rollback", "--backup", snapshot.parent.name)
        self.assertEqual((self.live / "manual.txt").read_bytes(), b"keep this")

    def test_refuse_nested_install_or_replacement_inside_backup(self):
        self.call("install", self.first)
        result = self.call("install", self.second, "--replace")
        snapshot = Path(result["backupPath"])
        for folder in (self.live / "scripts", snapshot.parent, snapshot / "scripts"):
            with self.subTest(folder=folder), self.assertRaisesRegex(ValueError, "backup history"):
                self.call("install", self.second, "--replace", root=folder)
        self.assertEqual(cli.inventory(self.live), result["installed"])
        self.assertEqual(cli.inventory(snapshot), result["before"])

    def test_modified_backup_and_outside_locator_are_refused(self):
        self.call("install", self.first)
        result = self.call("install", self.second, "--replace")
        (Path(result["backupPath"]) / "manual.txt").write_bytes(b"changed later")
        for key in ("../elsewhere", result["backup"]):
            with self.assertRaises(ValueError):
                self.call("rollback", "--backup", key)
        self.assertEqual(cli.inventory(self.live), result["installed"])


if __name__ == "__main__":
    unittest.main()
