"""Read-only assertions on captures from the visible TN runtime QA bridge.

Use a trusted local test to specify the required order and business invariants.
An activation receipt by itself is never a business assertion.
"""
import hashlib
import json
import math
import re
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_integer_share(tag, total, rows):
    """Check one local integer breakdown. Supply visible (text, bar) pairs
    from the same frame. For an empty breakdown supply None for hidden bars.
    """
    # LCDs can expose a numeric binding or the text of the synchronized sample.
    if isinstance(total, str) and re.fullmatch(r"[0-9]{1,16}", total):
        total = int(total)
    require(type(total) is int and total >= 0 and 2 <= len(rows) <= 5,
            f"{tag}: invalid total or number of categories")
    counts = []
    for index, (label, bar) in enumerate(rows):
        match = re.fullmatch(r"([0-9]+)(?:\s+([0-9]{1,3})\.([0-9])%)?", str(label))
        require(match and len(match[1]) <= 16, f"{tag}/{index}: invalid quantity")
        n = int(match[1])
        counts.append(n)
        if total:
            require(match[2] and type(bar) is int and 0 <= bar <= 1000 and
                    bar == int(match[2])*10 + int(match[3]) and
                    2*abs(bar*total - n*1000) <= total,
                    f"{tag}/{index}: inconsistent percentage or bar")
        else:
            require(bar is None and match[2] is None, f"{tag}/{index}: stale percentage")
    require(sum(counts) == total, f"{tag}: displayed total differs from parts")
    return tuple(counts)


def check_rate_window(tag, before, after, rates, *, ticks=None):
    """Verify synchronized whole-tick counters with unchanged commands in one interval.

    Rates are the expected deltas per tick, 0 for a stopped unit. If elapsed
    ticks are unknown, require progress by a common positive number of ticks.
    This does not measure wall-clock speed or support resets or saturation.
    """
    for row in (before, after, rates):
        require(isinstance(row, (tuple, list)) and row
                and all(type(v) is int and v >= 0 for v in row), f"{tag}: expected unsigned counters")
    require(len(before) == len(after) == len(rates), f"{tag}: mismatched counter groups")
    require(ticks is None or type(ticks) is int and ticks > 0, f"{tag}: expected positive ticks")
    elapsed = ticks
    for i, (a, b, rate) in enumerate(zip(before, after, rates)):
        if not rate:
            require(a == b, f"{tag}/{i}: stopped counter changed from {a} to {b}")
            continue
        if elapsed is None:
            require(b > a, f"{tag}/{i}: running counter did not advance from {a} to {b}")
            elapsed = (b - a) // rate
        require(b - a == rate * elapsed,
                f"{tag}/{i}: observed {a} -> {b}, expected {rate} per tick over {elapsed} ticks")
    return elapsed


def check_manual_latch(samples):
    """Check one alarm starting clear, with acknowledgment and manual reset.

    Supply (tag, event, active, locked, acknowledged) in observation order,
    including every change of condition and operator action. Use "observe"
    when only checking unchanged state. Event names come from the independent
    test plan, never from the generated lamps. Coverage is up to the caller.
    """
    active = locked = acknowledged = False
    seen = set()
    for tag, event, *values in samples:
        require(isinstance(tag, str) and tag and tag not in seen, "Expected unique observation tag")
        seen.add(tag)
        require(len(values) == 3 and all(type(v) is bool or type(v) is int and v in (0, 1)
                                        for v in values), f"{tag}: expected three binary readings")
        if event == "raise":
            if not active:
                acknowledged = False
            active = locked = True
        elif event == "restore":
            active = False
        elif event == "ack":
            acknowledged = locked
        elif event == "reset":
            if not active and acknowledged:
                locked = acknowledged = False
        else:
            require(event == "observe", f"{tag}: unknown alarm event")
        expected = [active, locked, acknowledged]
        require(values == expected, f"{tag}/{event}: expected active, locked, acknowledged "
                f"{expected}, observed {values}")
    require(seen, "Missing alarm observations")


