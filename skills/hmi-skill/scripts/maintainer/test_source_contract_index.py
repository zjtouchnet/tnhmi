"""Negative checks for the portable source-contract snapshot hash verifier."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from verify_package import source_contract_index_errors
from refresh_catalogs import unique_source_contracts


class SourceContractIndexTests(unittest.TestCase):
    def test_index_validates_each_snapshot_and_rejects_unsafe_entries(self):
        with tempfile.TemporaryDirectory(prefix="hmi-source-index-test-") as temporary:
            skill = Path(temporary)
            root = skill / "catalogs/source-contracts"
            root.mkdir(parents=True)
            snapshot = root / "sample.cpp.txt"
            snapshot.write_bytes(b"reviewed source snapshot\n")
            valid = dict(file="sample.cpp.txt", sha256=hashlib.sha256(snapshot.read_bytes()).hexdigest())
            cases = [
                ("valid", [valid], False),
                ("wrong hash", [dict(valid, sha256="0" * 64)], True),
                ("malformed hash", [dict(valid, sha256="0" * 65)], True),
                ("duplicate entry", [valid, valid], True),
                ("missing file", [dict(valid, file="absent.cpp.txt")], True),
                ("escaped path", [dict(valid, file="../outside.txt")], True),
                ("empty index", [], True),
                ("non-object entry", ["not an entry"], True),
            ]
            for name, entries, expect_errors in cases:
                with self.subTest(name=name):
                    (root / "index.json").write_text(json.dumps(dict(files=entries)), encoding="utf-8")
                    errors, count = source_contract_index_errors(skill)
                    self.assertEqual(bool(errors), expect_errors, errors)
                    self.assertEqual(count, len(entries))

    def test_generator_collapses_identical_entries_and_rejects_hash_conflicts(self):
        valid = dict(file="sample.cpp.txt", sha256="a" * 64)
        self.assertEqual(unique_source_contracts([valid, valid]), [valid])
        with self.assertRaises(ValueError):
            unique_source_contracts([valid, dict(valid, sha256="0" * 64)])


if __name__ == "__main__":
    unittest.main()
