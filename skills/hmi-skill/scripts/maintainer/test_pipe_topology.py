"""Regression tests for offline pipe.connections checks (standard library only)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


SKILL = Path(__file__).resolve().parents[2]
HMI_PATH = SKILL / "scripts" / "hmi.py"
SPEC = importlib.util.spec_from_file_location("hmi_pipe_topology", HMI_PATH)
HMI = importlib.util.module_from_spec(SPEC)
assert SPEC is not None and SPEC.loader is not None
SPEC.loader.exec_module(HMI)


TEST_ENDPOINT_CATALOG = {
    "schemaVersion": 1,
    "types": [
        {"typeKey": "straight", "endpointCount": 2,
         "endpoints": [{"key": "start"}, {"key": "end"}]},
        {"typeKey": "tee", "endpointCount": 3,
         "endpoints": [{"key": "west"}, {"key": "east"}, {"key": "north_branch"}]},
        {"typeKey": "cross", "endpointCount": 4,
         "endpoints": [{"key": key} for key in ("west", "east", "north", "south")]},
        {"typeKey": "four_corner_bypass_removed", "endpointCount": 0, "endpoints": []},
    ],
}


def make_pipe(widget_id, connections="absent", pipe_type="straight", medium=None, legacy=None):
    props = {"pipe.type": pipe_type}
    if connections != "absent":
        props["pipe.connections"] = connections
    if medium is not None:
        props["ai.pipeMedium"] = medium
    if legacy:
        props.update(legacy)
    return {"widgetId": widget_id, "widgetType": "pipe", "props": props}


def reciprocal_pair(medium_a=None, medium_b=None):
    return [
        make_pipe("A", {"start": {"peer_id": "B", "peer_endpoint": "end"}}, medium=medium_a),
        make_pipe("B", {"end": {"peer_id": "A", "peer_endpoint": "start"}}, medium=medium_b),
    ]


class PipeTopologyTests(unittest.TestCase):
    def validate(self, widgets, endpoint_types=TEST_ENDPOINT_CATALOG["types"]):
        index = {
            item["typeKey"]: {"keys": {endpoint["key"] for endpoint in item["endpoints"]},
                              "endpointCount": len(item["endpoints"])}
            for item in endpoint_types
        } if endpoint_types is not None else None
        errors, warnings = [], []
        HMI.validate_page_pipe_topology(
            "process.tui", widgets, index,
            "catalogs/controls/pipe-endpoints.json is missing", errors, warnings,
        )
        return errors, warnings

    def test_reciprocal_links_and_isolated_pipe_are_valid(self):
        widgets = reciprocal_pair() + [make_pipe("isolated", {})]
        errors, warnings = self.validate(widgets)
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_peer_must_exist_on_same_page_and_be_a_pipe(self):
        cases = (
            ([make_pipe("A", {"start": {"peer_id": "missing", "peer_endpoint": "end"}})],
             "does not resolve to a widget"),
            ([make_pipe("A", {"start": {"peer_id": "label", "peer_endpoint": "end"}}),
              {"widgetId": "label", "widgetType": "label", "props": {}}],
             "not pipe"),
        )
        for widgets, message in cases:
            with self.subTest(message=message):
                errors, _ = self.validate(widgets)
                self.assertTrue(any(message in error for error in errors), errors)

    def test_self_connection_is_rejected(self):
        errors, _ = self.validate([
            make_pipe("A", {"start": {"peer_id": "A", "peer_endpoint": "end"}}),
        ])
        self.assertTrue(any("cannot connect to itself" in error for error in errors), errors)

    def test_local_and_peer_endpoint_keys_are_checked_by_pipe_type(self):
        local_errors, _ = self.validate([
            make_pipe("A", {"west": {"peer_id": "B", "peer_endpoint": "end"}}),
            make_pipe("B", {"end": {"peer_id": "A", "peer_endpoint": "west"}}),
        ])
        self.assertTrue(any("endpoint 'west' is not valid for pipe.type 'straight'" in error
                            for error in local_errors), local_errors)

        peer_errors, _ = self.validate([
            make_pipe("A", {"start": {"peer_id": "B", "peer_endpoint": "north_branch"}}),
            make_pipe("B", {"north_branch": {"peer_id": "A", "peer_endpoint": "start"}}),
        ])
        self.assertTrue(any("endpoint 'north_branch' is not valid for pipe.type 'straight'" in error
                            for error in peer_errors), peer_errors)

    def test_reciprocity_and_peer_endpoint_occupancy_are_checked(self):
        nonreciprocal, _ = self.validate([
            make_pipe("A", {"start": {"peer_id": "B", "peer_endpoint": "end"}}),
            make_pipe("B", {"end": {"peer_id": "C", "peer_endpoint": "start"}}),
            make_pipe("C", {"start": {"peer_id": "B", "peer_endpoint": "end"}}),
        ])
        self.assertTrue(any("does not reciprocally point" in error for error in nonreciprocal), nonreciprocal)

        occupied, _ = self.validate([
            make_pipe("A", {"start": {"peer_id": "B", "peer_endpoint": "end"}}),
            make_pipe("B", {"end": {"peer_id": "A", "peer_endpoint": "start"}}),
            make_pipe("C", {"start": {"peer_id": "B", "peer_endpoint": "end"}}),
        ])
        self.assertTrue(any("is claimed by both" in error for error in occupied), occupied)

    def test_medium_conflicts_only_when_both_values_are_explicit(self):
        conflict, _ = self.validate(reciprocal_pair("water", "steam"))
        self.assertTrue(any("ai.pipeMedium" in error and "conflicts" in error for error in conflict), conflict)

        same_medium, _ = self.validate(reciprocal_pair("Water", "water"))
        self.assertFalse(any("ai.pipeMedium" in error for error in same_medium), same_medium)

        unspecified, _ = self.validate(reciprocal_pair("water", None))
        self.assertFalse(any("ai.pipeMedium" in error for error in unspecified), unspecified)

    def test_missing_endpoint_metadata_warns_without_guessing_keys(self):
        widgets = [
            make_pipe("A", {"made_up_local": {"peer_id": "B", "peer_endpoint": "made_up_peer"}}),
            make_pipe("B", {"made_up_peer": {"peer_id": "A", "peer_endpoint": "made_up_local"}}),
        ]
        errors, warnings = self.validate(widgets, endpoint_types=None)
        self.assertEqual(errors, [])
        self.assertEqual(len(warnings), 1)
        self.assertIn("no endpoint keys were guessed", warnings[0])

    def test_legacy_three_keys_are_not_migrated_or_rejected(self):
        legacy_a = make_pipe("legacy_a", legacy={
            "pipe.connection_peer_id": "legacy_b",
            "pipe.connection_local_endpoint": "start",
            "pipe.connection_peer_endpoint": "end",
        })
        legacy_b = make_pipe("legacy_b", legacy={
            "pipe.connection_peer_id": "legacy_a",
            "pipe.connection_local_endpoint": "end",
            "pipe.connection_peer_endpoint": "start",
        })
        errors, warnings = self.validate([legacy_a, legacy_b])
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])
        self.assertNotIn("pipe.connections", legacy_a["props"])

        mixed = [
            make_pipe("A", {"start": {"peer_id": "legacy", "peer_endpoint": "end"}}),
            make_pipe("legacy", legacy={
                "pipe.connection_peer_id": "A",
                "pipe.connection_local_endpoint": "end",
                "pipe.connection_peer_endpoint": "start",
            }),
        ]
        mixed_errors, mixed_warnings = self.validate(mixed)
        self.assertEqual(mixed_errors, [])
        self.assertEqual(mixed_warnings, [])
        self.assertNotIn("pipe.connections", mixed[1]["props"])

        incomplete = make_pipe("incomplete", legacy={"pipe.connection_peer_id": "A"})
        _, incomplete_warnings = self.validate([incomplete])
        self.assertTrue(any("incomplete legacy" in warning for warning in incomplete_warnings),
                        incomplete_warnings)

    def test_unknown_removed_and_missing_types_are_not_treated_as_straight(self):
        unknown, _ = self.validate([
            make_pipe("A", {"start": {"peer_id": "B", "peer_endpoint": "end"}}, "future_shape"),
            make_pipe("B", {"end": {"peer_id": "A", "peer_endpoint": "start"}}),
        ])
        self.assertTrue(any("absent from endpoint metadata" in error for error in unknown), unknown)

        removed, _ = self.validate([
            make_pipe("A", {}, "four_corner_bypass_removed"),
        ])
        self.assertTrue(any("marked removed" in error or "no connectable endpoints" in error
                            for error in removed), removed)

        unknown_isolated, _ = self.validate([make_pipe("isolated", "absent", "future_shape")])
        self.assertTrue(any("absent from endpoint metadata" in error for error in unknown_isolated),
                        unknown_isolated)

        missing, _ = self.validate([
            make_pipe("A", {"start": {"peer_id": "B", "peer_endpoint": "end"}}, None),
            make_pipe("B", {"end": {"peer_id": "A", "peer_endpoint": "start"}}),
        ])
        self.assertTrue(any("explicit pipe.type" in error for error in missing), missing)

    def test_malformed_connections_object_is_rejected(self):
        errors, _ = self.validate([make_pipe("A", ["not", "an", "object"])])
        self.assertTrue(any("pipe.connections must be an object" in error for error in errors), errors)

    def test_catalog_loader_uses_typekey_and_stable_local_endpoint_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            catalog_path = root / "catalogs" / "controls" / "pipe-endpoints.json"
            catalog_path.parent.mkdir(parents=True)
            catalog_path.write_text(json.dumps(TEST_ENDPOINT_CATALOG), encoding="utf-8")
            with patch.object(HMI, "SKILL", root):
                index, issue = HMI.load_pipe_endpoint_catalog()
        self.assertIsNone(issue)
        self.assertEqual(index["straight"]["keys"], {"start", "end"})
        self.assertEqual(index["tee"]["keys"], {"west", "east", "north_branch"})
        self.assertEqual(index["cross"]["keys"], {"west", "east", "north", "south"})

    def test_packaged_endpoints_match_native_export_when_present(self):
        catalog_path = SKILL / "catalogs" / "controls" / "pipe-endpoints.json"
        if not catalog_path.is_file():
            self.skipTest("native pipe endpoint export is not present yet")
        index, issue = HMI.load_pipe_endpoint_catalog()
        self.assertIsNone(issue)
        self.assertEqual(index["straight"]["keys"], {"start", "end"})
        self.assertEqual(index["tee"]["keys"], {"west", "east", "north_branch"})
        self.assertEqual(index["cross"]["keys"], {"west", "east", "north", "south"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