def integer_lcd_changes(open_rgb, *keys):
    """Reject identical pixels for distinct integers on the same unscaled LCD.

    Use one callback per replay, with controls configured to show exact integers.
    A changed image alone does not certify the glyphs or the absence of overlays.
    """
    require(callable(open_rgb) and keys and len(set(keys)) == len(keys), "Specify integer LCDs")
    last = {}

    def check(path, state, observed):
        require(path.resolve(strict=True) == path, "Unexpected screenshot path")
        current, stale = {}, []
        with open_rgb(path) as image:
            width, height = image.size
            w, h = state["windowWidth"], state["windowHeight"]
            require(w > 0 and h > 0 and abs(width*h-height*w) <= w+h, "Window aspect mismatch")
            for key in keys:
                lcd = observed.get(key, {})
                require(lcd.get("widgetType") == "lcd" and type(lcd.get("value")) is int,
                        f"{key}: expected an observed integer LCD")
                rect = lcd["windowRect"]
                x,y,a,b = (rect[k] for k in ("x","y","width","height"))
                require(a > 0 and b > 0 and 0 <= x <= w-a and 0 <= y <= h-b,
                        f"{key}: invalid visible LCD bounds")
                box = (round(x*width/w), round(y*height/h),
                       round((x+a)*width/w), round((y+b)*height/h))
                require(box[2] > box[0] and box[3] > box[1], f"{key}: empty LCD crop")
                digest = hashlib.sha256(image.crop(box).tobytes()).digest()
                identity = (state["pageId"], key)
                previous = last.get(identity)
                if previous and previous[:2] == (box, digest) and previous[2] != lcd["value"]:
                    stale.append(f"{key} {previous[2]} -> {lcd['value']}")
                current[identity] = (box, digest, lcd["value"])
        require(not stale, f"{path.stem}: unchanged LCD pixels for " + ", ".join(stale))
        last.update(current)
    return check


def lamp_pixels(open_rgb, colors, tolerance=24):
    """Optional visible-window check. Supply a local RGB image reader and independently
    calibrated {control: (off_rgb, on_rgb)} for lamps with a solid luminous centre.
    No image library is needed for other checks. Unsupported styles must fail closed.
    """
    require(callable(open_rgb) and isinstance(colors, dict) and colors
            and type(tolerance) is int and 0 <= tolerance < 128, "Specify calibrated lamps")

    def distance(a, b):
        return max(abs(x-y) for x,y in zip(a,b))

    for key, pair in colors.items():
        require(len(pair) == 2 and all(len(c) == 3 and all(type(v) is int and 0 <= v <= 255
                for v in c) for c in pair) and distance(*pair) > 2*tolerance,
                f"{key}: ambiguous lamp calibration")

    def check(path, state, observed):
        require(path.resolve(strict=True) == path, "Unexpected screenshot path")
        with open_rgb(path) as image:
            width, height = image.size
            w, h = state["windowWidth"], state["windowHeight"]
            require(w > 0 and h > 0 and abs(width*h-height*w) <= w+h, "Window aspect mismatch")
            for key, pair in colors.items():
                lamp = observed.get(key, {})
                require(lamp.get("widgetType") == "bit_lamp" and type(lamp.get("value")) is bool,
                        f"{key}: expected an observed BOOL lamp")
                rect = lamp["windowRect"]
                x,y,a,b = (rect[k] for k in ("x","y","width","height"))
                require(a >= 12 and b >= 12 and 0 <= x <= w-a and 0 <= y <= h-b,
                        f"{key}: invalid visible lamp bounds")
                expected = pair[int(lamp["value"])]
                for dx, dy in ((0,0), (-1,0), (1,0), (0,-1), (0,1)):
                    pt = (int((x+a*(.5+dx/12))*width/w), int((y+b*(.5+dy/12))*height/h))
                    pixel = image.getpixel(pt)
                    require(isinstance(pixel, tuple) and len(pixel) in (3,4)
                            and (len(pixel) == 3 or pixel[3] == 255)
                            and distance(pixel,expected) <= tolerance,
                            f"{path.stem}/{key}: pixel {pixel} disagrees with feedback {lamp['value']}")
    return check


