"""Session-local graph reuse across offline, staged and saved project views."""

from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_project_changes import build, put
from test_workflow_delta import staged

import object_catalog
from project_changes import Snapshot
import project_index
import sequence_cache
import workflow_checks
import workflow_delta


class GraphReuseTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve() / "line"
        self.manifest = build(self.root, pages=3)
        self.page = self.root / "pages/home.tui"
        self.script = self.page.with_suffix(".lua")
        self.device = self.root / "device/local_hmi.json"

    def test_repeated_views_extract_only_changed_sources_and_compare_once(self):
        self.script.write_bytes(b'ui:writeByID("1001", 1)\n')
        before = Snapshot(self.manifest)
        candidate = staged(before, {self.script: b'ui:writeByID("2002", 1)\n'})
        expected = workflow_delta.compare(before, candidate)
        checks = [dict(id="first", checks=[dict(kind="link", relation="write",
                       source=dict(kind="page", id="home"), target=dict(kind="point", id="1001", deviceId="0"))])]

        with (patch.object(project_index, "extract", wraps=project_index.extract) as extract,
              patch.object(object_catalog, "Graph", wraps=object_catalog.Graph) as graph,
              patch.object(workflow_checks, "Graph", wraps=workflow_checks.Graph) as acceptance_graph,
              patch.object(workflow_delta, "_compare", wraps=workflow_delta._compare) as compare):
            with sequence_cache.session():
                self.assertTrue(workflow_checks.evaluate(before, checks)[0]["passed"])
                report = workflow_delta.compare(before, candidate)
                self.assertEqual(report, expected)
                report["references"]["samples"].clear()
                fresh_before = Snapshot(self.manifest)
                fresh_candidate = staged(fresh_before, {self.script: candidate.documents[self.script]})
                self.assertEqual(workflow_delta.compare(fresh_before, fresh_candidate), expected)
                self.assertTrue(workflow_checks.evaluate(fresh_before, checks)[0]["passed"])
                object_catalog.Catalog(fresh_before)
                self.assertEqual(extract.call_count, len(before.documents) + 1)
                self.assertEqual(graph.call_count, 2)
                self.assertEqual(acceptance_graph.call_count, 1)
                self.assertEqual(compare.call_count, 1)

            self.assertEqual(workflow_delta.compare(before, candidate), expected)
            self.assertEqual(extract.call_count, 3 * len(before.documents) + 1)

    def test_live_in_place_changes_recompute_external_lua_writes(self):
        self.script.write_bytes(b'ui:writeByID("1001", 1)\n')
        before = Snapshot(self.manifest)
        candidate = staged(before, {self.device: deepcopy(before.documents[self.device])})
        self.assertEqual(candidate.hashes, before.hashes)
        self.assertEqual(candidate.revision, before.revision)

        with sequence_cache.session():
            self.assertFalse(workflow_delta.compare(before, candidate)["changed"])
            candidate.documents[self.device]["enabled"] = False
            delta = workflow_delta.compare(before, candidate)
            self.assertEqual(delta["references"]["samples"], [])
            self.assertEqual(delta["writeImpact"]["byCategory"], {"script": {"added": 1, "removed": 1}})
            del candidate.documents[self.device]
            removed = workflow_delta.compare(before, candidate)
            self.assertEqual(removed["references"]["byCategory"]["script"], dict(added=1, removed=1))
            self.assertIn("unresolvedReference", removed["reviews"]["byCategory"])
            self.assertNotEqual(delta["fingerprint"], removed["fingerprint"])

        self.assertEqual(workflow_delta.compare(before, candidate), removed)

    def test_unchanged_source_facts_are_independent_of_pairing_and_permissions(self):
        before = Snapshot(self.manifest)
        manifest = deepcopy(before.documents[self.manifest])
        manifest["security"]["roles"] = [dict(roleId="viewer")]
        manifest["security"]["permissions"] = [dict(permissionId="open_Home", roleId="viewer",
                                                     targetKind="page", pageId="home")]
        put(self.manifest, manifest)
        before = Snapshot(self.manifest)
        renamed = dict(before.documents[self.page], ui_code="renamed")
        candidate = staged(before, {self.page: renamed})
        with sequence_cache.session():
            for snapshot, script_id in ((before, "home"), (candidate, "renamed"), (before, "home")):
                graph = object_catalog.Catalog(snapshot).graph
                self.assertEqual([node["id"] for node in graph.nodes if node["kind"] == "script"], [script_id])
                self.assertEqual([node["id"] for node in graph.nodes if node["kind"] == "permission"], ["open_Home"])
                target, = [edge for edge in graph.edges if edge["relation"] == "targets"]
                self.assertEqual(bool(target.get("review")), script_id == "renamed")


if __name__ == "__main__":
    unittest.main()
