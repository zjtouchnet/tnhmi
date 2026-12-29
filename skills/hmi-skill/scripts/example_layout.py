"""Detect reuse of a whole reference layout, independent of names and values."""
from collections import Counter
import json
from pathlib import Path

EXAMPLES = Path(__file__).resolve().parents[1] / "assets/examples"


def bounds(widget):
    return tuple(float(widget.get(k, default)) for k, default in
                 (("x", 0), ("y", 0), ("width", 120), ("height", 48)))


def rect_fill_review(page_items):
    """Flag custom backgrounds masked by the untouched native rect fill."""
    defaults = None
    findings = []
    for path, page in page_items:
        ids = []
        for widget in page["widgets"]:
            if widget.get("widgetType") != "rect" or widget.get("visible") is False:
                continue
            props = widget.get("props") or {}
            fill = props.get("fill")
            bg = props.get("backgroundColor")
            if not isinstance(fill, dict) or not isinstance(bg, str) or not bg.startswith("#"):
                continue
            if defaults is None:
                source = EXAMPLES.parents[1] / "catalogs/controls/authoritative/rect.json"
                defaults = json.loads(source.read_bytes())["defaultProperties"]
            if (fill == defaults["fill"] and bg.casefold() not in
                    (defaults["backgroundColor"].casefold(), fill["color"].casefold())):
                ids.append(widget["widgetId"])
        if ids:
            findings.append(dict(page=path.name, count=len(ids), examples=ids[:3]))
            if len(findings) >= 6:
                break
    return findings


def signatures(page):
    """Compare both the whole page and the process drawing without its dashboard."""
    items = [(w.get("widgetType", ""), *bounds(w)) for w in page["widgets"]]
    drawing = [item for item in items if item[0] in ("pipe", "picture")]
    for scope, group in (("page", items), ("process", drawing)):
        if len(group) < 8 or (scope == "process" and not any(t[0] == "pipe" for t in group)):
            continue
        left = min(x for _, x, y, w, h in group)
        top = min(y for _, x, y, w, h in group)
        width = max(1, max(x+w for _, x, y, w, h in group) - left)
        height = max(1, max(y+h for _, x, y, w, h in group) - top)
        # Quantize against the drawing extent, so moving or rescaling it is insufficient.
        yield scope, Counter((kind, round(40*(x-left)/width), round(40*(y-top)/height),
                              round(40*w/width), round(40*h/height))
                             for kind, x, y, w, h in group)


def matched_count(shapes, layout, size):
    """Pair exact boxes first. A small move across a rounding boundary is not a redesign."""
    exact = shapes & layout
    count = exact.total()
    if count >= .8 * size or count < .35 * size:
        return count
    available = layout - exact
    for (kind,x,y,w,h), copies in (shapes-exact).items():
        for dx,dy in ((0,1),(0,-1),(1,0),(-1,0),(1,1),(1,-1),(-1,1),(-1,-1)):
            key = kind,x+dx,y+dy,w,h
            paired = min(copies, available[key])
            if paired:
                available[key] -= paired
                copies -= paired
                count += paired
            if not copies:
                break
    return count


def _closest_example(shapes, references):
    best = None
    total = shapes.total()
    for ref, layout, other in references:
        size = max(total, other)
        if min(total, other) < 0.8 * size:
            continue
        count = matched_count(shapes, layout, size)
        if count >= 0.8 * size and (best is None or count / size > best["ratio"]):
            best = dict(example=ref.relative_to(EXAMPLES).as_posix(),
                        matched=count, compared=size, ratio=count / size)
    return best


def review(page_items):
    refs = None
    last = {}
    matches = []
    for path, page in page_items:
        if path.resolve().is_relative_to(EXAMPLES):
            continue
        best = None
        for scope, shapes in signatures(page):
            if refs is None:
                refs = {}
                for ref in sorted(EXAMPLES.rglob("*.tui")):
                    for key, layout in signatures(json.loads(ref.read_bytes())):
                        refs.setdefault(key, []).append((ref, layout, layout.total()))
            # One prior signature per scope for adjacent instances. The greedy
            # near-match pass depends on iteration order, unlike Counter equality.
            ordered = tuple(shapes.items())
            if scope not in last or last[scope][0] != ordered:
                last[scope] = ordered, _closest_example(shapes, refs.get(scope, ()))
            candidate = last[scope][1]
            if candidate and (best is None or candidate["ratio"] > best["ratio"]):
                best = dict(page=path.name, example=candidate["example"], scope=scope,
                            matched=candidate["matched"], compared=candidate["compared"],
                            ratio=candidate["ratio"])
        if best:
            matches.append(best)
            if len(matches) == 5:
                break
    return matches