class Replay:
    def __init__(self, directory, artifact_sha256):
        self.root = Path(directory).resolve(strict=True)
        require(re.fullmatch("[0-9a-f]{64}", artifact_sha256), "Expected the tested XDP digest")
        self.digest = artifact_sha256
        self.instance = None
        self.position = 0
        self.commands = set()

    def _read(self, filename):
        path = self.root/filename
        require(path.resolve(strict=True) == path, "Unexpected capture path")
        return json.loads(path.read_bytes())

    def integer_share(self, tag, page, total, names, *, button=None, visual=None):
        """Verify a generated integer shareTotal page. Supply category names in
        expected order, independently of the capture. Pixels are a separate check.
        """
        require(isinstance(names, (tuple, list)) and 2 <= len(names) <= 5
                and all(isinstance(n, str) and n.strip() for n in names)
                and len(set(names)) == len(names), "Expected distinct categories")
        data = ["share_data" + str(i) for i in range(len(names))]
        keys = [total, "share_total", *data]
        require(len(set(keys)) == len(keys), "Specify the independent total LCD")
        result = []

        def check(path, state, observed):
            widgets = {w["widgetId"]: w for w in state["widgets"]}

            def widget(key, kind, visible=None):
                w = widgets.get(key)
                require(w and w.get("widgetType") == kind and type(w.get("visible")) is bool
                        and (visible is None or visible == w["visible"])
                        and not w.get("unavailableMask") and w.get("quality", 2) == 2,
                        f"{tag}/{key}: unexpected type, visibility or quality")
                return w

            require({key for key in widgets if re.fullmatch(r"share_data[0-9]+", key)} == set(data),
                    f"{tag}: unexpected categories")
            value = widget(total, "lcd")["value"]
            empty = value in ("0", 0)
            widget("share_chart", "chart", not empty)
            status = widget("share_total", "label", True)["text"]
            require(status == ("暂无样本" if empty else "分项占比"), f"{tag}: {status}")
            parts = []
            for i, name in enumerate(names):
                caption = widget(f"share_name{i}", "label", True)["text"]
                require(caption == name, f"{tag}/{i}: wrong category")
                label = widget(data[i], "label", True)["text"]
                bar = widget(f"share_bar{i}", "pro_h", not empty)
                parts.append((label, None if empty else bar["value"]))
            counts = check_integer_share(tag, value, parts)
            for i, count in enumerate(counts):
                item = widget(f"share_slice{i}", "label")
                if empty:
                    require(item["visible"] == (i == 0), f"{tag}: stale empty chart")
                    if i == 0:
                        require(item["text"] == "分项合计为零\n暂无占比", f"{tag}: missing zero hint")
                elif item["visible"]:
                    lines = item["text"].splitlines()
                    pct = parts[i][0].split()[-1]
                    expected = [names[i], pct] if len(names[i]) <= 6 else [pct]
                    require(count > 0 and lines == expected,
                            f"{tag}/{i}: stale slice label")
            if visual is not None:
                visual(path, state, observed)
            result.extend(counts)

        self.step(tag, page, *keys, button=button, visual=check)
        return tuple(result)

    def timeline(self, tag, page, elapsed, progress, phases, seconds, *, running, button=None,
                 extra=(), visual=None):
        """Check one captured frame against an independently specified process schedule."""
        require(type(running) is bool and 2 <= len(phases) == len(seconds) <= 6
                and all(type(n) is int and n > 0 for n in seconds),
                f"{tag}: invalid timeline expectation")
        keys = (elapsed, progress, *phases, *extra)
        require(len(set(keys)) == len(keys), f"{tag}: duplicate timeline control")
        readings = self.step(tag, page, *keys, button=button, visual=visual)
        pos, bar = readings[:2]
        require(type(pos) is int and 0 <= pos < sum(seconds)
                and type(bar) in (int, float) and pos == bar,
                f"{tag}: elapsed {pos} and progress {bar} must agree within the period")
        start = 0
        for key, duration, value in zip(phases, seconds, readings[2:]):
            expected = running and start <= pos < start + duration
            require(value is expected, f"{tag}/{key}: expected {expected} at {pos}s, observed {value}")
            start += duration
        return readings

    def step(self, tag, page, *controls, button=None, scene_links=None, visual=None):
        """Return visible readings in requested order, failing closed on missing data."""
        require(re.fullmatch(r"[\w-]+", tag) and controls, "Specify a capture tag and observed controls")
        state = self._read(tag+".json")
        for key in ("ok", "normalVisibleRuntime", "projectMatches", "pageVisible", "windowVisible"):
            require(state.get(key) is True, f"{tag}: expected {key}")
        require(state["runtimeException"] is False and not state["lastLuaCallbackError"]
                and not state["pageError"], f"{tag}: runtime fault")
        require(state["inputArtifactSha256"] == self.digest and state["pageId"] == page,
                f"{tag}: wrong build or page")
        instance = state["instanceId"]
        require(instance and self.instance in (None, instance), f"{tag}: runtime instance changed")
        pos = state["captureCount"]
        require(type(pos) is int and pos > self.position, f"{tag}: stale capture")
        if button:
            receipt = self._read(tag+".action.json")
            command = receipt["commandId"]
            require(command and command not in self.commands and receipt["widgetId"] == button
                    and receipt["pending"] is False, f"{tag}: missing or repeated action")
            for key in ("pressDispatched", "pressAccepted", "releaseAttempted",
                        "releaseDispatched", "releaseAccepted"):
                require(receipt.get(key) is True, f"{tag}: expected {key}")
            result = receipt["immediateState"]
            require(result["instanceId"] == instance and result["inputArtifactSha256"] == self.digest
                    and type(result["captureCount"]) is int and self.position <= result["captureCount"] < pos
                    and not result["pageError"] and not result["lastLuaCallbackError"]
                    and result["runtimeException"] is False, f"{tag}: mismatched or failed action")
        widgets = {w["widgetId"]: w for w in state["widgets"]}
        require(len(widgets) == len(state["widgets"]), f"{tag}: ambiguous widget IDs")
        values = []
        for key in controls:
            w = widgets.get(key)
            require(w and w["visible"] is True and not w.get("unavailableMask")
                    and ("quality" not in w or w["quality"] == 2), f"{tag}/{key}: unavailable")
            value = w.get("value", w.get("text"))
            require((isinstance(value, str) and value.strip() not in ("", "<not-requested>", "<masked>"))
                    or type(value) in (int, bool) or (type(value) is float and math.isfinite(value)),
                    f"{tag}/{key}: missing reading")
            values.append(value)
        if scene_links is not None:
            require(isinstance(scene_links, dict) and scene_links, "Specify scene controls and feedback")
            for key, links in scene_links.items():
                view = widgets.get(key, {})
                scene = view.get("scene3d", {})
                require(view.get("visible") is True and not view.get("unavailableMask")
                        and view.get("widgetType") == "scene3d" and scene.get("frameReady") is True
                        and scene.get("instanceStatusesTruncated") is False,
                        f"{tag}/{key}: missing or incomplete scene")
                layout = scene.get("labelLayout", {})
                rows = scene.get("instanceStatuses", [])
                statuses = {row["id"]: row for row in rows}
                require(isinstance(links,dict) and links and len(statuses) == len(rows)
                        and scene.get("loadedInstanceCount", 0) >= len(links)
                        and layout.get("ready") is True, f"{tag}/{key}: incomplete model evidence")
                for owner, feedback in links.items():
                    lamp = widgets.get(feedback, {})
                    row = statuses.get(owner, {})
                    require(feedback in controls and lamp.get("widgetType") == "bit_lamp"
                            and type(lamp.get("value")) is bool and row.get("hasValue") is True
                            and row.get("value") in (("true","1") if lamp["value"] else ("false","0"))
                            and owner in layout.get("clearIds", []),
                            f"{tag}/{key}/{owner}: check 3D feedback and label visibility")
        if visual is not None:
            visual(self.root/(tag+".png"), state, {key:widgets[key] for key in controls})
        if button:
            self.commands.add(command)
        self.instance, self.position = instance, pos
        return tuple(values)
