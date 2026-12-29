"""Coordinate-free input for fresh native HMI pages. No driver writes or network calls."""
from collections import defaultdict
from graphlib import TopologicalSorter, CycleError
import json
import re

from example_layout import port_pattern, port_positions
from page_compose import caption_units, identifier, require, VECTORS, METRIC_WIDTH, METRIC_HEIGHT, METRIC_GAP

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


def _metric_bands(items, cols, width, height, resolve):
    """Keep two contiguous groups of readings and lamps together when both fit."""
    if height < 180 or not cols < len(items) <= 10:
        return ()
    lamps = [resolve(ref, feedback=True)["type"] == "BOOL" for _, _, ref in items]
    splits = [i for i in range(1, len(items)) if lamps[i] != lamps[i-1]]
    if len(splits) != 1 or min(splits[0], len(items)-splits[0]) < 2:
        return ()
    groups = (items[:splits[0]], items[splits[0]:])
    for group in groups:
        card = (width+12)//len(group)-12
        if card < 180 or any(len(title)*14 > card-16 for _, title, _ in group):
            return ()
    return groups


def _instrument_panel(design, resolve, box, add, rect, label, palette):
    """Arrange direct readbacks by function without inventing nominal ranges."""
    x, y, w, h, gap = box
    panel, ink, sub, accent, line = palette
    scales = design.get("scales", {})
    station = design.get("station")
    require(isinstance(scales, dict), "Map numeric metric IDs to [minimum, maximum]")
    readings, lamps = [], []
    for key, title, ref in design["metrics"]:
        identifier(key)
        read = resolve(ref, feedback=True)
        require(read["bitStart"] == -1, "Use a direct scalar for metric cards")
        (lamps if read["type"] == "BOOL" else readings).append((key, title, read))
    require(set(scales) <= {m[0] for m in readings}, "Scales require numeric metric IDs")
    if station is not None:
        # Some drafts use the stages convention for a single station.
        if isinstance(station, list) and len(station) == 1 and isinstance(station[0], list):
            station = station[0]
        require(isinstance(station, list) and len(station) == 3 and stage_picture_filename(station[1]),
                "Use station [id, verified equipment filename, caption]")
        key, source, name = station
        pw = min(w*2//5, h)
        bar = min(68, h//7)
        rect(identifier(key)+"_surface", x, y, pw, h, panel)
        label(key+"_title", name, x+10, y+h-bar, pw-20, bar, min(22, bar//3), ink, "center")
        add("picture", key, x+gap, y+gap, pw-2*gap, h-bar-gap,
            {"imageSource": source, "fitMode": "contain"}, 1)
        x, w = x+pw+gap, w-pw-gap

    # A stack for measurements, a bank of compact signals, or a focused
    # comparison between the first value and the other numeric readings.
    groups = []
    if (scales and not station and lamps and readings and w//len(lamps) >= 310
            and h >= len(readings)*108+130):
        # Instrument rack: reserve the long axis for comparison, not for bulbs.
        band = min(134, h//5)
        groups.append((readings, x, y, w, h-band-gap))
        for i, lamp in enumerate(lamps):
            cell = (w+gap)//len(lamps)
            groups.append(([lamp], x+i*cell, y+h-band, cell-gap, band))
    elif station is not None and lamps and readings:
        split = h*len(readings)//(len(readings)+len(lamps))
        groups = [(readings, x, y, w, split-gap//2), (lamps, x, y+split+gap//2, w, h-split-gap//2)]
    elif lamps and readings:
        split = w*3//5 if len(readings) >= len(lamps) else w*2//5
        groups = [(readings, x, y, split, h), (lamps, x+split+gap, y, w-split-gap, h)]
    elif len(readings) >= 3 and not scales and not station:
        split = w*9//20
        groups = [(readings[:1], x, y, split, h), (readings[1:], x+split+gap, y, w-split-gap, h)]
    else:
        groups = [(readings or lamps, x, y, w, h)]
    for rows, left, top, width, height in groups:
        step = height//len(rows)
        require(step >= 76, "Reduce the number of instruments or enlarge the panel")
        for i, (key, title, read) in enumerate(rows):
            a = top+i*step
            rh = step-6
            pad = min(34, width//16)
            rect(key+"_panel", left, a, width, rh, panel)
            if read["type"] == "BOOL":
                d = min(76, rh*2//3)
                add("bit_lamp", key, left+pad, a+(rh-d)//2, d, d,
                    {"readDevice":read, "backgroundColor":panel, "borderColor":panel})
                label(key+"_caption", title, left+2*pad+d, a, width-3*pad-d, rh, min(24,rh//4))
                continue
            bar = min(22, rh//7) if key in scales else 0
            body = rh-2*bar
            if scales and width >= 960:
                label(key+"_caption", title, left+pad, a, width*3//10-pad, rh, min(24,rh//4), sub)
                dx, dy, dw, dh = left+width*3//10, a, width//4, rh
            elif body > 220 and width < 950:
                label(key+"_caption", title, left+pad, a, width-2*pad, body//3, 26, sub, "center")
                dx, dy, dw, dh = left+pad, a+body//3, width-2*pad, body*2//3
            else:
                label(key+"_caption", title, left+pad, a, width//2-pad, body, min(24,body//3), sub)
                dx, dy, dw, dh = left+width//2, a, width//2-pad, body
            add("lcd", key, dx, dy, dw, dh, {
                "readDevice": read, "displayStyle":"text", "value":"0",
                "backgroundColor":panel, "borderColor":panel,
                "textStyle":{"size":min(72,dh//2,dw//9), "color":accent, "backgroundColor":panel}})
            if bar:
                bounds = scales[key]
                require(isinstance(bounds, list) and len(bounds)==2 and all(type(n) is int for n in bounds)
                        and -2147483648 <= bounds[0] < bounds[1] <= 2147483647,
                        "Supply an increasing pair of integer scale limits for " + key)
                bx, by, bw = left+pad, a+body, width-2*pad
                if width >= 960:
                    bx, by = dx+dw+pad, a+(rh-bar)//2
                    bw = left+width-pad-bx
                    tick = min(26, (rh-bar)//2)
                    for suffix, limit, offset, align in (("_min",bounds[0],0,"left"),
                                                         ("_max",bounds[1],bw//2,"right")):
                        label(key+suffix, str(limit), bx+offset, by+bar, bw//2, tick,
                              min(15,tick//2), sub, align)
                add("pro_h", key+"_scale", bx, by, bw, bar, {
                    "minimum":bounds[0], "maximum":bounds[1], "value":bounds[0], "readDevice":read,
                    "vertical":False, "barHeight":bar, "showPercent":False, "borderColor":line,
                    "emptyFillColor":line, "fillColor":accent, "backgroundColor":panel})


def stage_picture_filename(source):
    return isinstance(source, str) and re.fullmatch(r"[\w.-]+\.(svg|png|jpg)", source) is not None


def build(spec, resolve, *, bottom=0, scene=None):
    require(set(spec) <= {"page", "design"}, "Use either design or explicit composition")
    design = spec["design"]
    require(isinstance(design, dict) and set(design) <= {
        "rows", "stages", "stageSignals", "metrics", "levels", "monitor", "actions", "theme", "section", "gauge", "dock",
        "share", "shareTotal", "units", "unitLayout", "timeline", "station", "scales", "canvas"},
        "Unknown design option")
    page = dict(spec["page"])
    w, h = page["pageWidth"], page["pageHeight"]
    require(type(w) is int and type(h) is int and w >= 800 and h >= 480, "Use a canvas of at least 800 x 480")
    require(type(bottom) is int and 0 <= bottom <= 68, "Invalid navigation reserve")
    h -= bottom
    rows, items = design.get("rows", []), design.get("metrics", [])
    stages = design.get("stages", [])
    signals = design.get("stageSignals", {})
    if "stageSignals" in design:
        require(isinstance(signals, dict) and signals and isinstance(stages, list) and
                set(signals) <= {identifier(row[0]) for row in stages if isinstance(row, list) and row},
                "Map stageSignals from existing stage IDs to BOOL feedback points")
    if scene is not None:
        require(not set(design) - {"metrics","actions","theme","section","dock"},
                "Use scene with metrics, actions, theme, section or dock")
    share = design.get("share", [])
    if "unitLayout" in design:
        require("units" in design and design["unitLayout"] in ("cards", "rows"),
                "Use unitLayout cards or rows with units")
    if "units" in design:
        require("metrics" in design and not set(design) - {"units","unitLayout","metrics","actions","section","theme"},
                "Use units with metrics, actions, theme, unitLayout and section only")
    if "timeline" in design:
        require("metrics" in design and not set(design) - {"timeline","metrics","actions","section","theme"},
                "Use timeline with metrics, actions, theme and section only")
    instruments = "station" in design or "scales" in design
    custom = "canvas" in design
    if custom:
        require(not set(design) - {"canvas","stages","stageSignals","metrics","scales","actions","section","theme"},
                "Use canvas with metrics, stages, stageSignals, scales, actions, theme or section only")
    elif instruments:
        require(items and not set(design) - {"station","scales","metrics","actions","section","theme","monitor"}
                and ("station" not in design or design["station"] is not None),
                "Use station or scales on a dedicated metrics page")
    summary = "shareTotal" in design
    if summary:
        require(share and isinstance(items, list) and len(items)==1 and
                identifier(design["shareTotal"]) == items[0][0], "shareTotal must name the single total metric")
    if "share" in design:
        require(isinstance(share, list) and 2 <= len(share) <= 5
                and not {"stages", "rows", "gauge", "levels", "dock"} & design.keys(),
                "Use share with 2..5 [category, point] pairs, optionally metrics, monitor and actions")
    require(isinstance(stages, list) and ("stages" not in design or
            ((1 if custom else 2) <= len(stages) <= 5 and "rows" not in design and "levels" not in design)),
            "Use 2..5 discrete stages, without rows or levels")
    require(isinstance(rows, list) and isinstance(items, list) and (rows or items or stages or share or scene),
            "Supply rows, stages, share or metrics")
    actions, monitor = design.get("actions", []), design.get("monitor")
    require(isinstance(actions, list) and len(actions) <= 6, "Use up to six primary actions")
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
        units = caption_units(title)
        size = min(size, int((width-6)/units))
        require(size >= 9, "Shorten caption or enlarge region: " + key)
        add("label", key, x, y, width, height, {"text": title, "textAlign": align,
            "textStyle": {"size": size, "color": color, "bold": True}})

    margin = min(30, w//64)
    head = min(86, max(58, h//11))
    footer = min(110, max(76, h//8)) if "units" not in design and (monitor is not None or actions) else 0
    rect("header", 0, 0, w, head, panel)
    rect("marker", margin, head//4, 5, head//2, accent)
    heading_x, heading_width = margin+20, w//2
    header_end = w-margin
    if "section" in design:
        # Reserve both labels before sharing unused header space with status lights.
        section_x = w//2+margin*2
        if design.get("unitLayout") == "rows":
            text_width = int(caption_units(design["section"])*(head//5))+7
            section_x = max(section_x, header_end-text_width)
        if design.get("unitLayout") == "rows" and section_x < heading_x+heading_width:
            if (section_x-heading_x-6) >= 9*caption_units(page["displayName"]):
                heading_width = section_x-heading_x
            elif header_end-heading_x-heading_width-6 >= 9*caption_units(design["section"]):
                section_x = heading_x+heading_width
        header_end = section_x-8
    label("page_heading", page["displayName"], heading_x, 0, heading_width, head, head//3)
    if "section" in design:
        label("section", design["section"], section_x, 0, w-margin-section_x, head, head//5, sub, "right")
    top = head+margin
    bw, bh = w-2*margin, h-top-margin-footer
    dock = design.get("dock", "side" if w/h >= 1.7 or "gauge" in design or scene else "top")
    if ("dock" not in design and len(stages) >= 3 and "gauge" not in design
            and 1 <= len(items) <= min(8, (bw+METRIC_GAP)//(METRIC_WIDTH+METRIC_GAP))
            and bh >= 400 and bw//len(stages) < bh):
        dock = "top"
    require(dock in ("side", "top"), "Choose side or top")
    if custom:
        from business_canvas import compose_canvas
        compose_canvas(design, resolve, (margin,top,bw,bh+footer), add, rect, label,
                       (page["backgroundColor"],ink,sub,accent,line))
        keys = [item["id"].casefold() for item in widgets]
        require(len(set(keys)) == len(keys), "Duplicate device or reserved widget name")
        return dict(page=page, widgets=widgets, metrics=[], routes=[], levels={})
    if "units" in design:
        from unit_panels import panels
        panels(design, resolve, (margin, top, bw, bh, margin), add, rect, label,
               (panel, ink, sub, accent, line), (heading_x+heading_width+8, header_end, head))
    elif "timeline" in design:
        from timeline_panel import timeline
        rest = timeline(design, resolve, (margin, top, bw, bh, margin), add, rect, label,
                        (panel, ink, sub, accent, line))
        if rest:
            grids.append(dict(box=rest[0], columns=len(rest[1]), theme=theme, items=rest[1]))
    elif share:
        if items and not summary:
            mh = min(130, max(76, h//7))
            grids.append(dict(box=[margin, top, bw, mh], columns=len(items), theme=theme, items=items))
            top, bh = top+mh+margin, bh-mh-margin
        split = int(bw*.54)
        x, side = margin*2+split, bw-split-margin
        header = max(100, min(bh//3, 190)) if summary else bh//(len(share)+1)
        row_h = (bh-header)//len(share)
        require(row_h >= 44 and bh >= 210, "Enlarge share chart or reduce the number of categories")
        names, sources = set(), set()
        for index, (caption, ref) in enumerate(share):
            read = resolve(ref)
            point = (read["deviceId"], read["segment"], read["address"])
            require(text(caption) not in names and point not in sources, "Duplicate share category or point")
            names.add(caption)
            sources.add(point)
            y = top+header+row_h*index
            rect("share_row"+str(index), x, y+2, side, row_h-4, panel)
            block = min(94,row_h) if summary else row_h
            ty = y+(row_h-block)//2
            text_h = block-18 if summary else block
            label("share_name"+str(index), caption, x+12, ty, side*2//5-14, text_h, min(18,row_h//5))
            label("share_data"+str(index), "—", x+side*2//5, ty, side*3//5-12, text_h,
                  min(18,side//29,row_h//5), accent, "right")
            if summary:
                # The TN BCG pie uses series order, including the last three sectors.
                colors = ("#5B9BD5","#ED7D31","#70AD47","#A5A5A5","#FFC000") if theme=="dark" else (
                    "#0072C6","#FF8057","#3CB371","#A300C0","#A5A5A5")
                color = colors[index]
                add("pro_h", "share_bar"+str(index), x+4, ty+text_h, side-8, 14, {
                    "minimum":0,"maximum":1000,"value":0,"showPercent":False,"vertical":False,
                    "emptyFillColor":line,"borderColor":line,"fillColor":color})
        if summary:
            key, caption, ref = items[0]
            bound = resolve(ref)
            require((bound["deviceId"],bound["segment"],bound["address"]) not in sources,
                    "Bind shareTotal to an independent sum point")
            rect("share_summary", x, top, side, header-2, panel)
            ch = header//3
            label(key+"_caption", caption, x+12, top, side//2-12, ch, min(17,ch//2), sub)
            label("share_total", "—", x+side//2, top, side//2-12, ch, min(14,side//22), sub, "right")
            add("lcd", identifier(key), x+10, top+ch, side-20, header-ch-6, {
                "value":"0", "displayStyle":"text", "readDevice":bound, "backgroundColor":panel,
                "borderColor":panel,"textStyle":{"size":min(44,header//3,side//10),"color":ink,"backgroundColor":panel}})
        else:
            label("share_total", "—", x+10, top, side-20, header, min(26,side//20,header//4))
        add("pie-chart", "share_chart", margin, top, split, bh, {
            "themeStyle":22 if theme == "dark" else 25, "alwaysDrawPlotArea":True,
            "backgroundColor":"transparent", "fill":{"mode":"none"}, "antialiasing":True,
            "legend":{"enabled":False}, "fillGradientType":"none", "label.visible":False,
            "border":{"enabled":False, "width":1, "color":canvas},
            "textStyle":{"color":ink}, "value":[]})
        # Place readable editable captions on sufficiently wide sectors. Small slices
        # always keep the exact name/value in the adjacent breakdown.
        for index in range(len(share)):
            add("label", "share_slice"+str(index), margin+(split-104)//2, top+bh//2-20, 104, 40,
                {"text":"", "textAlign":"center", "backgroundColor":"transparent", "borderColor":"transparent",
                 "textStyle":{"color":"#FFFFFF" if theme=="light" and index==0 else "#061322",
                              "size":14, "bold":True, "unit":"px"}}, 3)
    elif instruments or (bottom and not rows and not stages and not scene
                         and set(design) <= {"metrics","actions","theme","section","monitor"}
                         and bw >= 970 and 2 <= len(items) <= 6 and bh >= 90*len(items)
                         and all(isinstance(title, str) and title.isprintable() and len(title) <= 15
                                 for _, title, _ in items)):
        _instrument_panel(design, resolve, (margin, top, bw, bh, margin), add, rect, label,
                          (panel, ink, sub, accent, line))
    elif not rows and not stages and not scene:
        require("gauge" not in design, "Use a gauge beside an equipment row")
        cols = min(len(items), max(1, round((len(items)*bw/(2*bh))**.5)))
        if bottom and len(items) == 3 and bw >= 3*200+24:
            cols = 3
        bands = _metric_bands(items, cols, bw, bh, resolve) if bottom else ()
        if bands:
            first = (bh-12)//2
            for group, y, height in zip(bands, (top, top+first+12), (first, bh-first-12)):
                grids.append(dict(box=[margin, y, bw, height], columns=len(group), theme=theme, items=group))
        else:
            grids.append(dict(box=[margin, top, bw, bh], columns=cols, theme=theme, items=items))
    elif dock == "side" and (items or "gauge" in design):
        cols = 2 if len(items) >= 2 and bh < 130+84*len(items) and "gauge" in design else 1
        # Navigation and actions reduce usable height. Keep all requested
        # readings when a single column no longer fits alongside the subject.
        if (stages or scene) and "gauge" not in design and items:
            capacity = max(1, (bh+METRIC_GAP)//(METRIC_HEIGHT+METRIC_GAP))
            cols = (len(items)+capacity-1)//capacity
        mw = max(294 if cols == 2 else 194, w//5)
        if cols > 2:
            mw = max(mw, cols*(METRIC_WIDTH+METRIC_GAP)-METRIC_GAP)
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
        cols = len(items)
        capacity = max(1, (bw+METRIC_GAP)//(METRIC_WIDTH+METRIC_GAP))
        if (stages or scene) and cols > capacity:
            bands = (cols+capacity-1)//capacity
            cols = (len(items)+bands-1)//bands
            mh = max(mh, bands*(METRIC_HEIGHT+METRIC_GAP)-METRIC_GAP)
        grids.append(dict(box=[margin, top, bw, mh], columns=cols, theme=theme, items=items))
        top, bh = top+mh+margin, bh-mh-margin
    if scene:
        require(bw >= 380 and bh >= 190, "Increase the scene area")
        add("scene3d", "scene3d1", margin, top, bw, bh, {"scene3d":scene, "backgroundColor":canvas}, 1)
    if stages:
        from picture_lookup import equipment_family
        families = {equipment_family(s[1]) for s in stages
                    if isinstance(s, list) and len(s)==4 and stage_picture_filename(s[1])}
        # One continuous lane, in process order. Arrows denote sequence, never live flow.
        gap = max(32, min(48, bw//32))
        available = bw-gap*(len(stages)-1)
        require(available//len(stages) >= 150 and bh >= 190,
                "Show fewer principal stages or use a separate detail page")
        bar = min(68, max(40, bh//7))
        for i, stage in enumerate(stages):
            require(isinstance(stage, list) and len(stage) == 4,
                    "Use [id, single gallery filename, stage title, caption] per step")
            key, source, title, note = stage
            identifier(key)
            require(stage_picture_filename(source),
                    'For each stage use a verified single picture filename or {"subject":"exact equipment name"} '
                    'in project_builder. Do not use null.')
            left = margin+available*i//len(stages)+gap*i
            sw = available*(i+1)//len(stages)-available*i//len(stages)
            rect(key+"_surface", left, top, sw, bh, panel)
            rect(key+"_rule", left+12, top+bar, sw-24, 1, line)
            badge = min(60, sw//4)
            label(key+"_step", f"{i+1:02}", left+6, top, badge, bar, min(20, bar//3), accent, "center")
            label(key+"_title", title, left+badge+12, top, sw-badge-22, bar, min(18, bar//3))
            if len(families) > 1:
                rect(key+"_mount", left+6, top+bar+3, sw-12, bh-2*bar-6,
                     "#D9E6EF" if theme == "dark" else "#EAF1F6")
            add("picture", key, left+10, top+bar+8, sw-20, bh-2*bar-16,
                {"imageSource": source, "fitMode": "contain"}, 1)
            inset = 0
            if key in signals:
                read = resolve(signals[key], feedback=True)
                require(read["type"] == "BOOL", key + ": stageSignals needs BOOL feedback")
                size = min(40, bar-12, sw//5)
                add("bit_lamp", key+"_lamp", left+8, top+bh-bar+(bar-size)//2, size, size,
                    {"readDevice":read, "backgroundColor":panel, "borderColor":panel})
                inset = size+6
            label(key+"_note", note, left+8+inset, top+bh-bar, sw-16-inset, bar, min(15, bar//3),
                  ink if inset else sub, "left" if inset else "center")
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
        spread = bottom and monitor is None and len(actions) >= 2
        if spread:
            button_width = min(188, (w-2*margin+12)//len(actions)-12)
            x = (w+(button_width+12)*len(actions)-12)//2
        for index, (key, title) in reversed(list(enumerate(actions))):
            width = button_width if spread else min(188, max(88, w//9 if w < 1000 else w//8))
            units = sum(1.6 if ord(c) > 127 else 1.0 for c in text(title))
            if len(actions) > 4:
                reserve = 260 if monitor else 0
                width = min(width, (w-2*margin-reserve)//len(actions)-12)
                require(width >= max(76, units*10+12),
                        "Shorten action labels or move secondary actions to a separate page")
            x -= width
            bg = "#006AB1" if not index else ("#1C3D56" if theme == "dark" else "#DFEEF8")
            size = min(16, width//max(8, len(title)*2))
            if len(title) > 6 or len(actions) > 4:
                size = min(16, int((width-12)/units))
                require(size >= 10, "Shorten the action title")
            add("button", identifier(key), x, y+footer//5, width, footer*3//5,
                {"text": title, "backgroundColor": bg, "borderColor": bg, "borderRadius": 5,
                 "textStyle": {"size": size, "bold": True,
                               "color": "#FFFFFF" if not index else ink}})
            x -= 12
        if monitor is not None:
            required = {"feedback", "alarm", "on", "off", "fault", "unknown"}
            require(isinstance(monitor, dict) and set(monitor) in (required, required | {"ack", "acknowledged"}),
                    "Supply feedback, alarm, on, off, fault, unknown and optionally both ack and acknowledged")
            states = [text(monitor[k]) for k in ("on", "off", "fault", "unknown")]
            if "ack" in monitor:
                states.append(text(monitor["acknowledged"]))
            label("state_mark", "●", margin, y, 34, footer, 15, accent, "center")
            label("state_label", max(states, key=len), margin+44, y, x-margin-50, footer, min(18, footer//5))
            widgets[-1]["props"]["text"] = monitor["unknown"]
    ids = [item["id"].casefold() for item in widgets]
    require(len(set(ids)) == len(ids), "Duplicate device or reserved widget name")
    return dict(page=page, widgets=widgets, metrics=grids, routes=routes, levels=design.get("levels", {}))


def batch_action_colors(widgets, rules, light):
    """Style verified stop assignments in generated local training panels only."""
    for widget in widgets:
        rule = rules.get(widget["id"])
        if widget["type"] != "button" or not isinstance(rule, dict) or rule.get("active") is not False:
            continue
        if rule.get("locked") is True:
            bg, edge, ink = ("#B42334", "#90192A", "#FFFFFF") if light else ("#AD2637", "#FF7882", "#FFFFFF")
        else:
            bg, edge, ink = ("#FFF1D4", "#AD690E", "#703C00") if light else ("#48341F", "#DE9A43", "#FFCF83")
        props = widget["props"]
        props.update(backgroundColor=bg, borderColor=edge)
        props["textStyle"]["color"] = ink


def script_contract(design):
    """Return the small set of contracts the script author needs after composition."""
    review = {}
    if design.get("actions"):
        review["pairedLuaCallbacks"] = ["onClick"+key for key, _ in design["actions"]]
    if design.get("monitor"):
        monitor = design["monitor"]
        review["stateInputs"] = {"feedback": monitor["feedback"], "alarm": monitor["alarm"],
                                 "rule": "0=off, 1=on. Alarm 1 takes priority. Unknown is not standby."}
        if "ack" in monitor:
            review["stateInputs"]["ack"] = monitor["ack"]
    if design.get("metrics"):
        review["counterCheck"] = "For cumulative values check range and address span. Never wrap related totals separately."
    return review


_SAMPLE_LUA = """local function rawRead(...) return ui:read(...) end
  local function sample(...)
    local ok, value = pcall(rawRead, ...)
    if ok then return value end
    return nil
  end"""


def share_script(items, resolve, chart, total_ref=None, *, cycle_lcds=(), local_timer=False):
    """Keep chart and labels on the same read sample. Missing data never becomes a zero slice."""
    from hmi_tasks import lua_literal
    reads, prefixes, captions = [], [], []
    refresh, sampled = [], {}
    def sample_key(point):
        return tuple(point[k] for k in ("deviceId","segment","address","type"))

    for caption, ref in items:
        point = resolve(ref)
        args = ",".join(lua_literal(point[k]) for k in ("deviceId","segment","address","type"))
        reads.append("tonumber(sample(" + args + ",1))")
        sampled[sample_key(point)] = f"values[{len(reads)}]"
        prefixes.append(lua_literal('{"x":'+json.dumps(caption,ensure_ascii=False)+',"y":'))
        captions.append(lua_literal(caption if len(caption) <= 6 else ""))
    cx, cy = chart["x"] + chart["width"]//2, chart["y"] + chart["height"]//2
    radius = min(chart["width"], chart["height"]) * .45
    # Reuse one existing sector caption while there is no drawable series.
    # Restore its original palette on recovery, including small first slices.
    palette = chart.get("props", {})
    normal = "#FFFFFF" if palette.get("themeStyle") == 25 else "#061322"
    empty = palette.get("textStyle", {}).get("color", "#DCEBFA")
    check, bars = "", ""
    status = 'total == 0 and "暂无样本" or ok and "合计   "..tostring(total) or "图表更新失败"'
    if total_ref is not None:
        bound = resolve(total_ref)
        sampled[sample_key(bound)] = "measured"
        args = ",".join(lua_literal(bound[k]) for k in ("deviceId","segment","address","type"))
        tolerance = "0"
        if any(resolve(ref)["type"].startswith("REAL") for ref in [total_ref, *(r for _, r in items)]):
            tolerance = "math.abs(total)*0.000001"
        check = "local measured = tonumber(sample(" + args + """,1))
  local available = measured and measured>=0 and measured<math.huge
  local matched = available and math.abs(total-measured)<=""" + tolerance + """
  local note = not available and "总量不可用" or not matched and "分项与总量不符"
               or total==0 and "暂无样本" or "分项占比"
  """
        status = '(ok or total==0) and note or "图表更新失败"'
        bars = """local bar = "share_bar"..(i-1)
      if valid and total>0 then
        -- QProgressBar accepts integers only. Keep the displayed tenth of a percent.
        local tenths = math.floor(tonumber(string.format("%.1f",values[i]/total*100))*10+0.5)
        ui:set(bar,tenths)
        ui:show(bar)
      else ui:hide(bar) end
      """
    # A custom local timer may update derived readings on different addresses
    # before the ordinary LCD poll. Sample each once, only when the chart changes.
    for key, binding in cycle_lcds:
        if binding.get("bitStart", -1) != -1 or binding.get("length", 1) != 1:
            continue
        point = sample_key(binding)
        if point[0] != "0" or point[3] not in ("INT16","UINT16","INT32","UINT32","REAL32","REAL64"):
            continue
        value = sampled.get(point)
        if not local_timer and (not value or point[3].startswith("REAL")):
            continue
        if not value:
            value = "reading" + str(len(sampled))
            args = ",".join(map(lua_literal, point))
            refresh.append(f"local {value} = tonumber(sample({args},1))")
            sampled[point] = value
        ident = lua_literal(key)
        source = json.dumps(binding, sort_keys=True, separators=(",",":"))
        refresh.append(f"if {value} and math.abs({value}) < math.huge and "
                       f"ui:getProp({ident},'readDevice')=={lua_literal(source)} then "
                       f"ui:set({ident},tostring({value})) end")
    sync = "if valid then\n      " + "\n      ".join(refresh) + "\n    end\n    " if refresh else ""
    return """do
  """ + _SAMPLE_LUA + """
  local values = {""" + ", ".join(reads) + """}
  local prefixes = {""" + ", ".join(prefixes) + """}
  local captions = {""" + ", ".join(captions) + """}
  local cx,cy,r = """ + f"{cx},{cy},{radius:.1f}" + """
  local total, rows, valid = 0, {}, true
  for i=1,#prefixes do
    local v = values[i]
    if not v or v < 0 or v ~= v or v >= math.huge then valid = false; break end
    total = total + v
    if total >= math.huge then valid = false; break end
    rows[i] = prefixes[i] .. tostring(v) .. "}"
  end
  local data = valid and "[" .. table.concat(rows,",") .. "]" or ""
  """ + check + """local changed = data ~= _design_share
  if changed then
    """ + sync + """local ok = false
    if valid and total > 0 then
      local chart = CLuaChartUtil()
      ok = chart:setWnd("", "share_chart") and chart:setOption("value",data)
      if ok then ui:show("share_chart"); chart:redraw() end
    end
    if not ok then
      ui:hide("share_chart")
    elseif _design_empty then
      ui:setProp("share_slice0","width,height","104,40",true)
      ui:setProp("share_slice0","f_size","14",true)
      ui:setProp("share_slice0","textColor",""" + lua_literal(normal) + """)
      _design_empty = nil
    end
    ui:set("share_total", not valid and "数据不可用" or """ + status + """)
    local before = 0
    for i=1,#prefixes do
      local value = valid and tostring(values[i]) or "—"
      if valid and total > 0 then value = value .. string.format("    %.1f%%",values[i]/total*100) end
      ui:set("share_data"..(i-1),value)
      """ + bars + """local id = "share_slice"..(i-1)
      local part = ok and values[i]/total or 0
      if i == 1 and not ok then
        local hint = not valid and "分项读数无效" or total == 0 and "分项合计为零" or "图表更新失败"
        if hint ~= _design_empty or _design_share == nil then
          ui:setProp(id,"width,height","200,84",true)
          ui:setProp(id,"x,y",(cx-100)..","..(cy-42),true)
          ui:setProp(id,"f_size","22",true)
          ui:setProp(id,"textColor",""" + lua_literal(empty) + """)
          ui:set(id,hint.."\\n"..(not valid and "等待数据恢复" or total == 0 and "暂无占比" or "正在重试"))
          ui:show(id)
          _design_empty = hint
        end
      elseif r >= 100 and part >= 0.105 and 0.59*r*math.sin(math.pi*math.min(0.5,part)) >= 38 then
        local a = 2*math.pi*(before+part/2)
        local x = math.floor(cx+0.59*r*math.sin(a)-52+0.5)
        local y = math.floor(cy-0.59*r*math.cos(a)-20+0.5)
        ui:setProp(id,"x,y",x..","..y,true)
        local title = captions[i] ~= "" and captions[i].."\\n" or ""
        ui:set(id,title..string.format("%.1f%%",100*part))
        ui:show(id)
      else
        ui:hide(id)
      end
      before = before+part
    end
    if ok or not valid or total == 0 then _design_share = data else _design_share = nil end
  end
""" + ("""  if valid and not changed and note~=_design_note then ui:set("share_total",note) end
  _design_note = note
""" if total_ref is not None else "") + """end"""


def status_script(monitor, resolve, theme):
    ink, fault_color = ("#F2F8FF", "#FFAD58") if theme == "dark" else ("#112E47", "#BD351B")
    def read(key):
        point = resolve(monitor[key], feedback=True)
        require(point["bitStart"] == -1, "Monitor requires scalar binary feedback")
        args = ",".join(json.dumps(point[k], ensure_ascii=False) for k in ("deviceId", "segment", "address", "type"))
        return f"binary(sample({args},1))"
    names = {k: json.dumps(monitor[k], ensure_ascii=False) for k in ("on", "off", "fault", "unknown")}
    acknowledged = ""
    if "ack" in monitor:
        caption = json.dumps(monitor["acknowledged"], ensure_ascii=False)
        acknowledged = f'\n    if {read("ack")} == 1 then message = {caption} end'
    return f"""do
  {_SAMPLE_LUA}
  local function binary(v)
    if v == true or v == "true" then return 1 end
    if v == false or v == "false" then return 0 end
    return tonumber(v)
  end
  local run, alarm = {read("feedback")}, {read("alarm")}
  local message, color = {names['unknown']}, "#DA9026"
  if alarm == 1 then message, color = {names['fault']}, "#F96846"{acknowledged}
  elseif alarm == 0 and run == 1 then message, color = {names['on']}, "#15BCEE"
  elseif alarm == 0 and run == 0 then message, color = {names['off']}, "#8196AB" end
  if _design_state ~= color or _design_caption ~= message then
    ui:set("state_label",message)
    local mark = ui:setProp("state_mark","textColor",color)
    local caption = ui:setProp("state_label","textColor",alarm == 1 and "{fault_color}" or "{ink}")
    if mark == 1 and caption == 1 then _design_state, _design_caption = color, message end
  end
end"""
