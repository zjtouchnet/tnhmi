"""Behavioral tests for portable preparation and opt-in native scene generation."""
import argparse
import base64
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scene_compose
import scene_photo
import scene_replay
import scene_timeline


def parse(module, *argv):
    parser = argparse.ArgumentParser()
    module.add_arguments(parser)
    return parser.parse_args(list(map(str, argv)))


def image():
    return bytes(v for y in range(60) for x in range(80)
                 for v in ((245,245,245,255) if not (10 <= x < 70 and 10 <= y < 50)
                           else (15,80,160,255) if 16 <= x < 62 and 22 <= y < 40 else (130,140,150,255)))


class PhotoTests(unittest.TestCase):
    def test_envelope_and_insert(self):
        view = scene_photo.segment(dict(width=80, height=60, rgba=base64.b64encode(image())))
        self.assertEqual((view["w"], view["h"]), (60, 40))
        parts = scene_photo.build_parts(view, None, 3, .5)
        self.assertEqual(parts["Panel01"]["color"], "#0f50a0")
        self.assertEqual(parts["Body"]["size"], [3, 2, .5])
        side = dict(w=2, h=2, pixels=[b"abc", None, b"abc", b"abc"])
        hull = scene_photo.build_parts(view, side, 3, .5)["Body"]
        self.assertEqual(max(z for x,y,z in hull["vertices"] if y > 1), 0)
        self.assertEqual(max(z for x,y,z in hull["vertices"] if y < 1), .25)
        self.assertTrue(all(0 <= i < len(hull["vertices"]) for i in hull["indices"]))

    def test_no_object(self):
        with self.assertRaises(ValueError):
            scene_photo.segment(dict(width=80, height=60, rgba=base64.b64encode(bytes(80*60*4))))

    def test_history_order_and_expiration(self):
        events = [dict(input="a", time=t, good=True, value=i, source="simulated")
                  for i, t in enumerate((15, 10, 15, 17))]
        history = dict(events=events, bindings={"a":"key"}, maxAgeMs=4)
        scene = {"automation":{"inputs":{"a":{}}}}
        start, normalized = scene_timeline.normalize(history, scene, history["bindings"], 22)
        self.assertEqual(start, 10)
        self.assertEqual([(e["time"], e["value"]) for e in normalized],
                         [(0,1), (5,0), (5,2), (7,3), (12,None)])
        with self.assertRaises(ValueError):
            scene_timeline.normalize(history, scene, {}, 22)
        events.append(dict(time=16, control="write", request="x"))
        with self.assertRaises(ValueError):
            scene_timeline.normalize(history, scene, history["bindings"], 22)

    @unittest.skipUnless(os.environ.get("TN_HMI_DESIGNER_PATH"), "Set TN_HMI_DESIGNER_PATH for native replay")
    def test_native(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            # BMP with a bottom-up BGR raster. Width 80 needs no row padding.
            rgba = image()
            bgr = b"".join(rgba[i:i+3][::-1] for i in range(0, len(rgba), 4))
            bmp = struct.pack("<2sIHHIIiiHHIIiiII", b"BM", 54+len(bgr), 0, 0, 54,
                              40, 80, -60, 1, 24, 0, len(bgr), 0, 0, 0, 0) + bgr
            photo = root/"capture.bmp"
            photo.write_bytes(bmp)
            info = scene_photo.run(parse(scene_photo, photo, root/"asset", "--width", "3"))
            self.assertEqual(info["partNames"], ["Body","Panel01"])
            source, models = root/"inventory.json", root/"map.json"
            rows = [dict(objectId="src_"+str(i).zfill(20), kind="display") for i in range(3)]
            scene_compose.write_json(source, dict(format=scene_compose.FORMAT, objects=rows))
            scene_compose.write_json(models, {"display":{"photo":"asset", "linked":True}})
            args = parse(scene_compose, source, models, root/"first", "--triangle-budget", 1000000)
            info = scene_compose.run(args)
            self.assertEqual(info["resources"], 1)
            self.assertEqual(info["peakAssetBytes"], (root/"asset/model.glb").stat().st_size)
            args.triangle_budget = info["peakTriangles"]*2//3
            args.directory = root/"second"
            self.assertEqual(scene_compose.run(args)["pages"], 2)
            args.triangle_budget, args.directory = 1, root/"bad"
            with self.assertRaises(ValueError):
                scene_compose.run(args)
            self.assertFalse(args.directory.exists())

            page = root/"first/pages/home.tui"
            doc = json.loads(page.read_bytes())
            program = doc["widgets"][0]["props"]["scene3d"]["automation"]
            program.update(inputs={"f":{}}, actions={"lift":dict(owner=rows[0]["objectId"], node=0,
                           kind="move", duration=800, to=.12)},
                           rules={"pick":{"steps":[{"actions":["lift"]}]}})
            page.write_text(json.dumps(doc), encoding="utf-8")
            args = parse(scene_replay, root/"first/project.tnp", "--page", "home", "--control", "scene3d1")
            meta = scene_replay.run(args)
            events = [dict(input="f", time=i, good=True, value=i, source="simulated") for i in range(600)]
            events += [dict(rule="pick", request="a", time=600),dict(control="pause", request="a", time=700),
                       dict(control="resume", request="a", time=900),dict(rule="pick", request="b", time=1700),
                       dict(control="cancel", request="b", time=1750)]
            args.history, args.out = root/"record.json", root/"report.json"
            scene_compose.write_json(args.history, dict(sceneVersion=meta["sceneVersion"],
                          bindings={"f":meta["inputs"][0]["bindingVersion"]}, events=events))
            args.timeline, args.at, args.step_ms = True, 1800, 50
            result = scene_replay.run(args)
            report = json.loads(args.out.read_bytes())
            self.assertGreater(result["traceEntries"], 600)
            states = {e["request"]:e["state"] for e in report["final"]["commands"].values()}
            self.assertEqual(states, {"a":"completed", "b":"cancelled"})
            self.assertTrue(any(e.get("state") == "paused" for e in report["trace"]))
            with self.assertRaises(ValueError):
                scene_replay.run(args)
            (root/"asset/parts.json").write_bytes(b"{}")
            with self.assertRaises(ValueError):
                scene_compose.template(root, {"photo":"asset"})
