"""Regression for matching native captures without launching a runtime."""
import json
from pathlib import Path
import tempfile
import unittest

from runtime_evidence import (Replay, check_manual_latch, check_integer_share,
                              integer_lcd_changes, lamp_pixels, check_rate_window)


class ShareTests(unittest.TestCase):
    def test_fixed_rate_window_requires_progress_and_consistent_ticks(self):
        self.assertEqual(check_rate_window("moving", (24, 9), (36, 18), (4, 3)), 3)
        self.assertEqual(check_rate_window("solo", [0, 5], [0, 8], [0, 3], ticks=1), 1)
        self.assertIsNone(check_rate_window("stopped", (7, 2), (7, 2), (0, 0)))
        for a, b, rates, ticks in (
                ((20, 6), (20, 6), (4, 3), None), ((4, 3), (8, 9), (4, 3), None),
                ((0, 0), (3, 3), (4, 3), None), ((1,), (0,), (1,), None),
                ((0,), (1,), (0,), None), ((0,), (2,), (2,), 2),
                ((0,), (1,), (1,), True), ((0,), (1,), (1,), 0),
                ((0,), (True,), (1,), 1), ((0,), (1, 2), (1,), 1), ((), (), (), None)):
            with self.assertRaisesRegex(ValueError, "frame"):
                check_rate_window("frame", a, b, rates, ticks=ticks)

    def test_integer_totals_percentages_and_scaled_bars_in_same_frame(self):
        shown = [("6   60.0%", 600), ("4    40.0%", 400)]
        self.assertEqual(check_integer_share("sample", 10, shown), (6, 4))
        check_integer_share("synced", "10", shown)
        check_integer_share("empty", 0, [("0", None)]*2)
        check_integer_share("rounded", 3, [("1  33.3%", 333)]*3)
        for total, rows in [(9, shown), ("10 kg", shown), (0, shown), (1, [("1 100.0%", 1000)]),
                            (10, [("6 60.0%", 601), shown[1]]),
                            (10, [("6 61.0%", 610), shown[1]]),
                            (10, [("6", 600), shown[1]]),
                            (0, [("0", 0)]*2), (False, [("0", None)]*2)]:
            with self.assertRaises(ValueError):
                check_integer_share("bad", total, rows)


