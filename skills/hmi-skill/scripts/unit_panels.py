"""Compose parallel equipment, without inferring relationships from names or array order."""
import math
import re
from page_compose import caption_units, identifier, require


def panels(design, resolve, bounds, add, rect, label, palette, header=(0, 0, 0)):
    panel, ink, sub, accent, line = palette
    light = design.get("theme") == "light"
    inset = "#EFF5FA" if light else "#0B1E30"
    secondary = "#D4E7F5" if light else "#23435B"
    left, top, width, height, gap = bounds
    units = design["units"]
    require(isinstance(units, list) and 2 <= len(units) <= 4, "Use 2..4 parallel units")
    metrics, actions = {}, {}
    for key, title, ref in design["metrics"]:
        read = resolve(ref, feedback=True)
        if read["type"] != "BOOL":
            read = resolve(ref)
        require(read["bitStart"] == -1, "Use direct scalar feedback in units")
        metrics[identifier(key)] = (title, read)
    for key, title in design.get("actions", []):
        actions[identifier(key)] = title
    require(len(metrics) == len(design["metrics"]) and len(actions) == len(design.get("actions", []))
            and not metrics.keys() & actions.keys(), "Use unique metric and action IDs")
    groups, companions = [], {}
    for row in units:
        require(isinstance(row, list) and (len(row) == 5 or
                len(row) == 6 and design.get("unitLayout") == "rows"),
                "Use [title, picture or null, numeric ID, status ID, action IDs] per unit, "
                "optionally followed by a second numeric ID in rows")
        title, source, value, lamp, keys = row[:5]
        require(source is None or isinstance(source, str) and re.fullmatch(r"[\w.-]+\.(svg|png|jpg)", source),
                "Supply a verified single gallery filename or null")
        if value is None:
            require(source is None and isinstance(keys, list) and len(keys)==2,
                    "For a status-only panel use no picture and two action IDs")
        require((value is None or identifier(value) in metrics and metrics[value][1]["type"] != "BOOL") and
                identifier(lamp) in metrics and metrics[lamp][1]["type"] == "BOOL",
                "Use one unused numeric and one unused BOOL metric ID per unit")
        require(isinstance(keys, list) and len(keys) <= 2, "Use up to two action IDs per unit")
        buttons = []
        for key in keys:
            require(identifier(key) in actions, "Unknown or reused unit action: "+key)
            buttons.append((key, actions.pop(key)))
        meter = (value, *metrics.pop(value)) if value is not None else None
        groups.append((title, source, meter, (lamp, *metrics.pop(lamp)), buttons))
        if len(row) == 6:
            require(meter is not None, "Secondary reading needs a primary value")
            companions[lamp] = identifier(row[5])

    require(len(set(companions.values())) == len(companions)
            and all(key in metrics and metrics[key][1]["type"] != "BOOL" for key in companions.values()),
            "Use a distinct unused numeric ID for each secondary reading")

    def button_width(caption):
        require(isinstance(caption, str) and caption.strip() and caption.isprintable(), "Invalid action title")
        return sum(1.6 if ord(c)>127 else 1 for c in caption)

    def button(key, caption, x, y, w, h, primary=False):
        size = min(16, h//3, int((w-12)/button_width(caption)))
        require(w >= 76 and h >= 36 and size >= 10, "Shorten unit button or enlarge panel: "+key)
        bg = "#006AB1" if primary else secondary
        add("button", key, x, y, w, h, {"text":caption, "backgroundColor":bg, "borderColor":bg,
            "borderRadius":5, "textStyle":{"size":size, "bold":True, "color":"#FFFFFF" if primary else ink}})

    def reading(key, caption, read, x, y, w, h, bg):
        require((w >= 112 and h >= 44 if read["type"] == "BOOL" else w >= 140 and h >= 62),
                "Enlarge unit reading: "+key)
        if read["type"] == "BOOL":
            size = min(56, h-12, w//4)
            offset = 4 if w < 140 else 8
            add("bit_lamp", key, x+offset, y+(h-size)//2, size, size,
                {"readDevice":read, "backgroundColor":bg, "borderColor":bg})
            label(key+"_caption", caption, x+size+offset+6, y, w-size-2*offset-6, h, 15, ink)
        else:
            ch = min(48, h*2//5)
            label(key+"_caption", caption, x+4, y, w-8, ch, min(15,ch//2), sub, "center")
            add("lcd", key, x+4, y+ch, w-8, h-ch, {"value":"0", "displayStyle":"text",
                "readDevice":read, "backgroundColor":bg, "borderColor":bg,
                "textStyle":{"color":accent, "backgroundColor":bg, "size":min(40,(h-ch)//2,w//10)}})

    # Use only space left between header labels for shared lights. Decide
    # before placing any controls, so the original side panel remains a fallback.
    shared = [key for key in metrics if key not in companions.values()]
    start, end, head = header
    cell = min(252, (end-start)//max(1, len(shared)))
    inline = (len(companions) == len(groups) and not actions
              and len(shared) <= 3 and (not shared or cell >= 140 and head >= 52)
              and all(metrics[k][1]["type"] == "BOOL" and
                      caption_units(metrics[k][0])*10 <= cell-72 for k in shared))
    if inline:
        h = (height+gap)//len(groups)-gap
        pad = min(18, h//10)
        inner = h-2*pad
        bw = min(210, width//6)
        # Leave two 140 px LCDs and a name/lamp column even on small HMIs.
        pictured = any(g[1] for g in groups)
        image = min(width*3//10, 2*inner, width-5*pad-bw-420) if pictured else 0
        slot = image+pad if image else 0
        free = width-4*pad-slot-bw
        name = free//3
        meter = (free-name)//2
        inline = (inner >= 82 and meter >= 140 and name >= 140 and (not pictured or image >= 78)
                  and all(caption_units(title)*12 <= name-6
                          and caption_units(lamp[1])*10 <= name-64
                          and caption_units(value[1])*11 <= meter-14
                          and caption_units(metrics[companions[lamp[0]]][0])*11 <= meter-14
                          and all(button_width(text)*10 <= bw-12 for _, text in buttons)
                          for title, _, value, lamp, buttons in groups))
    if inline:
        if shared:
            start = end-cell*len(shared)
            rect("unit_summary", start, 0, cell*len(shared), head, panel)
            for j, key in enumerate(shared):
                x = start+j*cell
                if j:
                    rect(key+"_rule", x, head//4, 1, head//2, line)
                reading(key, *metrics[key], x+8, (head-48)//2, cell-8, 48, panel)
        for i, (title, source, value, lamp, buttons) in enumerate(groups):
            key = "unit_"+str(i)
            y = top+i*(h+gap)
            x = left+pad+slot
            rect(key+"_panel", left, y, width, h, panel)
            rect(key+"_rule", left, y+pad, 4, inner, accent)
            if source:
                add("picture", key+"_image", left+pad, y+pad, image, inner,
                    {"imageSource":source, "fitMode":"contain"}, 1)
            mid = y+h//2
            lh = min(56, inner//2+3)
            th = min(48, inner-lh)
            name_y = mid-min(54, inner//2)
            label(key+"_name", title, x, name_y, name, th, min(24, th//2))
            reading(*lamp, x, name_y+th+min(6, (inner-lh-th)//2), name, lh, panel)
            mx = x+name+pad
            mh = min(156, inner)
            my = y+(h-mh)//2
            rect(key+"_meter", mx, my, 2*meter, mh, inset)
            aux = companions[lamp[0]]
            # Reuse the existing summary divider ID. The first reading
            # never had a divider, so do not claim a new ID for it.
            if aux != next(iter(metrics)):
                rect(aux+"_rule", mx+meter, my+mh//6, 1, mh*2//3, line)
            reading(*value, mx, my, meter, mh, inset)
            reading(aux, *metrics[aux], mx+meter, my, meter, mh, inset)
            bh = min(66, (inner-10)//2)
            by = mid-((bh+10)*len(buttons)-10)//2
            for j, (action, caption) in enumerate(buttons):
                button(action, caption, left+width-pad-bw, by+j*(bh+10), bw, bh, j==0)
        return

    if metrics or actions:
        side = max(200, width//4)
        width -= side+gap
        x = left+width+gap
        rect("unit_summary", x, top, side, height, panel)
        require(len(actions) <= 3, "Use at most three shared commands")
        bh = min(58, max(38, height//9))
        free = height-24-(bh+10)*len(actions)
        require(free >= 0, "Enlarge summary area")
        capacity = min(6, free//66)  # Each reading needs 62 px plus 4 px spacing.
        require(len(metrics) <= capacity, f"Summary fits {capacity} readings. Enlarge page or move "
                "additional readings to a separate page. Keep required feedback.")
        step = free//max(1,len(metrics))
        for i, (key, (caption, read)) in enumerate(metrics.items()):
            y = top+12+i*step
            if i:
                rect(key+"_rule", x+14, y, side-28, 1, line)
            reading(key, caption, read, x+8, y+2, side-16, step-4, panel)
        for i, (key, caption) in enumerate(actions.items()):
            button(key, caption, x+12, top+free+22+i*(bh+10), side-24, bh)

    if design.get("unitLayout") == "rows":
        # Keep names, feedback, meters and actions aligned across equipment.
        # Use the same native controls and IDs as the column layout.
        h = (height+gap)//len(groups)-gap
        pad = min(18, h//10)
        inner = h-2*pad
        image = min(inner, width//6) if any(g[1] for g in groups) else 0
        slot = image+pad if image else 0
        count = max(len(g[4]) for g in groups)
        bw = min(160, max(76, (width-slot)//6))
        controls = (bw+10)*count
        free = width-slot-controls-2*pad
        meter = free//2 if any(g[2] for g in groups) else 0
        name = free-meter-pad
        require(inner >= 82 and name >= 140 and (not meter or meter >= 140)
                and (not image or image >= 78), "Enlarge unit rows or use fewer units")
        for i, (title, source, value, lamp, buttons) in enumerate(groups):
            key = "unit_"+str(i)
            y = top+i*(h+gap)
            x = left+pad+slot
            rect(key+"_panel", left, y, width, h, panel)
            rect(key+"_rule", left, y+pad, 4, inner, accent)
            if source:
                add("picture", key+"_image", left+pad, y+(h-image)//2, image, image,
                    {"imageSource":source, "fitMode":"contain"}, 1)
            th = min(inner-44, inner*2//5)
            label(key+"_name", title, x, y+pad, name, th, min(24,th//2))
            reading(*lamp, x, y+pad+th, name, inner-th, panel)
            if value:
                mx = x+name+pad
                rect(key+"_meter", mx, y+pad, meter, inner, inset)
                reading(*value, mx, y+pad, meter, inner, inset)
            bh = min(62, inner*2//3)
            for j, (action, caption) in enumerate(buttons):
                bx = left+width-pad-(len(buttons)-j)*(bw+10)+10
                button(action, caption, bx, y+(h-bh)//2, bw, bh, j==0)
        return

    cols = len(units) if len(units) < 4 else 2
    w = (width+gap)//cols-gap
    h = (height+gap)//(len(units)//cols)-gap
    require(w >= 238, "Use fewer units per row or a wider page")
    pad = min(18,w//20)
    head = min(78,max(62,h//8))
    # Align headers on a row of numeric panels. Prefer smaller lamps over
    # shrinking a single equipment title. Keep individual fitting as fallback.
    common = None
    if all(group[2] is not None for group in groups):
        names = max(caption_units(g[0]) for g in groups)
        captions = max(caption_units(g[3][1]) for g in groups)
        lamp_width = max(112, w*2//5)
        if lamp_width < math.ceil(12*captions)+min(56, head-12)+28:
            lamp_width = max(112, math.ceil(12*captions)+32+28)
            size = min(22, head//3, int((w-pad-lamp_width-6)/names))
            if size >= 12:
                common = lamp_width, size
    for i, (title, source, value, lamp, buttons) in enumerate(groups):
        x, y = left+i%cols*(w+gap), top+i//cols*(h+gap)
        key = "unit_"+str(i)
        rect(key+"_panel", x, y, w, h, panel)
        rect(key+"_rule", x+pad, y+head, w-2*pad, 1, line)
        if value is None:
            rect(key+"_stripe", x, y, 5, head, accent)
            label(key+"_name", title, x+pad, y, w-2*pad, head, min(24,head//3))
        elif common:
            status, size = common
            label(key+"_name", title, x+pad, y, w-pad-status, head, size)
            reading(*lamp, x+w-status, y+(head-44)//2, status, 44, panel)
        else:
            status = max(112,w*2//5)
            # Keep the old split when both labels fit. Otherwise share the
            # remaining header width before asking for shorter captions.
            space = w-pad
            minimum = max(112, math.ceil(9*caption_units(lamp[1]))+min(56,head-12)+28)
            maximum = space-6-math.ceil(9*caption_units(title))
            if minimum <= maximum and not minimum <= status <= maximum:
                desired = math.ceil(12*caption_units(lamp[1]))+min(56,head-12)+28
                status = min(maximum, max(minimum, desired))
            label(key+"_name", title, x+pad, y, w-pad-status, head, min(22,head//3))
            reading(*lamp, x+w-status, y, status, head, panel)
        bh = min(60, max(38,h//9)) if buttons else 0
        inner = w-2*pad
        bottom = y+h-pad
        if buttons:
            bw = (inner+10)//len(buttons)-10
            for j, (action, caption) in enumerate(buttons):
                button(action, caption, x+pad+j*(bw+10), bottom-bh, bw, bh, j==0)
            bottom -= bh+pad
        space = bottom-y-head-pad
        if value is None:
            lamp_id, caption, read = lamp
            require(space >= 100, "Enlarge the status panel")
            ch = min(60, space//3)
            size = min(138, inner//2, space-ch-8)
            middle = y+head+pad+(space-size-ch)//2
            rect(key+"_meter", x+pad, bottom-space, inner, space, inset)
            add("bit_lamp", lamp_id, x+(w-size)//2, middle, size, size,
                {"readDevice":read, "backgroundColor":inset, "borderColor":inset})
            label(lamp_id+"_caption", caption, x+pad, middle+size, inner, ch, 18, sub, "center")
            continue
        meter = min(134, max(66, space//4)) if source else space
        if source:
            require(space-meter >= 88, "Enlarge equipment panel or use fewer rows")
            add("picture", key+"_image", x+pad, y+head+pad, inner, space-meter-pad,
                {"imageSource":source, "fitMode":"contain"}, 1)
        rect(key+"_meter", x+pad, bottom-meter, inner, meter, inset)
        reading(*value, x+pad, bottom-meter, inner, meter, inset)
