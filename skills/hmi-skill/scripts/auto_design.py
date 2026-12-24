"""Coordinate-free input for fresh native HMI pages. No driver writes or network calls."""
from collections import defaultdict
from graphlib import TopologicalSorter, CycleError
import json
import re

from example_layout import port_pattern, port_positions
from page_compose import identifier, require, VECTORS

# Names in measured gallery port order. Geometry lives only in example_layout.
PORT_NAMES = {
    "exchanger": ("upper", "lower"), "tank": ("out",), "pump": ("out", "in"),
    "radiator": ("in", "out"), "valve": ("left", "right"),
    "check": ("left", "right"), "filter": ("left", "right"),
}


def text(value):
    require(isinstance(value, str) and value.strip() and value.isprintable(), "Use a visible one-line caption")
    return value


def topology(nodes, links, diameter, outlet=None):
    """Horizontal flange directions impose a partial order, independent of flow direction."""
    require(isinstance(links, list) and len(links) <= len(nodes), "Supply at most one link per available port pair")
    graph = TopologicalSorter()
    equipment, routes = {}, []
    for key, kind, caption in nodes:
        identifier(key)
        require(key not in equipment, "Duplicate equipment id: " + key)
        require(isinstance(kind, str), "Supply a role or a gallery file")
        if kind in PORT_NAMES:
            source = "hx_" + kind + "_flanged.png"
        else:
            require(isinstance(kind, str) and re.fullmatch(r"[\w.-]+\.(svg|png|jpg)", kind),
                    "Unknown role. Use an exact verified gallery filename for standalone equipment")
            source = kind
        graph.add(key)
        equipment[key] = (source, text(caption), kind)

    def endpoint(name):
        key, port = name.split(".")
        require(key in equipment, "Missing device: " + key)
        source, _, kind = equipment[key]
        require(port in PORT_NAMES.get(kind, ()), "No measured port: " + name)
        index = PORT_NAMES[kind].index(port)
        return [key, index], port_pattern(source)["ports"][index][0]

    for i, pair in enumerate(links):
        require(isinstance(pair, list) and len(pair) in (2, 3)
                and all(isinstance(v, str) for v in pair[:2]), "Use [source.port,target.port,optionalFeedback]")
        a, side = endpoint(pair[0])
        b, end = endpoint(pair[1])
        require(a[0] != b[0] and side != end, "Use explicit routes for same-side connections")
        for src, dst, direction in ((a, b, side), (b, a, end)):
            if direction == "left":
                graph.add(src[0], dst[0])
            elif direction == "right":
                graph.add(dst[0], src[0])
        route = {"id": "flow_" + str(i+1), "from": a, "to": b, "diameter": diameter}
        if len(pair) == 3:
            route["feedback"] = pair[2]
        routes.append(route)
    if outlet is not None:
        require(isinstance(outlet, list) and len(outlet) in (2, 3) and isinstance(outlet[0], str),
                "Use [source.port,destination caption,optionalFeedback] for one external outlet")
        src, side = endpoint(outlet[0])
        require(side in ("left", "right"), "Use an outward horizontal port for an external outlet")
        route = {"id": "out", "from": src, "diameter": diameter}
        if len(outlet) == 3:
            route["feedback"] = outlet[2]
        routes.append(route)
    try:
        return {k: equipment[k] for k in graph.static_order()}, routes
    except CycleError as error:
        raise ValueError("Port directions conflict. Split into rows or provide explicit parts and via") from error