class LatchTests(unittest.TestCase):
    def test_both_orders_repeat_recurrence_and_reset(self):
        steps = [("ack",0,0,0), ("raise",1,1,0), ("ack",1,1,1), ("raise",1,1,1),
                 ("reset",1,1,1), ("restore",0,1,1), ("reset",0,0,0),
                 ("raise",1,1,0), ("restore",0,1,0), ("reset",0,1,0), ("ack",0,1,1),
                 ("observe",0,1,1), ("raise",1,1,0), ("restore",0,1,0),
                 ("ack",0,1,1), ("reset",0,0,0)]
        samples = [(str(i), *row) for i, row in enumerate(steps)]
        check_manual_latch(samples)
        for i, row in enumerate(samples):
            for bit in range(2,5):
                wrong = list(row)
                wrong[bit] ^= 1
                with self.assertRaisesRegex(ValueError, f"{i}/{row[1]}"):
                    check_manual_latch(samples[:i]+[wrong])

    def test_reject_ambiguous_evidence(self):
        ok = ("initial", "observe", False, False, False)
        for rows in [[], [ok,ok], [("x","apply",0,0,0)], [("x","observe",0,0,0.)],
                     [("x","observe",0,"0",0)], [("x","observe",0,0)]]:
            with self.assertRaises(ValueError):
                check_manual_latch(rows)


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.run = Replay(self.root, "a"*64)
        self.state = dict(ok=True, normalVisibleRuntime=True, projectMatches=True,
                          pageVisible=True, windowVisible=True, pageId="home", pageError="",
                          lastLuaCallbackError={}, runtimeException=False, instanceId="instance",
                          inputArtifactSha256="a"*64, captureCount=1,
                          widgets=[dict(widgetId="a", visible=True, value=0, quality=2),
                                   dict(widgetId="b", visible=True, value=False, quality=2)])
        self.save()

    def save(self, **changes):
        (self.root/"sample.json").write_text(json.dumps(dict(self.state, **changes)), "utf8")

    def step(self, **kw):
        return self.run.step("sample", "home", "a", "b", **kw)

    def test_generated_share_checks_rows_zero_hint_and_stale_slices(self):
        def control(key, kind, **values):
            item = dict(widgetId=key, widgetType=kind, visible=True)
            item.update(values)
            self.state["widgets"].append(item)
            return item

        total = control("sum", "lcd", value="0")
        chart = control("share_chart", "chart", visible=False)
        status = control("share_total", "label", text="暂无样本")
        for i, name in enumerate(("A", "B")):
            control(f"share_name{i}", "label", text=name)
            control(f"share_data{i}", "label", text="0")
            control(f"share_bar{i}", "pro_h", visible=False, value=0)
            control(f"share_slice{i}", "label", visible=i == 0, text="")
        by_id = {v["widgetId"]: v for v in self.state["widgets"]}

        def read(names=("A", "B")):
            self.save()
            return self.run.integer_share("sample", "home", "sum", names)

        with self.assertRaisesRegex(ValueError, "zero hint"):
            read()
        by_id["share_slice0"]["text"] = "分项合计为零\n暂无占比"
        self.assertEqual(read(), (0, 0))
        self.state["captureCount"] += 1
        status["text"] = "分项占比"
        total["value"] = 10
        for i, name in enumerate(("A", "B")):
            n = (6, 4)[i]
            by_id[f"share_data{i}"]["text"] = f"{n}  {10*n}.0%"
            by_id[f"share_bar{i}"].update(visible=True, value=100*n)
            by_id[f"share_slice{i}"].update(visible=True, text=f"{name}\n{10*n}.0%")
        with self.assertRaisesRegex(ValueError, "share_chart"):
            read()
        chart["visible"] = True
        with self.assertRaisesRegex(ValueError, "category"):
            read(("B", "A"))
        for key, field, bad in (("share_slice0", "text", "A\n40.0%"),
                                ("share_data1", "visible", False),
                                ("share_bar0", "value", 601),
                                ("share_bar0", "quality", 0),
                                ("share_total", "text", "分项与总量不符"),
                                ("sum", "value", 11)):
            row = by_id[key]
            old = row.get(field, 2)
            row[field] = bad
            with self.assertRaises(ValueError, msg=key):
                read()
            row[field] = old
        self.assertEqual(read(), (6, 4))
        with self.assertRaisesRegex(ValueError, "stale capture"):
            read()

    def test_changed_integer_with_stale_pixels_is_not_a_pass(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        lcd = self.state["widgets"][0]
        lcd.update(widgetType="lcd", windowRect=dict(x=10,y=20,width=40,height=18))
        self.state.update(windowWidth=100, windowHeight=60)
        self.save()
        (self.root/"sample.png").touch()
        def crop(box):
            self.assertEqual(box, (15,30,75,57))
            return SimpleNamespace(tobytes=lambda: pixels)
        image = SimpleNamespace(size=(150,90), crop=crop)
        check = integer_lcd_changes(lambda path: nullcontext(image), "a")
        pixels = b"zero"
        self.step(visual=check)
        self.save(captureCount=2)
        self.step(visual=check)
        lcd["value"] = 1
        self.save(captureCount=3)
        with self.assertRaisesRegex(ValueError, "unchanged LCD pixels"):
            self.step(visual=check)
        self.assertEqual(self.run.position, 2)
        pixels = b"one"
        self.assertEqual(self.step(visual=check), (1, False))

    def test_lamp_pixels_independent_of_receipt_and_scaled(self):
        from contextlib import nullcontext
        from types import SimpleNamespace
        off, on = (40,60,90), (180,220,250)
        self.state["widgets"][1].update(widgetType="bit_lamp",
                                        windowRect=dict(x=20,y=10,width=24,height=24))
        self.save(windowWidth=100, windowHeight=60)
        (self.root/"sample.png").touch()
        image = SimpleNamespace(size=(150,90), getpixel=lambda pt:on)
        reader = lambda path:nullcontext(image)
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            lamp_pixels(reader, {"b":(off,off)})
        visual = lamp_pixels(reader, {"b":(off,on)})
        with self.assertRaisesRegex(ValueError, "pixel"):
            self.step(visual=visual)
        self.assertEqual(self.run.position,0)
        image.getpixel = lambda pt:off if abs(pt[0]-48)+abs(pt[1]-33) <= 3 else on
        self.assertEqual(self.step(visual=visual),(0,False))

    def test_timeline_checks_transition_and_stopped_frames(self):
        def capture(pos, bar, lights, running=True):
            widgets = [dict(widgetId=k, visible=True, value=v)
                       for k, v in zip("abcde", (pos, bar, *lights))]
            self.save(widgets=widgets, captureCount=self.run.position+1)
            return self.run.timeline("sample", "home", "a", "b", ("c","d","e"),
                                     (3,7,2), running=running)
        capture(2, 2, (True,False,False))
        capture(3, 3, (False,True,False))
        capture(10, 10, (False,False,True))
        capture(10, 10, (False,False,False), False)
        for args in [(2,2,(False,True,False)), (3,2,(False,True,False)),
                     (3,3,(False,1,False)), (12,12,(False,False,False)),
                     (4,4,(False,True,False),False), (0,0,(True,True,False))]:
            with self.assertRaises(ValueError):
                capture(*args)

    def test_scene_feedback_requires_live_frame_clear_labels_and_same_value(self):
        self.state["widgets"][1]["widgetType"] = "bit_lamp"
        view = dict(widgetId="view", visible=True, widgetType="scene3d")
        self.state["widgets"].append(view)
        links = {"view":{"motor":"b"}}
        scene = dict(frameReady=True, loadedInstanceCount=1, instanceStatusesTruncated=False,
                     instanceStatuses=[dict(id="motor", hasValue=True, value="false")],
                     labelLayout=dict(ready=True, clearIds=["motor"]))
        for change in [dict(frameReady=False),dict(loadedInstanceCount=0),dict(instanceStatusesTruncated=True),
                       dict(instanceStatuses=scene["instanceStatuses"]*2),dict(labelLayout=dict(ready=True)),
                       dict(instanceStatuses=[dict(id="motor", hasValue=True, value="true")])]:
            view["scene3d"] = dict(scene, **change)
            self.save()
            with self.assertRaises(ValueError):
                self.step(scene_links=links)
        view["scene3d"] = scene
        self.save()
        self.assertEqual(self.step(scene_links=links), (0, False))

    def test_zeros_and_false_are_observed(self):
        a, b = self.step()
        self.assertEqual(a, 0)
        self.assertIs(b, False)
        with self.assertRaisesRegex(ValueError, "stale"):
            self.step()

    def test_rejects_stale_or_unavailable(self):
        self.step()
        for change in (dict(pageId="other"), dict(instanceId="other"), dict(inputArtifactSha256="b"*64),
                       dict(lastLuaCallbackError={"error":"failed"}), dict(runtimeException=True),
                       dict(widgets=[]), dict(widgets=self.state["widgets"]*2)):
            self.save(captureCount=2, **change)
            with self.assertRaises(ValueError):
                self.step()
        for change in (dict(quality=0), dict(visible=False), dict(value="<masked>"),
                       dict(value="<not-requested>"), dict(value=None), dict(unavailableMask=True)):
            self.save(captureCount=2, widgets=[dict(self.state["widgets"][0], **change), self.state["widgets"][1]])
            with self.assertRaises(ValueError):
                self.step()

    def test_action_must_match_instance_order_and_button(self):
        self.step()
        self.save(captureCount=2)
        receipt = dict(immediateState=self.state, commandId="c", widgetId="go", pending=False,
                       pressDispatched=True, pressAccepted=True, releaseAttempted=True,
                       releaseDispatched=True, releaseAccepted=True)
        path = self.root/"sample.action.json"
        for key in ("pressAccepted", "releaseAttempted", "releaseAccepted"):
            path.write_text(json.dumps(dict(receipt, **{key:False})), "utf8")
            with self.assertRaisesRegex(ValueError, key):
                self.step(button="go")
        for change in (dict(captureCount=True), dict(pageError="failed")):
            path.write_text(json.dumps(dict(receipt, immediateState=dict(self.state, **change))), "utf8")
            with self.assertRaisesRegex(ValueError, "mismatched"):
                self.step(button="go")
        path.write_text(json.dumps(receipt), "utf8")
        with self.assertRaises(ValueError):
            self.step(button="wrong")
        self.step(button="go")
        self.save(captureCount=3)
        with self.assertRaisesRegex(ValueError, "repeated"):
            self.step(button="go")

    def test_reject_traversal(self):
        with self.assertRaises(ValueError):
            self.run.step("../sample", "home", "a")


if __name__ == "__main__":
    unittest.main()
