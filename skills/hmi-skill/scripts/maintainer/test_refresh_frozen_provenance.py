import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


DRAFT_PATH = Path(__file__).with_name("refresh_frozen_provenance.py")
SPEC = importlib.util.spec_from_file_location("refresh_frozen_provenance", DRAFT_PATH)
TOOL = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(TOOL)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def json_bytes(value, indent=2):
    return (json.dumps(value, ensure_ascii=False, indent=indent) + "\n").encode("utf-8")


class FrozenProvenanceTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.base = Path(self.temporary.name)
        self.repo = self.base / "tn_ai_hmi"
        self.skill = self.repo / "doc" / "hmi-skill"
        self.runtime = self.base / "tn_ai_app"
        self.picture = self.base / "draw_meta" / "fulldraw"
        self._mkdirs(
            self.repo / "assets/schemas",
            self.repo / "src/common",
            self.runtime / "src/runtime",
            self.picture / "src",
            self.skill / "catalogs/source-contracts/designer/src/common",
            self.skill / "catalogs/source-contracts/runtime/src/runtime",
            self.skill / "catalogs/source-contracts/picture-library/src",
            self.skill / "catalogs/project-schemas",
            self.skill / "catalogs/field-evidence/src/common",
        )
        self.designer_origin = self.repo / "src/common/Source.cpp"
        self.runtime_origin = self.runtime / "src/runtime/source.cpp"
        self.picture_origin = self.picture / "src/source.cpp"
        self.designer_origin.write_bytes(
            b'void f(){ values.insert(QStringLiteral("newKey"), value); }\n')
        self.runtime_origin.write_bytes(b"runtime source current\n")
        self.picture_origin.write_bytes(b"picture source current\n")
        self.source_snapshot_pairs = [
            (self.designer_origin,
             self.skill / "catalogs/source-contracts/designer/src/common/Source.cpp.txt"),
            (self.runtime_origin,
             self.skill / "catalogs/source-contracts/runtime/src/runtime/source.cpp.txt"),
            (self.picture_origin,
             self.skill / "catalogs/source-contracts/picture-library/src/source.cpp.txt"),
        ]
        old_snapshots = (b"designer source old\n", b"runtime source old\n", b"picture source old\n")
        for (_, target), old in zip(self.source_snapshot_pairs, old_snapshots):
            target.write_bytes(old)

        self.event_source = self.repo / "assets/schemas/tnp-events.schema.json"
        self.event_source.write_bytes(json_bytes({"type": "object", "properties": {"event": {"type": "string"}}}))
        self.event_snapshot = self.skill / "catalogs/project-schemas/tnp-events.schema.json"
        self.event_snapshot.parent.mkdir(parents=True, exist_ok=True)
        self.event_snapshot.write_bytes(self.event_source.read_bytes())

        evidence_relative = "src/common/Source.cpp.json"
        evidence_path = self.skill / "catalogs/field-evidence" / evidence_relative
        evidence_path.write_bytes(json_bytes({"old": True}))
        field_index = {
            "scope": "test search aid",
            "files": [{"source": "src/common/Source.cpp",
                       "file": evidence_relative, "entries": 1}],
        }
        field_index_path = self.skill / "catalogs/field-evidence/index.json"
        field_index_path.write_bytes(json_bytes(field_index))

        self.index_path = self.skill / "catalogs/source-contracts/index.json"
        self.index_doc = {"files": []}
        for (origin, target), old in zip(self.source_snapshot_pairs, old_snapshots):
            if origin == self.designer_origin:
                repository = "designer"
                relative = "src/common/Source.cpp"
            elif origin == self.runtime_origin:
                repository = "runtime"
                relative = "src/runtime/source.cpp"
            else:
                repository = "picture-library"
                relative = "src/source.cpp"
            self.index_doc["files"].append({
                "repository": repository,
                "source": relative,
                "file": target.relative_to(self.skill / "catalogs/source-contracts").as_posix(),
                "sha256": sha(old),
            })
        self.index_path.write_bytes(json_bytes(self.index_doc))

        self.cuilua_source = self.repo / "assets/help/lua/api_examples_v2_src/CUILuaUtil.json"
        self.cuilua_target = self.skill / "catalogs/lua/api_examples_v2_src/CUILuaUtil.json"
        self.cuilua_source.parent.mkdir(parents=True, exist_ok=True)
        self.cuilua_target.parent.mkdir(parents=True, exist_ok=True)
        cuilua_value = {"owner": "CUILuaUtil", "examples": [{"name": "same"}]}
        self.cuilua_source.write_bytes(json_bytes(cuilua_value, indent=2))
        self.cuilua_target.write_bytes(json_bytes(cuilua_value, indent=None))

        self.api_source = self.repo / "assets/help/lua/api_examples_v2.json"
        self.api_target = self.skill / "catalogs/lua/api_examples_v2.json"
        self.api_source.parent.mkdir(parents=True, exist_ok=True)
        self.api_target.parent.mkdir(parents=True, exist_ok=True)
        api_value = {"examples": [{"apiId": "CUILuaUtil.show", "text": "same"}], "expectedCount": 1}
        self.api_source.write_bytes(json_bytes(api_value, indent=2))
        self.api_target.write_bytes(json_bytes(api_value, indent=None))

        self.package_path = self.skill / "catalogs/package.json"
        source_hashes = {
            "assets/schemas/tnp-events.schema.json": sha(b"old source schema"),
            "assets/help/lua/api_examples_v2.json": sha(b"old API source"),
            "assets/help/lua/api_examples_v2_src/CUILuaUtil.json": sha(b"old CUILua source"),
        }
        package = {"skillVersion": 36, "sourceHashes": source_hashes, "filesSha256": {}}
        for path in sorted(self.skill.rglob("*")):
            if path.is_file() and path != self.package_path:
                package["filesSha256"][path.relative_to(self.skill).as_posix()] = sha(path.read_bytes())
        self.package_path.write_bytes(json_bytes(package))
        self.manifest_sha = sha(self.package_path.read_bytes())
        self.original_files_sha256 = dict(package["filesSha256"])

    def tearDown(self):
        self.temporary.cleanup()

    @staticmethod
    def _mkdirs(*paths):
        for path in paths:
            path.mkdir(parents=True, exist_ok=True)

    def _run(self, *, apply=False, expected=None, approved=None):
        return TOOL.sync_frozen_provenance(
            self.repo,
            expected or self.manifest_sha,
            apply=apply,
            approved_plan_sha256=approved,
        )

    def test_default_dry_run_is_read_only_and_reports_provenance(self):
        before_package = self.package_path.read_bytes()
        before_index = self.index_path.read_bytes()
        before_snapshots = [target.read_bytes() for _, target in self.source_snapshot_pairs]
        result = self._run()
        self.assertFalse(result["applied"])
        self.assertEqual(len(result["sourceContractUpdates"]), 3)
        self.assertEqual(len(result["sourceHashUpdates"]), 3)
        self.assertIn("owner-merged-json-semantic-equal",
                      [item["comparison"] for item in result["sourceHashUpdates"]])
        self.assertIn("owner-json-semantic-equal-raw-copy",
                      [item["comparison"] for item in result["sourceHashUpdates"]])
        self.assertEqual(before_package, self.package_path.read_bytes())
        self.assertEqual(before_index, self.index_path.read_bytes())
        self.assertEqual(before_snapshots,
                         [target.read_bytes() for _, target in self.source_snapshot_pairs])

    def test_selected_contract_does_not_refresh_unrelated_frozen_origins_or_source_hashes(self):
        # A broad refresh must still reject this semantic drift. A reviewed
        # one-file refresh must not silently import it or other source changes.
        self.event_source.write_bytes(json_bytes({"changed": True}))
        before = [target.read_bytes() for _, target in self.source_snapshot_pairs]
        before_manifest = self.package_path.read_bytes()
        with self.assertRaises(TOOL.ProvenanceError):
            self._run()
        selected = ["runtime:src/runtime/source.cpp"]
        plan = TOOL.sync_frozen_provenance(self.repo,self.manifest_sha,source_contracts=selected)
        self.assertEqual(plan["selection"], {"sourceContracts":selected,"sourceHashes":[]})
        self.assertEqual(len(plan["sourceContractUpdates"]),1)
        self.assertEqual(plan["sourceHashUpdates"],[])
        TOOL.sync_frozen_provenance(self.repo,self.manifest_sha,source_contracts=selected,
                                   apply=True,approved_plan_sha256=plan["planHash"])
        self.assertEqual(self.source_snapshot_pairs[0][1].read_bytes(),before[0])
        self.assertEqual(self.source_snapshot_pairs[1][1].read_bytes(),self.runtime_origin.read_bytes())
        self.assertEqual(self.source_snapshot_pairs[2][1].read_bytes(),before[2])
        self.assertEqual(self.package_path.read_bytes(),before_manifest)

    def test_selected_source_hash_preserves_frozen_snapshots_and_other_provenance(self):
        selected=["assets/schemas/tnp-events.schema.json"]
        plan=TOOL.sync_frozen_provenance(self.repo,self.manifest_sha,source_hash_paths=selected)
        self.assertEqual(plan["sourceContractUpdates"],[])
        self.assertEqual([row["source"] for row in plan["sourceHashUpdates"]],selected)
        self.assertEqual(plan["fieldEvidenceSources"],[])
        self.assertEqual([row["path"] for row in plan["operations"]],["catalogs/package.json"])
        for invalid in ["designer:../outside","unknown:src/common/Source.cpp","designer:src/missing.cpp"]:
            with self.assertRaises(TOOL.ProvenanceError):
                TOOL.sync_frozen_provenance(self.repo,self.manifest_sha,source_contracts=[invalid])
        with self.assertRaises(TOOL.ProvenanceError):
            TOOL.sync_frozen_provenance(self.repo,self.manifest_sha,source_hash_paths=["assets/schemas/missing.json"])

    def test_apply_refreshes_snapshots_index_fields_and_source_hashes_only(self):
        result = self._run(apply=True, approved=self._run()["planHash"])
        self.assertTrue(result["applied"])
        for source, target in self.source_snapshot_pairs:
            self.assertEqual(source.read_bytes(), target.read_bytes())
        self.assertEqual(self.cuilua_source.read_bytes(), self.cuilua_target.read_bytes())

        package = json.loads(self.package_path.read_text(encoding="utf-8"))
        self.assertEqual(package["filesSha256"], self.original_files_sha256)
        self.assertEqual(package["sourceHashes"]["assets/schemas/tnp-events.schema.json"],
                         sha(self.event_source.read_bytes()))
        self.assertEqual(package["sourceHashes"]["assets/help/lua/api_examples_v2.json"],
                         sha(self.api_source.read_bytes()))

        index = json.loads(self.index_path.read_text(encoding="utf-8"))
        for entry in index["files"]:
            root = {"designer": self.repo, "runtime": self.runtime,
                    "picture-library": self.picture}[entry["repository"]]
            self.assertEqual(entry["sha256"], sha((root / entry["source"]).read_bytes()))
        field_index = json.loads(
            (self.skill / "catalogs/field-evidence/index.json").read_text(encoding="utf-8"))
        self.assertGreater(field_index["files"][0]["entries"], 0)
        evidence = self.skill / "catalogs/field-evidence/src/common/Source.cpp.json"
        self.assertEqual(json.loads(evidence.read_text(encoding="utf-8"))["sha256"],
                         sha(self.designer_origin.read_bytes()))

    def test_manifest_compare_and_swap_rejects_stale_expected_hash(self):
        with self.assertRaisesRegex(TOOL.ProvenanceError, "CAS failed"):
            self._run(expected="0" * 64)

    def test_apply_requires_exact_reviewed_plan_without_writes(self):
        before = self.package_path.read_bytes()
        for approved in (None, "0" * 64):
            with self.assertRaisesRegex(TOOL.ProvenanceError, "reviewed dry-run"):
                self._run(apply=True, approved=approved)
        self.assertEqual(before, self.package_path.read_bytes())

    def test_plan_is_stable_and_rejects_changed_source(self):
        approved = self._run()["planHash"]
        self.assertEqual(approved, self._run()["planHash"])
        self.runtime_origin.write_bytes(b"runtime source changed after review\n")
        with self.assertRaisesRegex(TOOL.ProvenanceError, "reviewed dry-run"):
            self._run(apply=True, approved=approved)

    def test_baselib_origin_is_supported(self):
        origin = self.base / "baselib_v4/src/source.cpp"
        origin.parent.mkdir(parents=True)
        origin.write_bytes(b"baselib current\n")
        target = self.skill / "catalogs/source-contracts/baselib/src/source.cpp.txt"
        target.parent.mkdir(parents=True)
        target.write_bytes(b"baselib old\n")
        index = json.loads(self.index_path.read_text(encoding="utf-8"))
        index["files"].append({"repository": "baselib", "source": "src/source.cpp",
                               "file": "baselib/src/source.cpp.txt", "sha256": sha(target.read_bytes())})
        self.index_path.write_bytes(json_bytes(index))
        package = json.loads(self.package_path.read_text(encoding="utf-8"))
        for path in (target, self.index_path):
            package["filesSha256"][path.relative_to(self.skill).as_posix()] = sha(path.read_bytes())
        self.package_path.write_bytes(json_bytes(package))
        result = self._run(expected=sha(self.package_path.read_bytes()))
        self.assertEqual(len(result["sourceContractUpdates"]), 4)

    def test_rejects_parent_traversal_in_source_index(self):
        index = json.loads(self.index_path.read_text(encoding="utf-8"))
        index["files"][0]["source"] = "../outside.cpp"
        self.index_path.write_bytes(json_bytes(index))
        with self.assertRaisesRegex(TOOL.ProvenanceError, "unsafe relative path"):
            self._run()

    def test_rejects_duplicate_source_contract_identity(self):
        index = json.loads(self.index_path.read_text(encoding="utf-8"))
        index["files"].append(dict(index["files"][0]))
        self.index_path.write_bytes(json_bytes(index))
        with self.assertRaisesRegex(TOOL.ProvenanceError, "duplicate"):
            self._run()

    def test_rejects_snapshot_that_disagrees_with_its_index_hash(self):
        self.source_snapshot_pairs[0][1].write_bytes(b"unindexed edit\n")
        with self.assertRaisesRegex(TOOL.ProvenanceError, "snapshot hash conflict"):
            self._run()

    def test_rejects_semantic_schema_difference_instead_of_refreshing_hash(self):
        self.event_snapshot.write_bytes(json_bytes({"type": "array"}))
        package = json.loads(self.package_path.read_text(encoding="utf-8"))
        relative = "catalogs/project-schemas/tnp-events.schema.json"
        package["filesSha256"][relative] = sha(self.event_snapshot.read_bytes())
        self.package_path.write_bytes(json_bytes(package))
        expected = sha(self.package_path.read_bytes())
        with self.assertRaisesRegex(TOOL.ProvenanceError, "JSON package copy differs semantically"):
            self._run(expected=expected)

    def test_rejects_cuilua_semantic_difference_without_overwriting_it(self):
        self.cuilua_target.write_bytes(json_bytes(
            {"owner": "CUILuaUtil", "examples": [{"name": "different"}]}))
        changed = self.cuilua_target.read_bytes()
        package = json.loads(self.package_path.read_text(encoding="utf-8"))
        relative = "catalogs/lua/api_examples_v2_src/CUILuaUtil.json"
        package["filesSha256"][relative] = sha(self.cuilua_target.read_bytes())
        self.package_path.write_bytes(json_bytes(package))
        expected = sha(self.package_path.read_bytes())
        with self.assertRaisesRegex(TOOL.ProvenanceError, "CUILuaUtil package example differs"):
            self._run(expected=expected)
        self.assertEqual(changed, self.cuilua_target.read_bytes())

    def test_rejects_unknown_source_contract_repository(self):
        index = json.loads(self.index_path.read_text(encoding="utf-8"))
        index["files"][0]["repository"] = "unapproved"
        self.index_path.write_bytes(json_bytes(index))
        with self.assertRaisesRegex(TOOL.ProvenanceError, "unknown source-contract repository"):
            self._run()

    def test_rejects_reparse_source_file(self):
        outside = self.base / "outside.json"
        outside.write_bytes(self.cuilua_source.read_bytes())
        self.cuilua_source.unlink()
        try:
            self.cuilua_source.symlink_to(outside)
        except (OSError, NotImplementedError) as error:
            self.skipTest(f"symlinks unavailable in this environment: {error}")
        with self.assertRaisesRegex(TOOL.ProvenanceError, "reparse point"):
            self._run()

    def test_rejects_absolute_source_index_path(self):
        index = json.loads(self.index_path.read_text(encoding="utf-8"))
        index["files"][0]["file"] = "/outside/source.cpp"
        self.index_path.write_bytes(json_bytes(index))
        with self.assertRaisesRegex(TOOL.ProvenanceError, "unsafe relative path"):
            self._run()


if __name__ == "__main__":
    unittest.main()