# Measured on gallery images, never in page space. A direction names the
# outside of the flange; the pipe must present its opposite end.
PORTS = {
    "hx_exchanger_flanged.png": (269, 403, [("right", 257, 65), ("right", 257, 259)]),
    "hx_pump_flanged.png": (401, 205, [("top", 315, 5), ("right", 377, 110)]),
    "hx_radiator_flanged.png": (249, 166, [("left", 22, 28), ("bottom", 209, 151)]),
    "hx_tank_flanged.png": (175, 262, [("left", 23, 217)]),
    "hx_valve_flanged.png": (123, 112, [("left", 18, 80), ("right", 106, 80)]),
    "hx_filter_flanged.png": (133, 67, [("left", 23, 26), ("right", 111, 26)]),
    "hx_check_flanged.png": (96, 64, [("left", 6, 34), ("right", 89, 34)]),
}


def port_pattern(source):
    if isinstance(source, str) and source in PORTS:
        width, height, ports = PORTS[source]
        result = dict(size=[width, height], ports=ports)
        if source == "hx_tank_flanged.png":
            result["sightRect"] = [69, 47, 40, 159]
        return result


def port_positions(widget, pattern):
    x, y, w, h = bounds(widget)
    pw, ph = pattern["size"]
    scale = min(w/pw, h/ph)
    for side, dx, dy in pattern["ports"]:
        yield side, x+(w-pw*scale)/2+dx*scale, y+(h-ph*scale)/2+dy*scale


def pipe_tips(widget):
    props = widget.get("props", {})
    kind = props.get("pipe.type")
    orientation = props.get("pipe.rotation.orientation", 0)
    if (props.get("pipe.rotation.angle_degrees", 0) or orientation not in (0, 1)
            or (kind != "straight" and orientation) or not isinstance(kind, str)):
        return
    x, y, w, h = bounds(widget)
    directions = {
        "straight": "TB" if props.get("pipe.rotation.orientation") == 1 else "LR",
        "elbow_north": "LB", "elbow_east": "LT", "elbow_south": "TR", "elbow_west": "RB"
    }.get(kind, "")
    tips = {"L": ("right", x, y+h/2), "R": ("left", x+w, y+h/2),
            "T": ("bottom", x+w/2, y), "B": ("top", x+w/2, y+h)}
    diameter = props.get("pipe.outer_width_override")
    if not isinstance(diameter, (int, float)) or diameter <= 0:
        diameter = min(w, h)
    for side in directions:
        yield (*tips[side], max(6, min(24, diameter * 0.65)))


def join_review(page_items):
    """A reciprocal ID alone does not connect two physically separated straight pipes."""
    gaps = []
    for path, page in page_items:
        ends = {}
        links = []
        for widget in page["widgets"]:
            props = widget.get("props", {})
            if widget["widgetType"] != "pipe" or props.get("pipe.type") != "straight":
                continue
            wid = widget["widgetId"]
            for endpoint, (_, x, y, _) in zip(("start", "end"), pipe_tips(widget)):
                ends[wid, endpoint] = (x, y)
            for ep, peer in (props.get("pipe.connections") or {}).items():
                if wid < peer["peer_id"]:
                    links.append(((wid, ep), (peer["peer_id"], peer["peer_endpoint"])))
        for a, b in links:
            if a not in ends or b not in ends:
                continue
            delta = max(abs(i-j) for i, j in zip(ends[a], ends[b]))
            if delta > 4:
                gaps.append(dict(page=path.name, first=a, second=b, gapPx=round(delta, 1)))
                if len(gaps) == 8:
                    return gaps
    return gaps


def port_review(page_items):
    """Screen obvious gaps on unrotated, aspect-fit gallery parts, not flow logic."""
    gaps = []
    for path, page in page_items:
        parts, tips = [], []
        for widget in page["widgets"]:
            props = widget.get("props", {})
            if widget["widgetType"] == "pipe":
                tips.extend(pipe_tips(widget))
            if widget["widgetType"] == "picture" and props.get("fitMode") == "contain":
                pattern = port_pattern(props.get("imageSource"))
                if pattern and not widget.get("rotation") and not props.get("rotation"):
                    parts.append((widget, pattern))
        if len(parts) < 2 or not tips:
            continue
        for widget, pattern in parts:
            for side, px, py in port_positions(widget, pattern):
                if not any(s == side and abs(px-u) <= tol and abs(py-v) <= tol
                           for s, u, v, tol in tips):
                    gaps.append(dict(page=path.name, widget=widget["widgetId"],
                                     side=side, expected=[round(px), round(py)]))
                    if len(gaps) == 8:
                        return gaps
    return gaps