def place(equipment, routes, box):
    """Fit one lane. Snap horizontal pipes together, then centre each connected group."""
    x, y, width, height = box
    count = len(equipment)
    gap = min(width // (count*5), max(48, width // 14))
    room = width - (count-1)*gap
    weights = {}
    for key, (source, _, _) in equipment.items():
        size = (port_pattern(source) or {}).get("size", [240, 200])
        weights[key] = min(size[0], size[1]*2)
    diameter = routes[0]["diameter"] if routes else 0
    # Reserve an outer channel when a return leaves vertically and crosses another unit.
    order = list(equipment)
    def vertical(ref):
        key, index = ref
        return port_pattern(equipment[key][0])["ports"][index][0]
    for link in routes:
        a, b = link["from"], link["to"]
        if abs(order.index(a[0])-order.index(b[0])) > 1 and "bottom" in (vertical(a), vertical(b)):
            height -= 4*diameter
            break
    shapes, ports, adj = {}, {}, defaultdict(list)
    for key, (source, caption, _) in equipment.items():
        pattern = port_pattern(source)
        w = round(room * weights[key] / sum(weights.values()))
        h = height
        if pattern:
            pw, ph = pattern["size"]
            h = min(height, round(w*ph/pw))
            w = min(w, round(h*pw/ph))
        require(w >= 48 and h >= 40, "Drawing too dense. Split equipment across rows")
        shapes[key] = dict(type="picture", id=key, x=0, y=0, width=w, height=h, z=1,
                           props={"imageSource": source, "fitMode": "contain"})
        if pattern:
            for i, (direction, _, dy) in enumerate(port_positions(shapes[key], pattern)):
                ports[key, i] = direction, round(dy)
    for route in routes:
        a, b = tuple(route["from"]), tuple(route["to"])
        side, ay = ports[a]
        end, by = ports[b]
        if VECTORS[side][0] and VECTORS[end][0]:
            adj[a[0]].append((b[0], ay-by))
            adj[b[0]].append((a[0], by-ay))

    offsets = {}
    for root in equipment:
        if root in offsets:
            continue
        local, stack = {root: 0}, [root]
        while stack:
            key = stack.pop()
            for other, delta in adj[key]:
                if other not in local:
                    local[other] = local[key]+delta
                    stack.append(other)
        top = min(local.values())
        bottom = max(dy+shapes[k]["height"] for k, dy in local.items())
        if bottom-top > height:
            # A common baseline is impossible. Let the native elbow planner join the offsets.
            for k in local:
                offsets[k] = (height-shapes[k]["height"])//2
        else:
            for k in local:
                offsets[k] = local[k]-top+(height-bottom+top)//2
    extra = width - sum(item["width"] for item in shapes.values())
    cursor = x + (extra//2 if count == 1 else 0)
    for k, item in shapes.items():
        item.update(x=cursor, y=y+offsets[k])
        cursor += item["width"] + extra//max(1, count-1)
    for link in routes:
        for name, peer in (("from", "to"), ("to", "from")):
            a, b = link[name], link[peer]
            if vertical(a) != "bottom" or vertical(b) not in ("left", "right"):
                continue
            sa, sb = shapes[a[0]], shapes[b[0]]
            if abs(order.index(a[0])-order.index(b[0])) <= 1:
                continue
            def anchor(item, index):
                pattern = port_pattern(item["props"]["imageSource"])
                _, ax, ay = list(port_positions(item, pattern))[index]
                return round(ax), round(ay)
            ax, _ = anchor(sa, a[1])
            bx, by = anchor(sb, b[1])
            elbow_x = bx + VECTORS[vertical(b)][0]*2*diameter
            channel = y+height+3*diameter
            bends = [[ax, channel], [elbow_x, channel], [elbow_x, by]]
            link["via"] = bends if name == "from" else bends[::-1]
    return shapes


def build(spec, resolve):
    require(set(spec) <= {"page", "design"}, "Use either design or explicit composition")
    design = spec["design"]
    require(isinstance(design, dict) and set(design) <= {
        "rows", "stages", "metrics", "levels", "monitor", "actions", "theme", "section", "gauge", "dock"},
        "Unknown design option")
    page = dict(spec["page"])
    w, h = page["pageWidth"], page["pageHeight"]
    require(type(w) is int and type(h) is int and w >= 800 and h >= 480, "Use a canvas of at least 800 x 480")
    rows, items = design.get("rows", []), design.get("metrics", [])
    stages = design.get("stages", [])
    require(isinstance(stages, list) and ("stages" not in design or
            (2 <= len(stages) <= 5 and "rows" not in design and "levels" not in design)),
            "Use 2..5 discrete stages, without rows or levels")
    require(isinstance(rows, list) and isinstance(items, list) and (rows or items or stages),
            "Supply rows, stages or metrics")
    actions, monitor = design.get("actions", []), design.get("monitor")
    require(isinstance(actions, list) and len(actions) <= 4, "Use up to four primary actions")
    theme = design.get("theme", "dark")
    require(theme in ("light", "dark"), "Choose light or dark")
    if theme == "dark":
        canvas, panel, ink, sub, accent, line = "#081624", "#10273B", "#F2F8FF", "#B0CCDE", "#50DCFF", "#25435A"
    else:
        canvas, panel, ink, sub, accent, line = "#EBF2F8", "#FFFFFF", "#112E47", "#405D73", "#0069A3", "#BCD2E0"
    page.setdefault("backgroundColor", canvas)
    widgets, grids, routes = [], [], []
    def add(kind, key, x, y, width, height, props, z=2):
        require(width > 0 and height > 0 and 0 <= x <= w-width and 0 <= y <= h-height,
                "Insufficient space for " + key)
        widgets.append(dict(type=kind, id=key, x=x, y=y, width=width, height=height, props=props, z=z))

    def rect(key, x, y, width, height, color):
        add("rect", key, x, y, width, height, {"fill": {"color": color}, "border": {"enabled": False},
                                               "borderColor": color}, 0)

    def label(key, title, x, y, width, height, size, color=ink, align="left"):
        units = sum(1.6 if ord(c) > 127 else .94 for c in text(title))
        size = min(size, int((width-6)/units))
        require(size >= 9, "Shorten caption or enlarge region: " + key)
        add("label", key, x, y, width, height, {"text": title, "textAlign": align,
            "textStyle": {"size": size, "color": color, "bold": True}})

    margin = min(30, w//64)
    head = min(86, max(58, h//11))
    footer = min(110, max(76, h//8)) if monitor is not None or actions else 0
    rect("header", 0, 0, w, head, panel)
    rect("marker", margin, head//4, 5, head//2, accent)
    label("page_heading", page["displayName"], margin+20, 0, w//2, head, head//3)
    if "section" in design:
        label("section", design["section"], w//2+margin*2, 0, w//2-margin*3, head, head//5, sub, "right")
    top = head+margin
    bw, bh = w-2*margin, h-top-margin-footer
    dock = design.get("dock", "side" if w/h >= 1.7 or "gauge" in design else "top")
    require(dock in ("side", "top"), "Choose side or top")
    if not rows and not stages:
        require("gauge" not in design, "Use a gauge beside an equipment row")
        cols = min(len(items), max(1, round((len(items)*bw/(2*bh))**.5)))
        grids.append(dict(box=[margin, top, bw, bh], columns=cols, theme=theme, items=items))
    elif dock == "side" and (items or "gauge" in design):
        cols = 2 if len(items) >= 2 and bh < 130+84*len(items) and "gauge" in design else 1
        mw = max(294 if cols == 2 else 194, w//5)
        mx, my, mh = w-margin-mw, top, bh
        bw -= mw+margin
        if "gauge" in design:
            key, source, ref, title = design["gauge"]
            require(isinstance(source, str) and re.fullmatch(r"[\w-]+\.svg", source),
                    "Use a verified scalar SVG short name")
            size = min(mw, mh-84*((len(items)+cols-1)//cols))
            require(size >= 130, "Enlarge the gauge column or use fewer metrics")
            add("picture", identifier(key), mx+(mw-size)//2, my, size, size,
                {"imageSource": source, "fitMode": "contain", "readDevice": resolve(ref),
                 "pic_options": {"svgParameters": {"tn-text": text(title)}}})
            my, mh = my+size+12, mh-size-12
        if items:
            grids.append(dict(box=[mx, my, mw, mh], columns=cols, theme=theme, items=items))
    elif items or "gauge" in design:
        require("gauge" not in design, "Use side dock for a gauge")
        mh = min(150, max(78, h//7))
        grids.append(dict(box=[margin, top, bw, mh], columns=len(items), theme=theme, items=items))
        top, bh = top+mh+margin, bh-mh-margin
    if stages:
        # One continuous lane, in process order. Arrows denote sequence, never live flow.
        gap = max(36, min(64, bw//24))
        available = bw-gap*(len(stages)-1)
        require(available//len(stages) >= 150 and bh >= 190,
                "Show fewer principal stages or use a separate detail page")
        bar = min(68, max(40, bh//7))
        for i, stage in enumerate(stages):
            require(isinstance(stage, list) and len(stage) == 4,
                    "Use [id, single gallery filename, stage title, caption] per step")
            key, source, title, note = stage
            identifier(key)
            require(isinstance(source, str) and re.fullmatch(r"[\w.-]+\.(svg|png|jpg)", source),
                    "Use an exact single picture filename for a stage")
            left = margin+available*i//len(stages)+gap*i
            sw = available*(i+1)//len(stages)-available*i//len(stages)
            rect(key+"_surface", left, top, sw, bh, panel)
            rect(key+"_rule", left+12, top+bar, sw-24, 1, line)
            badge = min(60, sw//4)
            label(key+"_step", f"{i+1:02}", left+6, top, badge, bar, min(20, bar//3), accent, "center")
            label(key+"_title", title, left+badge+12, top, sw-badge-22, bar, min(18, bar//3))
            add("picture", key, left+10, top+bar+8, sw-20, bh-2*bar-16,
                {"imageSource": source, "fitMode": "contain"}, 1)
            label(key+"_note", note, left+8, top+bh-bar, sw-16, bar, min(15, bar//3), sub, "center")
            if i:
                label(key+"_direction", "→", left-gap, top+(bh-bar)//2, gap, bar,
                      min(24, gap//2), accent, "center")
    if rows:
        row_h = (bh+margin)//len(rows)-margin
        require(row_h >= 170, "Split dense rows across pages")
        diameter = max(8, min(24, w//128*2, row_h//40*2))
        diameter = min(diameter, max(8, bw//100*2))
        for i, row in enumerate(rows):
            require(isinstance(row, dict) and set(row) <= {"nodes", "links", "outlet"} and
                    isinstance(row.get("nodes"), list) and 1 <= len(row["nodes"]) <= 12,
                    "Use 1..12 devices per row")
            equipment, runs = topology(row["nodes"], row.get("links", []), diameter, row.get("outlet"))
            for run in runs:
                run["id"] = f"r{i+1}_" + run["id"]
            routes.extend(runs)
            y = top+i*(row_h+margin)
            rect(f"lane_{i+1}", margin, y, bw, row_h, panel)
            baseline = y+row_h-min(58, row_h//6)
            rect(f"datum_{i+1}", 2*margin, baseline, bw-2*margin, 1, line)
            outlet = row.get("outlet")
            reserve = max(48, 3*diameter) if outlet else 0
            shapes = place(equipment, runs[:-1] if outlet else runs,
                           (2*margin, y+margin, bw-2*margin, baseline-y-2*margin-reserve))
            if outlet:
                tail = runs[-1]
                key, index = tail["from"]
                item = shapes[key]
                pattern = port_pattern(item["props"]["imageSource"])
                side, px, py = list(port_positions(item, pattern))[index]
                dx = VECTORS[side][0]
                turn = round(px)+dx*2*diameter
                cy = baseline-reserve//2-4
                span = min(190, bw//4)
                end = bw-span-16 if dx == 1 else 2*margin+span+16
                require(dx*(end-turn) >= 2*diameter, "Not enough room for outlet destination")
                tail.update(to=[end, cy], via=[[turn, round(py)],
                                               [turn, cy]])
                label(tail["id"]+"_to", outlet[1], end+8 if dx == 1 else end-8-span,
                      cy-20, span, 40, 14, accent, "left" if dx == 1 else "right")
            placed = list(shapes.items())
            start = margin
            for ix, (key, item) in enumerate(placed):
                widgets.append(item)
                mid = item["x"]+item["width"]//2
                stop = ((item["x"]+item["width"]+placed[ix+1][1]["x"])//2
                        if ix+1 < len(placed) else margin+bw)
                half = min((stop-start)//2-2, max(80, min(mid-start, stop-mid)-2))
                mid = max(start+half+2, min(stop-half-2, mid))
                start = stop
                label(key+"_caption", equipment[key][1], mid-half, baseline+1, 2*half,
                      y+row_h-baseline-1, min(16, row_h//16), sub, "center")
    if footer:
        y = h-footer
        rect("footer", 0, y, w, footer, panel)
        x = w-margin
        for index, (key, title) in reversed(list(enumerate(actions))):
            width = min(188, max(88, w//9 if w < 1000 else w//8))
            x -= width
            bg = "#006AB1" if not index else ("#1C3D56" if theme == "dark" else "#DFEEF8")
            require(len(text(title)) <= 6, "Shorten the action title")
            add("button", identifier(key), x, y+footer//5, width, footer*3//5,
                {"text": title, "backgroundColor": bg, "borderColor": bg, "borderRadius": 5,
                 "textStyle": {"size": min(16, width//max(8, len(title)*2)), "bold": True,
                               "color": "#FFFFFF" if not index else ink}})
            x -= 12
        if monitor is not None:
            require(isinstance(monitor, dict) and set(monitor) == {"feedback", "alarm", "on", "off", "fault", "unknown"},
                    "Supply feedback, alarm, on, off, fault, unknown")
            states = [text(monitor[k]) for k in ("on", "off", "fault", "unknown")]
            label("state_mark", "●", margin, y, 34, footer, 15, accent, "center")
            label("state_label", max(states, key=len), margin+44, y, x-margin-50, footer, min(18, footer//5))
            widgets[-1]["props"]["text"] = monitor["unknown"]
    ids = [item["id"].casefold() for item in widgets]
    require(len(set(ids)) == len(ids), "Duplicate device or reserved widget name")
    return dict(page=page, widgets=widgets, metrics=grids, routes=routes, levels=design.get("levels", {}))


def script_contract(design):
    """Return the small set of contracts the script author needs after composition."""
    review = {}
    if design.get("actions"):
        review["pairedLuaCallbacks"] = ["onClick"+key for key, _ in design["actions"]]
    if design.get("monitor"):
        monitor = design["monitor"]
        review["stateInputs"] = {"feedback": monitor["feedback"], "alarm": monitor["alarm"],
                                 "rule": "0=off, 1=on. Alarm 1 takes priority. Unknown is not standby."}
    if design.get("metrics"):
        review["counterCheck"] = "For cumulative values check range and address span. Never wrap related totals separately."
    return review


def status_script(monitor, resolve, theme):
    ink, fault_color = ("#F2F8FF", "#FFAD58") if theme == "dark" else ("#112E47", "#BD351B")
    def read(key):
        point = resolve(monitor[key], feedback=True)
        require(point["bitStart"] == -1, "Monitor requires scalar binary feedback")
        args = ",".join(json.dumps(point[k], ensure_ascii=False) for k in ("deviceId", "segment", "address", "type"))
        return f"binary(ui:read({args},1))"
    names = {k: json.dumps(monitor[k], ensure_ascii=False) for k in ("on", "off", "fault", "unknown")}
    return f"""do
  local function binary(v)
    if v == true or v == "true" then return 1 end
    if v == false or v == "false" then return 0 end
    return tonumber(v)
  end
  local run, alarm = {read("feedback")}, {read("alarm")}
  local message, color = {names['unknown']}, "#DA9026"
  if alarm == 1 then message, color = {names['fault']}, "#F96846"
  elseif alarm == 0 and run == 1 then message, color = {names['on']}, "#15BCEE"
  elseif alarm == 0 and run == 0 then message, color = {names['off']}, "#8196AB" end
  if _design_state ~= color then
    ui:set("state_label",message)
    local mark = ui:setProp("state_mark","textColor",color)
    local caption = ui:setProp("state_label","textColor",alarm == 1 and "{fault_color}" or "{ink}")
    if mark == 1 and caption == 1 then _design_state = color end
  end
end"""
