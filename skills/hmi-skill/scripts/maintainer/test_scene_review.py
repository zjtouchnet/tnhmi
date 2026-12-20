"""Read-only Scene3D acceptance using isolated source fixtures."""
import argparse
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import scene_review as review


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def asset(root, **extra):
    doc = json.dumps(dict(asset=dict(version="2.0"), **extra)).encode()
    doc += b" " * (-len(doc) % 4)
    raw = struct.pack("<4sIII4s", b"glTF", 2, len(doc) + 20, len(doc), b"JSON") + doc
    ref = "assets/3d/" + review.sha(raw) + ".glb"
    (root / ref).parent.mkdir(parents=True, exist_ok=True)
    (root / ref).write_bytes(raw)
    return ref


class SceneReviewTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="scene-review-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.old, self.new = self.root / "original", self.root / "copy"
        self.parser = argparse.ArgumentParser()
        review.add_arguments(self.parser)
        for root in (self.old, self.new):
            self.ref = asset(root)
            write(root / "plant.tnp", dict(schemaVersion=1, paths=dict(pages="screens", devices="drivers")))
            write(root / "drivers/PLC.json", dict(password="private-device"))
            self.scene = dict(instances=[dict(id="A", model=self.ref, statusSource=dict(value="private-address")),
                                        dict(id="B", model=self.ref, interactions=dict(events=[]))],
                              automation=dict(models=dict(A=dict(linked="family", parts=dict(Box=dict(color="#112233"))),
                                                          B=dict(editorLocked=True, linked="family")),
                                              actions=dict(open=dict(owner="A", manual=True)),
                                              inputs=dict(t=dict(owner="A", valueSource=dict(sourceType="constant")))))
            self.save(root, flat=root == self.new)
        self.path = self.new / "screens/sub/view.tui"

    def save(self, root, flat=False):
        props = {"scene3d." + k: v for k, v in self.scene.items()} if flat else dict(scene3d=self.scene)
        target = root / "screens/sub/view.tui"
        write(target, dict(ui_code="view", widgets=[dict(widgetId="ctrl", widgetType="scene3d", props=props)]))
        target.with_suffix(".lua").write_text("-- private-script", encoding="utf-8")

    def query(self, *options):
        return review.run(self.parser.parse_args([str(self.new / "plant.tnp"), *map(str, options)]))

    def test_flat_nested_equivalence_and_object_scope(self):
        original = self.path.read_bytes()
        result = self.query("--before", self.old, "--only-object", "A")
        self.assertTrue(result["success"])
        self.assertEqual((result["changes"], result["assetCount"]), ([], 1))
        self.assertEqual(result["scenes"][0]["bindingCount"], 2)
        self.assertEqual(result["scenes"][0]["lockedObjects"], ["B"])
        self.assertEqual(original, self.path.read_bytes())
        self.scene["automation"]["models"]["A"]["parts"]["Box"]["color"] = "#aabbcc"
        self.scene["instances"][0]["statusSource"]["value"] = "private-address-2"
        self.save(self.new)
        result = self.query("--before", self.old, "--only-object", "view/ctrl/A")
        self.assertTrue(result["success"])
        self.assertEqual({x["kind"] for x in result["changes"]}, {"part", "binding"})
        self.assertNotIn("private-", json.dumps(result))

    def test_protected_and_unrelated_changes(self):
        self.scene["instances"][1]["interactions"]["events"].append(dict(id="clicked"))
        self.scene["automation"]["actions"]["open"]["manual"] = False
        self.save(self.new)
        self.path.with_suffix(".lua").write_text("private-change", encoding="utf-8")
        result = self.query("--before", self.old, "--only-object", "A")
        self.assertFalse(result["success"])
        flags = {(x["kind"], x["code"]) for x in result["issues"]}
        self.assertEqual(flags, {("interaction", "outsideScope"), ("interaction", "protectedChange"),
                                 ("actions", "protectedChange"), ("source", "outsideScope")})
        self.assertNotIn("private-", json.dumps(result))

    def test_overrides_allow_inherited_updates_but_detect_lost_fields(self):
        model = self.scene["automation"]["models"]["A"]
        model["partOverrides"] = dict(Box=dict(color=dict(absent=True)))
        self.save(self.old)
        model["partOverrides"]["Box"]["color"] = dict(value="#112255")
        self.save(self.new)
        self.assertTrue(self.query("--before", self.old)["success"])
        del model["partOverrides"]
        self.save(self.new)
        self.assertIn("protectedChange", {v["code"] for v in self.query("--before", self.old)["issues"]})

    def test_missing_corrupt_and_external_models(self):
        target = self.new / self.ref
        target.write_bytes(b"corrupt")
        self.assertEqual(self.query()["issues"][0]["code"], "checksumMismatch")
        self.scene["instances"][0]["model"] = "assets/3d/" + "0" * 64 + ".glb"
        self.scene["instances"][1]["model"] = asset(self.new, images=[dict(uri="../outside.png")])
        self.save(self.new)
        result = self.query()
        self.assertFalse(result["success"])
        self.assertEqual({i["code"] for i in result["issues"]}, {"missingAsset", "externalResource"})

    def test_group_lock_and_order_are_not_lost(self):
        self.scene["groups"] = [dict(id="group", locked=True, members=["A"])]
        self.save(self.old)
        self.scene["instances"].reverse()
        self.scene["instances"][1]["position"] = [1, 2, 3]
        self.save(self.new)
        result = self.query("--before", self.old, "--only-object", "A")
        self.assertFalse(result["success"])
        self.assertEqual({(x["name"], x["code"]) for x in result["issues"]},
                         {("order", "outsideScope"), ("settings", "protectedChange")})

    def test_bad_selection_and_duplicate_objects(self):
        with self.assertRaises(ValueError):
            self.query("--only-object", "A")
        with self.assertRaises(ValueError):
            self.query("--before", self.old, "--only-object", "missing")
        self.scene["instances"][1]["id"] = "A"
        self.save(self.new)
        with self.assertRaises(ValueError):
            self.query()

    def test_linked_scene_uses_no_external_files(self):
        try:
            (self.path.parent / "alias.tui").symlink_to(self.path)
        except OSError:
            self.skipTest("Symlink creation unavailable")
        with self.assertRaises(ValueError):
            self.query()


if __name__ == "__main__":
    unittest.main()
