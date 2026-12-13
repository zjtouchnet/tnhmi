"""One command may reuse derived facts, never source observations."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from test_project_changes import build
import hmi
import project_changes as changes
import project_lua_links as lua
import sequence_cache as cache


class CommandCacheTests(unittest.TestCase):
    def test_bounded_nested_and_failed_computations(self):
        count = iter(range(10))
        def item(key):
            return cache.memo("items", key, lambda: next(count), limit=2)
        with cache.session():
            self.assertEqual([item(k) for k in "abacb"], [0, 1, 0, 2, 3])
            with self.assertRaises(ValueError), cache.session():
                self.assertEqual(item("b"), 4)
                raise ValueError()
            self.assertEqual(item("b"), 3)
            with self.assertRaises(ZeroDivisionError):
                cache.memo("items", "failed", lambda: 1/0)
            self.assertEqual(item("failed"), 5)
        self.assertFalse(cache.active())
        self.assertEqual([item("b"), item("b")], [6, 7])

    def test_json_never_shares_mutable_values(self):
        parser = Mock(wraps=hmi.strict_json_loads)
        raw = b'\xef\xbb\xbf{"n":[1]}'
        with cache.session():
            first, digest = cache.decode_json(raw, parser)
            first["n"].append(0)
            self.assertEqual(cache.decode_json(raw, parser), ({"n":[1]}, digest))
            self.assertEqual(parser.call_count, 1)
            self.assertNotEqual(cache.decode_json(raw.replace(b"1", b"2"), parser)[1], digest)
            for bad in [b'{"n":0,"n":1}', b'{"n":NaN}'] * 2:
                with self.assertRaises(ValueError):
                    cache.decode_json(bad, parser)
            self.assertEqual(parser.call_count, 6)

    def test_reuse_lua_only_while_definitions_resolve(self):
        with tempfile.TemporaryDirectory() as tmp, cache.session():
            site = Path(tmp).resolve()/"site"
            snap = changes.Snapshot(build(site))
            def issues():
                return changes._issues(snap.documents, snap.manifest, snap.devices)
            with patch.object(lua, "_scan_links", wraps=lua._scan_links) as scanned:
                baseline = issues()
                self.assertEqual(baseline, issues())
                calls = scanned.call_count
                self.assertGreater(calls, 0)
                snap.documents[site/"device/local_hmi.json"]["points"].pop(0)
                self.assertTrue(any(row["code"].startswith("luaPoint") for row in issues() if row not in baseline))
                self.assertEqual(scanned.call_count, calls)
                path = site/"pages/home.lua"
                snap.documents[path] = snap.documents[path].replace(b"1001", b"2002")
                self.assertFalse(any(row["code"].startswith("luaPoint") for row in issues()))
                self.assertGreater(scanned.call_count, calls)

    def test_verify_checks_inventory_and_same_stat_edits(self):
        with tempfile.TemporaryDirectory() as tmp, cache.session():
            site = Path(tmp).resolve()/"site"
            snap = changes.Snapshot(build(site))
            snap.verify(snap.hashes)
            path = site/"pages/home.lua"
            before = path.stat()
            path.write_bytes(path.read_bytes().replace(b"1001", b"2002"))
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
            with self.assertRaisesRegex(ValueError, "Source changed"):
                snap.verify(snap.hashes)
            (site/"pages/extra.lua").write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "inventory changed"):
                snap.verify(snap.hashes)
