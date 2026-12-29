"""Create a new local multi-page project. No device, runtime or model calls."""
import argparse
import copy
import json
import os
from pathlib import Path
import sys
import uuid

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import hmi
from auto_design import batch_action_colors, script_contract, stage_picture_filename
from file_round import _valid_page_id, check_lua
from hmi_tasks import TaskError, lua_executable, regular
from object_binding import _NUMERIC_TYPES, _span, _validate_local
from page_builder import Builder, SKILL, page_target, read
from page_compose import PageBindings, expand, identifier, require
from project_references import lua_tokens

STARTER = SKILL / "assets/starter"


def local_device(rows, *, reserve=None):
    """[firstId, caption, type, firstAddress, optional count] in LB or LW."""
    device = read(STARTER / "device/local_hmi.json")
    template, = device["points"]
    device["points"] = []
    used, ids = set(), set()
    require(isinstance(rows, list), "points must be a list")
    def add(row):
        require(isinstance(row, list) and len(row) in (4, 5),
                "Each point needs [id, caption, type, address, optional count]")
        first, title, dtype, start = row[:4]
        count = row[4] if len(row) == 5 else 1
        require(type(first) is int and first > 0 and type(start) is int and start >= 0
                and type(count) is int and count > 0 and isinstance(title, str) and title.strip()
                and isinstance(dtype, str) and dtype in _NUMERIC_TYPES | {"BOOL"}, "Invalid point group")
        segment = "LB" if dtype == "BOOL" else "LW"
        width = _span(dtype)
        _validate_local(segment.lower(), str(start + (count - 1) * width), dtype, -1)
        for i in range(count):
            key, address = str(first + i), start + i * width
            require(key not in ids, "Repeated point ID " + key)
            ids.add(key)
            for offset in range(width):
                slot = (segment, address + offset)
                require(slot not in used, f"Overlapping point {key} at {segment}{slot[1]}")
                used.add(slot)
            point = copy.deepcopy(template)
            name = "p" + key
            point.update(pointId=key, name=name, displayName=title if count == 1 else f"{title} {i+1}",
                         description="", address=str(address), segment=segment, dataType=dtype)
            point["fields"]["var_name"] = name
            device["points"].append(point)
    for row in rows:
        add(row)
    if reserve is not None:
        # Append beyond all declared ranges, including multi-word arrays. Never
        # take a gap that may have been left for a manual binding.
        first = max(map(int, ids), default=0) + 1
        end = {"LW":0, "LB":0}
        for segment, address in used:
            end[segment] = max(end[segment], address+1)
        for offset, (key, caption, dtype) in enumerate((
                ("clock", "周期时钟", "UINT32"), ("ready", "初始化完成", "BOOL"),
                ("active", "周期运行", "BOOL"))):
            if key not in reserve:
                continue
            segment = "LB" if dtype == "BOOL" else "LW"
            add([first+offset, caption, dtype, end[segment]])
            reserve[key] = first+offset
            end[segment] += _span(dtype)
    return device


def resolve_local_points(spec):
    """Expand named fields in a draft only, never renumber saved projects."""
    cycle = spec["cycle"]
    rows = cycle["localPoints"]
    require("points" not in spec and not {"fields", "clock", "ready"} & cycle.keys()
            and cycle.get("internal", True) is True,
            "With cycle.localPoints omit points, fields, clock and ready. Use only field names in metrics/share.")
    require(isinstance(rows, list) and 1 <= len(rows) <= 64, "Use 1..64 named localPoints")
    fields, points, end = {}, [], {"LB":0, "LW":0}
    for pid, row in enumerate(rows, 1001):
        require(isinstance(row, list) and len(row)==3 and isinstance(row[2], str)
                and row[2] in _NUMERIC_TYPES | {"BOOL"},
                "Use [field name, caption, type] per cycle.localPoints entry. Allowed types: "
                + ", ".join(sorted(_NUMERIC_TYPES | {"BOOL"})))
        key, title, dtype = row
        identifier(key)
        require(key not in fields, "Duplicate local field: " + key)
        fields[key] = pid
        seg = "LB" if dtype == "BOOL" else "LW"
        points.append([pid, title, dtype, end[seg]])
        end[seg] += _span(dtype)

    pages = copy.deepcopy(spec["pages"])
    for page in pages:
        design = page.get("design", {})
        if "stageSignals" in design:
            signals = design["stageSignals"]
            require(isinstance(signals, dict) and all(isinstance(v, str) and v in fields
                                                      for v in signals.values()),
                    "Map stageSignals from stage IDs to local BOOL field names")
            design["stageSignals"] = {k: ["0", str(fields[v])] for k, v in signals.items()}
        for group, width in (("metrics", 3), ("share", 2)):
            for row in design.get(group, []):
                require(isinstance(row,list) and len(row)==width and isinstance(row[-1],str)
                        and row[-1] in fields, page["page"]["ui_code"] + "." + group
                        + " must end each entry with a cycle.localPoints field name. Got " + str(row)[:90])
                row[-1] = ["0", str(fields[row[-1]])]
    expanded = dict(cycle, internal=True, fields=fields)
    del expanded["localPoints"]
    return dict(spec, cycle=expanded, points=points, pages=pages)


def cycle_device(spec):
    """Resolve optional implementation points on a private copy for new local projects."""
    cycle = spec.get("cycle")
    if not isinstance(cycle, dict) or "internal" not in cycle:
        return spec, local_device(spec.get("points", [])), {}
    require(cycle["internal"] is True and "clock" not in cycle and "ready" not in cycle
            and isinstance(cycle.get("fields"), dict),
            "Use internal:true with fields and omit clock/ready, or supply explicit clock/ready without internal")
    cycle = dict(cycle)
    del cycle["internal"]
    fields = dict(cycle["fields"])
    reserve = dict(clock=None, ready=None)
    if "batch" in cycle and "active" not in fields:
        reserve["active"] = None
    device = local_device(spec.get("points", []), reserve=reserve)
    require(not any(i in reserve.values() for i in fields.values()),
            "Explicit cycle fields must reference declared points, never automatic internal IDs")
    if "active" in reserve:
        fields["active"] = reserve["active"]
    cycle.update(clock=reserve["clock"], ready=reserve["ready"], fields=fields)
    return dict(spec, cycle=cycle), device, reserve


class _ProjectBindings(PageBindings):
    def __init__(self, root, internal):
        super().__init__(root)
        self.reserved = {str(pid) for pid in internal.values()}

    def __call__(self, ref, *, feedback=False):
        if isinstance(ref, list) and len(ref) == 2:
            require(str(ref[1]) not in self.reserved, "Bind visible metrics to explicitly declared points")
        return super().__call__(ref, feedback=feedback)


def navigation(tabs, current, width, height, strip, light):
    for index, (code, title) in enumerate(tabs.items()):
        x = index * width // len(tabs)
        w = (index + 1) * width // len(tabs) - x
        require(w >= 80 and isinstance(title, str) and title.strip() and title.isprintable(),
                "Use shorter navTitle captions or supply explicit navigation")
        size = min(17, int((w - 20) / sum(1.55 if ord(ch) > 127 else .95 for ch in title)))
        require(size >= 11, "Shorten navTitle for " + code)
        bg = "#06628E" if current == code else ("#E0ECF5" if light else "#132C44")
        fg = "#14314D" if light and current != code else "#F2F8FF"
        props = {"text": title, "backgroundColor": bg, "borderColor": bg,
                 "textStyle": {"color": fg, "size": size, "bold": current == code}}
        if current != code:
            props.update({"themeType": "none", "target.type": "page", "target.ref": code,
                          "target.openMode": "replace"})
        else:
            props["textAlign"] = "center"
        yield dict(id="nav_"+code, type="button" if current != code else "label",
                   x=x+2, y=height-strip+3, width=w-4, height=strip-6, props=props)


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+"\n", "utf-8")


def style_page(item, default_theme):
    """Fill missing colors only for new pages. Preserve explicit palettes."""
    page = item["page"]
    if "design" in item:
        return item["design"].setdefault("theme", default_theme)
    light = default_theme == "light"
    if "backgroundColor" in page:
        color = page["backgroundColor"]
        if not isinstance(color, str) or len(color) != 7 or not color.startswith("#"):
            return default_theme
        r, g, b = bytes.fromhex(color[1:])
        light = .299*r+.587*g+.114*b >= 135
    else:
        page["backgroundColor"] = "#EBF2F8" if light else "#081624"
    theme = "light" if light else "dark"
    for group in item.get("metrics", []):
        group.setdefault("theme", theme)
    for widget in item.get("widgets", []):
        kind = widget["type"]
        props = widget.setdefault("props", {})
        if kind == "label" and "backgroundColor" not in props:
            props.setdefault("textStyle", {}).setdefault("color", "#112E47" if light else "#F2F8FF")
        if kind in ("pie-chart", "pie3d-chart", "line-chart") and "themeStyle" not in props:
            props["themeStyle"] = 25 if light else (21 if kind == "line-chart" else 22)
        if kind in ("pie-chart", "pie3d-chart") and not light and str(props["themeStyle"]) == "22":
            # TN's chart painter requires all three properties to skip the opaque palette fill.
            if not {"backgroundColor", "fill", "alwaysDrawPlotArea"} & props.keys():
                props.update(backgroundColor="transparent", fill={"mode":"none"}, alwaysDrawPlotArea=True)
                props.setdefault("textStyle", {}).setdefault("color", "#EAF4FC")
                props.setdefault("border", {"enabled":False, "width":1, "color":"#10253A"})
                props.setdefault("antialiasing", True)
                props.setdefault("fillGradientType", "none")
    return theme


def check_actions(design, source, required):
    callbacks = script_contract(design).get("pairedLuaCallbacks", [])
    if not callbacks:
        return
    words = [word for word, line in lua_tokens(source)]
    for key in callbacks:
        matches = [i for i, word in enumerate(words) if word == key and i
                      and words[i-1] == "function" and (i == 1 or words[i-2] != "local")
                      and words[i+1:i+2] == ["("]]
        require(len(matches) == 1, "Declare exactly one global function "+key+"(...) for design.actions")
        if key[len("onClick"):] in required:
            pos = matches[0]
            end = next((i for i in range(pos+2, len(words)) if words[i] == ")"), len(words))
            require(words[end+1:end+2] not in ([], ["end"]), "Empty action handler "+key)


def subject_slots(pages):
    for item in pages:
        design = item.get("design", {})
        for group in ("units", "stages"):
            for row in design.get(group, []):
                if isinstance(row, list) and len(row) >= 2 and isinstance(row[1], dict):
                    term = row[1].get("subject")
                    require(len(row[1]) == 1 and isinstance(term, str) and term.isprintable()
                            and 1 <= len(term.strip()) <= 100, group + ": expected a static picture subject only")
                    yield row, term.strip()


def _role_metrics(spec, expanded, requirement):
    """Resolve an external display requirement against actual local bindings."""
    role, _, name = requirement.partition("=")
    require(role in ("@pairs", "@confirm", "@reset") and "localPoints" in spec.get("cycle", {}),
            "Use @pairs, @confirm or @reset with named local points")
    fields = expanded["cycle"]["fields"]
    targets = []
    runs = []
    for original, page in zip(spec["pages"], expanded["pages"], strict=True):
        design = original.get("design", {})
        pairs = design.get("pairs", [])
        runs.extend(pair[1] for pair in pairs)
        if ((role == "@pairs" and pairs) or
                (role != "@pairs" and any(key == role[1:] for key, _ in page.get("design", {}).get("actions", [])))):
            targets.append(page)
    require(targets, "Missing page for required display " + role)
    wanted = runs if name == "@runs" else [identifier(name)]
    require(wanted and all(key in fields for key in wanted), "Missing local fields for " + requirement)
    missing = []
    resolved = []
    for page in targets:
        code = page["page"]["ui_code"]
        rows = page["design"].get("metrics", [])
        for key in wanted:
            pid = str(fields[key])
            matches = [wid for wid, _, ref in rows if ref == ["0", pid]]
            if not matches:
                missing.append(code + "=" + key)
            resolved.extend(f"{code}.{wid}={pid}" for wid in matches)
    require(not missing, "Missing local feedback on " + role + ". Bind design.metrics to "
            + ", ".join(missing) + ". Current alarm uses active, latch uses locked."
            " Do not substitute the other flag or remove required feedback.")
    return resolved


def metric_contract(pages, requirements):
    """Pin external widget IDs and local points before any gallery or page work."""
    expected = {}
    for value in requirements:
        target, _, point = value.partition("=")
        page, _, widget = target.partition(".")
        identifier(page)
        identifier(widget)
        require(point.isascii() and point.isdigit() and point[0] != "0",
                "Use --require-metric page.widget=pointId")
        by_page = expected.setdefault(page, {})
        require(by_page.setdefault(widget, point) == point, "Conflicting metric: " + target)
    if expected:
        designs = {item["page"]["ui_code"]:item.get("design", {}) for item in pages}
        missing = []
        for page, targets in expected.items():
            refs = {key: ref for key, _, ref in designs.get(page, {}).get("metrics", [])}
            missing.extend(f"{page}.{key}={point}" for key, point in targets.items()
                           if refs.get(key) != ["0", point])
        require(not missing, "Correct design.metrics IDs, local points and units references: " + ", ".join(missing))
    return expected


def _layout_review(pages, fields):
    """Short advice for large local drafts, never alter the author's process."""
    notes, seen = [], {}
    for item in pages:
        layout = item.get("design", {})
        metrics = layout.get("metrics", [])
        if "canvas" in layout:
            rows = [r for r in layout["canvas"] if not r[0].startswith("@")]
            code = item["page"]["ui_code"]
            if sum(r[3]*r[4] for r in rows) < 2800:
                notes.append(code + ": low content coverage. Use space for task evidence and nearby actions.")
            signals = set(layout.get("stageSignals",{}).values())
            if any(row[-1] in signals for row in metrics):
                notes.append(code + ": duplicated stage and metric signal. Check for redundant lamps.")
            shape = tuple(sorted(tuple(r[1:5]) for r in rows))
            if shape in seen:
                notes.append(code + ": same geometry as " + seen[shape] + ". Check that the tasks match.")
            seen[shape] = code
            if len(notes) >= 5:
                break
            continue
        if not metrics or set(layout) & {"units", "pairs", "rows", "scene", "timeline", "share", "stages"}:
            continue
        code = item["page"]["ui_code"]
        lamps = sum(fields.get(row[-1]) == "BOOL" for row in metrics)
        readings = len(metrics)-lamps
        if layout.get("actions") and not lamps and "monitor" not in layout:
            notes.append(code + ": check visible feedback for selection, interlocks or operating state")
        elif len(metrics) < 3 and "station" not in layout:
            notes.append(code + ": sparse page, compare target with actual, show relevant progress or merge")
        shape = (readings, lamps, bool(layout.get("actions")), bool(layout.get("station")),
                 bool(layout.get("scales")))
        if shape in seen and len(notes) < 6:
            notes.append(code + ": similar structure to " + seen[shape] + ", check distinct operator tasks")
        seen[shape] = code
        if len(notes) >= 6:
            break
    return notes


def _receipt(page_items, pages, home):
    """Summarize validated on-disk pages. No second project scan or script execution."""
    samples = []
    budget = 2048
    included = {page["ui_code"] for _, page in page_items[:8]}
    designs = {item["page"]["ui_code"]: item.get("design", {})
               for item in pages if item["page"]["ui_code"] in included}
    for path, page in page_items:
        if len(samples) >= 8:
            break
        controls = page["widgets"]
        row = dict(page=page["ui_code"], widgets=len(controls))
        buttons, links, bindings, charts = [], [], {}, []
        if len(controls) > 512:
            break
        for widget in controls:
            key, kind = widget["widgetId"], widget["widgetType"]
            props = widget.get("props") or {}
            if kind == "button":
                if props.get("target.type") == "page" and props.get("target.ref"):
                    links.append(props.get("target.ref"))
                else:
                    buttons.append(key)
            if kind == "chart":
                charts.append(props.get("bcg.commandKey", kind))
            ref = props.get("readDevice")
            if isinstance(ref, dict) and ref.get("enabled") and str(ref.get("deviceId")) == "0":
                bindings[key] = str(ref.get("segment", "")) + str(ref.get("address", ""))
        for field, value in (("buttons", buttons), ("links", links), ("localReads", bindings),
                             ("charts", charts)):
            if value:
                row[field] = value
        design = designs.get(page["ui_code"], {})
        if design.get("actions"):
            row["luaCallbacks"] = ["onClick" + key for key, _ in design["actions"]]
        if design.get("share"):
            row["sharePointIds"] = [ref[1] for _, ref in design["share"]]
        size = len(json.dumps(row, ensure_ascii=False).encode("utf8"))
        if size > budget:
            break
        budget -= size
        samples.append(row)
    return dict(entry="project.tnp", home=home, pairedLuaPages=len(page_items), pages=samples, omitted=len(page_items)-len(samples))


_PAIR_LENGTHS = (4, 5, 6)


def check_pair_readings(spec):
    """Optional draft check. Never remove intentional mirrors or change control IDs."""
    duplicates = []
    for page in spec["pages"]:
        require(isinstance(page, dict), "Expected a page object")
        design = page.get("design", {})
        if not isinstance(design, dict) or "pairs" not in design:
            continue
        paired = set()
        for row in design["pairs"]:
            if isinstance(row, list) and len(row) in _PAIR_LENGTHS:
                for field in (row[1], *row[4:]):
                    if isinstance(field, str):
                        paired.add(field)
        for widget, _, field in design.get("metrics", []):
            if isinstance(field, str) and field in paired:
                duplicates.append(f"{page['page']['ui_code']}.{widget}={field}")
    require(not duplicates, "Already displayed by pairs. Remove only these redundant same-page "
            "design.metrics entries: " + ", ".join(duplicates[:12]) +
            ". Keep other pages, pairs, fields and shared readings unchanged.")


def check_pair_pictures(spec):
    """An explicit all-units request must not pass with one or more images omitted."""
    found = False
    for item in spec["pages"]:
        require(isinstance(item, dict) and isinstance(item.get("design", {}), dict),
                "Expected a page and its design")
        design = item.get("design", {})
        pictures = design.get("pairPictures", {})
        for pair in design.get("pairs", []):
            require(isinstance(pair, list) and len(pair) >= 5 and isinstance(pair[1], str)
                    and isinstance(pictures, dict) and pictures.get(pair[1]),
                    "Each pair needs a primary reading and design.pairPictures keyed by its running field")
            found = True
    require(found, "Expected design.pairs with equipment pictures")


def _paired_page(item, cycle, rules):
    """Lower explicitly paired local training controls to existing editable widgets."""
    design = item["design"]
    pairs = design["pairs"]
    require(isinstance(pairs, list) and 2 <= len(pairs) <= 3 and "units" not in design,
            "Use 2..3 pairs without units. Each pair supplies a run lamp, guarded start and individual stop.")
    rows = cycle.get("localPoints")
    require(isinstance(rows, list), "pairs require cycle.localPoints")
    points = {row[0]:row for row in rows if isinstance(row, list) and len(row)==3
              and isinstance(row[0], str) and isinstance(row[2], str)}
    local = dict(design)
    del local["pairs"]
    pictures = local.pop("pairPictures", {})
    require(isinstance(pictures, dict) and all(isinstance(k, str) for k in pictures),
            "pairPictures maps running fields to verified equipment pictures")
    unused = set(pictures)
    for group in ("metrics", "actions"):
        require(isinstance(local.get(group, []), list), "Use an array for design."+group)
        local[group] = list(local.get(group, []))
    local["units"] = []
    seen, conflicts = set(), set()
    secondary = []
    for row in pairs:
        require(isinstance(row, list) and len(row) in _PAIR_LENGTHS and
                all(isinstance(b, list) and len(b)==2 for b in row[2:4]),
                "Each pair is [title, runningField, [startID, caption], [stopID, caption]] "
                "optionally followed by a main and a summary numeric field name")
        title, field, start, stop = row[:4]
        require(identifier(field) in points and points[field][2]=="BOOL" and field not in seen,
                "Use a distinct running BOOL for each pair")
        seen.add(field)
        # Keep the second field's explicit owner for row layout. The same
        # metric remains available to the compact summary fallback.
        value = row[4] if len(row) >= 5 else None
        for reading in row[4:]:
            identifier(reading)
            require(reading in points and points[reading][2] in _NUMERIC_TYPES and reading not in seen,
                    "Pair needs a distinct numeric localPoints field: "+reading)
            seen.add(reading)
            local["metrics"].append([reading, points[reading][1], reading])
        if len(row) == 6:
            secondary.append((title, local["metrics"][-1]))
        on, off = identifier(start[0]), identifier(stop[0])
        for key, rule in ((on,"guarded"), (off,{field:False})):
            if key in rules:
                conflicts.add(key)
            else:
                rules[key] = rule
        local["metrics"].append([field, points[field][1], field])
        local["actions"].extend((start,stop))
        source = pictures.get(field)
        if field in pictures:
            require(value is not None and (isinstance(source, dict) or stage_picture_filename(source)),
                    "pairPictures requires a numeric reading and a verified filename or subject: " + field)
            unused.remove(field)
        unit = [title,source,value,field,[on,off]]
        if len(row) == 6 and local.get("unitLayout") == "rows":
            unit.append(row[5])
        local["units"].append(unit)
    require(not unused, "Unknown pairPictures running field: " + ", ".join(sorted(unused)))
    require(not conflicts, "Pair owns these IDs: " + ", ".join(sorted(conflicts)) +
            ". Omit them from cycle.actions, use unique pair IDs. Only implement pair starts without cycle.interlock.")
    # Readings outside their unit cards need a distinct owner when point
    # captions repeat. Qualify only those new labels, never the source points.
    labels = [str(metric[1]).strip().casefold() for _, metric in secondary]
    for (title, metric), label in zip(secondary, labels):
        if labels.count(label) > 1:
            metric[1] = f"{title} · {metric[1]}"
    require(len({str(metric[1]).strip().casefold() for _, metric in secondary}) == len(secondary),
            "Give paired units or their summary readings distinct captions")
    return dict(item, design=local)


def _group_lamps(page, design, fields):
    """Color only the on state of native, uncustomized standard indicators."""
    accents = {str(fields[k]): color for k,color in
               (("active","#FF453A"),("locked","#FFAE19"),("ack","#36A4FF"))}
    targets = {key: accents[point[1]] for key, _, point in design.get("metrics", [])
               if point[1] in accents}
    _tint_lamps(page, targets)


def _tint_lamps(page, targets):
    for widget in page["widgets"]:
        key = widget["widgetId"]
        if key not in targets or widget["widgetType"] != "bit_lamp":
            continue
        for state in widget["props"].get("imageStates", []):
            if (state.get("imageSource") == "000_lamp_standard_1.svg"
                    and str(state.get("value")) == "1" and state.get("color") == "-1"):
                state.setdefault("pic_options", {}).setdefault("color", targets[key])


def _event_controls(item, cycle, pages):
    """Expand opt-in shortcuts only in local interlock drafts, before pair layout."""
    design = dict(item["design"])
    require(isinstance(cycle, dict) and "interlock" in cycle, "Event controls require cycle.interlock")
    if "eventPanel" in design:
        mode = design.pop("eventPanel")
        require(mode is True or mode in ("withRuns", "withControls"),
                'Use eventPanel:true, "withRuns", "withControls" or omit it')
        if mode == "withControls":
            actions = design.get("actions", [])
            require(isinstance(actions, list), "withControls needs an optional actions array")
            # Keep explicit IDs subject to the same uniqueness checks as ordinary buttons.
            design["actions"] = actions + [["confirm", "确认"], ["reset", "复位"]]
        points = cycle.get("localPoints")
        metrics = design.get("metrics", [])
        require(isinstance(points, list) and isinstance(metrics, list),
                "eventPanel needs localPoints and an optional metrics array")
        captions = {p[0]: p[1] for p in points if isinstance(p, list) and len(p) == 3
                    and isinstance(p[0], str) and p[2] == "BOOL"}
        # Preserve explicit indicator IDs and captions. The normal composer
        # rejects collisions instead of renaming an existing target.
        shown = [m[2] for m in metrics if isinstance(m, list) and len(m) == 3]
        extra = []
        fields = ["active", "locked", "ack"]
        if mode in ("withRuns", "withControls"):
            # Read the unexpanded pairs so page order never affects feedback.
            require("pairs" not in design, "Use withRuns or withControls on a separate event page")
            for page in pages:
                other = page.get("design") if isinstance(page, dict) else None
                if isinstance(other, dict) and isinstance(other.get("pairs"), list):
                    fields.extend(identifier(row[1]) for row in other["pairs"]
                                  if isinstance(row, list) and len(row) >= 2)
            require(len(fields) > 3, "withRuns requires paired running fields")
        for key in fields:
            require(key in captions, "eventPanel requires a BOOL " + key)
            if key not in shown:
                extra.append([key + "Lamp", captions[key], key])
        design["metrics"] = metrics + extra
    if "groupStop" in design:
        stop = design.pop("groupStop")
        actions = design.get("actions", [])
        require(isinstance(stop, list) and len(stop) == 2 and isinstance(stop[1], str)
                and stop[1].strip() and isinstance(actions, list), "Use groupStop:[id,caption]")
        design["actions"] = actions + [stop]
    return dict(item, design=design)


def _interlocked(spec, rules, pages):
    """Single local activity group. Derive handlers only from explicit start/stop pairs."""
    cycle = spec["cycle"]
    mode = cycle["interlock"]
    require(mode in ("parallel", "exclusive") and rules is not None
            and not {"batch", "seconds", "resetOnly"}.intersection(cycle),
            "Use interlock parallel or exclusive with design.pairs, without batch, seconds or resetOnly")
    starts, shown, stops = {}, set(), []
    for item, expanded in zip(spec["pages"], pages):
        design = item.get("design", {})
        if "groupStop" in design:
            stops.append(identifier(design["groupStop"][0]))
        for row in design.get("pairs", []):
            starts[row[2][0]] = row[1]
        metrics = expanded.get("design", {}).get("metrics", [])
        require(isinstance(metrics, list), "Expected design.metrics array")
        for row in metrics:
            if isinstance(row, list) and len(row) == 3 and isinstance(row[2], str):
                shown.add(row[2])
    flags = {"active", "locked", "ack"}
    require(flags <= shown, "Show distinct interlock metrics for active, locked and ack. "
            "Missing design.metrics binding(s): " + ", ".join(sorted(flags - shown)))
    require(len(starts) <= 16 and len(set(starts.values())) == len(starts)
            and flags.isdisjoint(starts.values()) and not {"confirm", "reset"}.intersection(rules),
            "Use distinct running fields, separate from active, locked and ack. "
            "Reserve confirm and reset for design.actions, omit both from cycle.actions.")
    for key in stops:
        require(key not in rules and key not in ("confirm", "reset"),
                "groupStop owns its action ID. Omit its cycle.actions entry: " + key)
        rules[key] = dict.fromkeys(starts.values(), False)
    stopped = [key for key, rule in rules.items() if rule == "stopped"]
    for key in stopped:
        rules[key] = "guarded"
    rules.update(confirm="guarded", reset="guarded")
    group = dict(mode=mode, starts=starts, stopped=stopped)
    result = dict(cycle, interlock=group)
    if "periodic" in result:
        plan = result.pop("periodic")
        require(isinstance(plan, dict) and set(plan) == {"total", "units"}
                and isinstance(plan["units"], dict) and set(plan["units"]) == set(starts.values()),
                "periodic needs total and units mapping every paired running field to [seconds, quantity]")
        readings = {row[1]: row[4:] for item in spec["pages"]
                    for row in item.get("design", {}).get("pairs", [])}
        require(all(len(keys) == 2 for keys in readings.values()),
                "periodic pairs need both a completed count and an elapsed seconds field")
        group["periodic"] = dict(total=plan["total"], readings=readings, units=plan["units"])
    if "clearOnTrip" in result:
        clear = result.pop("clearOnTrip")
        pairs = [row for item in spec["pages"] for row in item.get("design", {}).get("pairs", [])]
        progress = {row[5] for row in pairs if len(row) == 6}
        primary = {row[4] for row in pairs if len(row) >= 5}
        progress -= primary
        require(isinstance(clear, list) and clear and all(isinstance(k, str) and k in progress
                for k in clear) and len(set(clear)) == len(clear),
                "clearOnTrip needs distinct secondary progress fields from pairs, never primary counters")
        group["clearOnTrip"] = clear
    return result


def expand_cycle_inputs(spec, *, check_local=False):
    """Resolve the original draft identically for creation and shared Lua edits.

    For an existing project compare the entire derived device with disk first.
    This never assigns addresses to a saved project or changes the draft.
    """
    pages = spec["pages"]
    require(isinstance(pages, list) and pages, "Supply pages in navigation order")
    pair_rules = None
    pages = list(pages)
    for index, item in enumerate(pages):
        require(isinstance(item, dict), "Expected a page object")
        design = item.get("design", {})
        require(isinstance(design, dict), "Expected a design object")
        if "pairPictures" in design:
            require("pairs" in design, "Move pairPictures to the same design as pairs")
        if "eventPanel" in design or "groupStop" in design:
            item = pages[index] = _event_controls(item, spec.get("cycle"), spec["pages"])
        if "pairs" in design:
            cycle = spec.get("cycle")
            if pair_rules is None:
                require(isinstance(cycle, dict) and isinstance(cycle.get("actions", {}), dict),
                        "Use pairs with a local cycle and an optional actions object")
                pair_rules = dict(cycle.get("actions", {}))
            pages[index] = _paired_page(item, cycle, pair_rules)
    cycle = spec.get("cycle")
    if isinstance(cycle, dict) and "interlock" in cycle:
        cycle = _interlocked(spec, pair_rules, pages)
    if pair_rules is not None:
        spec = dict(spec, pages=pages, cycle=dict(cycle, actions=pair_rules))
    if isinstance(spec.get("cycle"), dict) and "localPoints" in spec["cycle"]:
        spec = resolve_local_points(spec)
    elif check_local:
        raise ValueError("--check-local requires cycle.localPoints")
    return spec


def _stop_contract(cycle, requirements):
    rules = cycle.get("actions") if isinstance(cycle, dict) else None
    expected = {}
    for entry in requirements:
        key, sep, field = entry.partition("=")
        require(sep, "Use --require-stop ID=FIELD")
        identifier(key)
        identifier(field)
        rule = rules.get(key) if isinstance(rules, dict) else None
        require(isinstance(rule, dict) and len(rule)==1 and rule.get(field) is False,
                "Require individual stop "+key+". Keep --require-stop unchanged. "
                "Use design.pairs or make cycle.actions a JSON object containing "
                + json.dumps({key:{field:False}}) + ". Do not define cmd_"+key+
                ". Labels belong in design.actions. Group stops cannot replace individual stops.")
        expected[key] = field
    return expected


def compose(spec, root, *, required_actions=(), required_independent=(), required_metrics=(), owned_assets=None, check_batch=False, receipt=False, check_local=False, required_stops=()):
    require(isinstance(spec, dict) and set(spec) <= {
        "name", "displayName", "size", "points", "pages", "sharedLua", "navigation", "theme", "cycle"},
        "Use name, displayName, size, points, pages, sharedLua, navigation, theme and optional cycle")
    theme = spec.get("theme", "dark")
    require(theme in ("light","dark"), "Choose light or dark")
    name = identifier(spec["name"])
    require(_valid_page_id(name), "Reserved project name")
    original_spec = spec
    spec = expand_cycle_inputs(spec, check_local=check_local)
    pages = spec["pages"]
    tabs = {}
    missing_pictures = []
    for item in pages:
        code = identifier(item["page"]["ui_code"])
        require(_valid_page_id(code), "Reserved page name " + code)
        design = item.get("design", {})
        used, conflicts = set(), set()
        for group in ("actions", "metrics", "stages"):
            for entry in design.get(group, []):
                if group == "stages":
                    require(isinstance(entry, list) and len(entry) == 4,
                            code + ': stages need [id, {"subject":"exact equipment name"}, title, caption]')
                    if not isinstance(entry[1], dict) and not stage_picture_filename(entry[1]):
                        missing_pictures.append(code + "." + identifier(entry[0]))
                key = identifier(entry[0]).casefold()
                if key in used:
                    conflicts.add(key)
                used.add(key)
        require(not conflicts, code + ": duplicate IDs " + ", ".join(sorted(conflicts))
                + ". Keep required action IDs, rename the other occurrences and their Lua references.")
        tabs[code] = item.get("navTitle", item["page"]["displayName"])
    require(len({k.casefold() for k in tabs}) == len(pages), "Duplicate page code")
    require(not missing_pictures, "Invalid stage pictures " + ", ".join(missing_pictures)
            + '. Set the second field to {"subject":"exact equipment name"} or a verified single picture filename. '
            'Do not use null. Project builder resolves subjects together.')
    checks = []
    for requirement in required_metrics:
        if requirement.startswith("@"):
            checks.extend(_role_metrics(original_spec, spec, requirement))
        else:
            checks.append(requirement)
    metrics = metric_contract(pages, checks)
    width, height = spec["size"]
    require(type(width) is int and type(height) is int and min(width, height) > 0, "Invalid size")
    nav = spec.get("navigation", len(tabs) > 1)
    require(type(nav) is bool, "navigation must be boolean")
    # These IDs come from the caller's acceptance plan, never from generated Lua.
    def action_id(key):
        require(isinstance(key,str) and "." not in key,
                "Use the original action ID alone without a page prefix. Keep --require-* unchanged.")
        return identifier(key)
    independent = {action_id(key) for key in required_independent}
    stops = _stop_contract(spec.get("cycle"), required_stops)
    required = {action_id(key) for key in required_actions} | independent | set(stops)
    if independent:
        cycle = spec.get("cycle")
        rules = cycle.get("actions") if isinstance(cycle, dict) else None
        require(isinstance(rules, dict) and all(isinstance(rules.get(k), dict) for k in independent),
                "Require independent BOOL assignments in cycle.actions for: "+", ".join(sorted(independent)))
    actions = {}
    if required:
        duplicates = {}
        for item in pages:
            code = item["page"]["ui_code"]
            for key, _ in item.get("design", {}).get("actions", []):
                if key in required:
                    if key in actions:
                        duplicates.setdefault(key,[actions[key]]).append(code)
                    else:
                        actions[key] = code
        if duplicates:
            detail = "; ".join(k+" on "+", ".join(v[:4]) for k,v in list(duplicates.items())[:6])
            raise ValueError("Ambiguous required action ID: "+detail+
                ". Keep each action only on its requested page. Remove extra copies from other pages' "
                "design.actions. Do not rename actions or change --require-* options.")
        missing = sorted(required - actions.keys())
        require(not missing, "Missing design.actions and corresponding onClick handlers: " + ", ".join(missing))
    strip = min(68, max(48, height//13)) if nav else 0
    require(height > strip, "Insufficient height for navigation")
    manifest = read(STARTER / "project.tnp")
    manifest.update(projectId="project."+name, name=name, displayName=spec["displayName"],
                    homePageId=next(iter(tabs)))
    manifest["paths"]["buildOutput"] = "build/"+name+".xdp"
    spec, device, internal = cycle_device(spec)
    shared = spec.get("sharedLua", "")
    if "cycle" in spec:
        from local_cycle import compile_cycle
        shared += "\n"+compile_cycle(spec, device, check_local=check_local)
    batch_review = []
    if "batch" in spec.get("cycle", {}):
        from timed_batch import batch_output_issues
        batch_review = batch_output_issues(spec)
    elif check_batch:
        raise ValueError("--check-batch requires cycle.batch")
    if check_batch and batch_review:
        raise ValueError(" ".join(batch_review))
    terms = list(dict.fromkeys(term for _, term in subject_slots(pages)))
    if terms:
        from picture_lookup import Lookup, resolve_subjects
        pictures = resolve_subjects(Lookup(), terms)
    (root/"pages").mkdir()
    (root/"device").mkdir()
    write_json(root/"project.tnp", manifest)
    write_json(root/"device/local_hmi.json", device)
    write_json(root/"simulation.json", read(STARTER/"simulation.json"))
    builder = Builder()
    bindings = _ProjectBindings(root, internal) if internal else PageBindings(root)
    gallery = None
    if owned_assets is None:
        owned_assets = set()
    sources = {}

    for original in pages:
        item = copy.deepcopy(original)
        for row, term in subject_slots([item]):
            row[1] = pictures[term]
        page = item["page"]
        code = page["ui_code"]
        item.pop("navTitle", None)
        require(not {"pageWidth", "pageHeight"} & page.keys(), "Use project size for all pages")
        page.update(pageWidth=width, pageHeight=height)
        if "cycle" in spec:
            require("lua" not in item and "lifecycleScripts" not in item and "lifecycle" not in page,
                    f"{code}: cycle owns lifecycle and actions. Put logic in shared Lua only.")
            item["lifecycleScripts"] = dict(init="hmiCycleTick()", userTimer="hmiCycleTick()")
        source = "\n".join([shared, item.pop("lua", "")]).strip("\n")
        try:
            for i, widget in enumerate(item.get("widgets", [])):
                require(isinstance(widget, dict) and "id" in widget and "type" in widget,
                        f"widgets[{i}] needs id and type, not widgetId/widgetType. "
                        "For BCG use type pie-chart, pie3d-chart or line-chart.")
            if "design" not in item and "lifecycleScripts" in item:
                require(isinstance(item["lifecycleScripts"], dict), "Expected lifecycleScripts object")
                lifecycle = page.setdefault("lifecycle", {})
                require(isinstance(lifecycle, dict), "Expected page.lifecycle object")
                for event, flag in (("init", "enable_init_script"), ("userTimer", "enable_user_timer"),
                                    ("close", "enable_end_script")):
                    if item["lifecycleScripts"].get(event):
                        lifecycle.setdefault(flag, True)
                        if event == "userTimer":
                            lifecycle.setdefault("user_timer_interval_ms", 500)
            light = style_page(item, theme) == "light"
            scene = None
            if "timeline" in item.get("design", {}):
                require("seconds" in spec.get("cycle", {}), "Supply cycle.seconds for design.timeline")
                timing = item["design"]["timeline"]
                require(isinstance(timing,list) and len(timing)==1+len(spec["cycle"]["seconds"])
                        and all(isinstance(k,str) for k in timing),
                        "Use [elapsed metric ID, one BOOL metric ID per duration] for design.timeline")
                refs = {k:ref for k,_,ref in item["design"].get("metrics", [])}
                declared = {str(v) for v in spec["cycle"]["fields"].values()}
                require(all(k in refs and refs[k][1] in declared for k in timing),
                        "Use timeline metrics bound to declared cycle.fields")
                item["design"]["timeline"] = [timing[0], *map(list,zip(timing[1:],spec["cycle"]["seconds"]))]
            if "scene" in item.get("design", {}):
                if gallery is None:
                    from scene_panel import Gallery
                    gallery = Gallery(root, owned_assets)
                scene = gallery.scene(item["design"], bindings)
            custom_timer = "cycle" not in spec and bool(item.get("lifecycleScripts", {}).get("userTimer"))
            delta, _ = expand(item, root, bindings=bindings, indicators=True, bottom=strip, scene=scene,
                              local_cycle="cycle" in spec, local_timer=custom_timer)
            if "batch" in spec.get("cycle", {}) and item.get("design", {}).get("actions"):
                batch_action_colors(delta["widgets"], spec["cycle"]["actions"], light)
            if nav:
                delta["widgets"].extend(navigation(tabs, code, width, height, strip, light))
            native = builder.apply(delta)
            if "canvas" in item.get("design", {}):
                shades = {"danger":"#FF453A", "warning":"#FFAE19", "primary":"#36A4FF"}
                _tint_lamps(native, {row[0]:shades[row[5]] for row in item["design"]["canvas"]
                                     if len(row)==6 and row[5] in shades})
            if "interlock" in spec.get("cycle", {}):
                _group_lamps(native, item.get("design", {}), spec["cycle"]["fields"])
            if code in metrics:
                controls = {w["widgetId"]: w for w in native["widgets"]}
                for key, point in metrics[code].items():
                    actual = controls.get(key, {}).get("props", {}).get("readDevice")
                    require(actual == bindings(["0", point], feedback=True),
                            f"Native metric binding mismatch: {key}={point}")
            check_actions(item.get("design", {}), source, required)
            if nav:
                for w in native["widgets"][:-len(tabs)]:
                    require(w["y"]+w["height"] <= height-strip, "Navigation overlaps "+w["widgetId"])
            if source.strip():
                sources.setdefault(source, code+".lua")
            for key, hook in delta.get("lifecycleScripts", {}).items():
                if hook.strip():
                    sources.setdefault(hook, code+"."+key)
        except (ValueError, TaskError, KeyError, TypeError, IndexError, AttributeError) as error:
            raise ValueError(f"{code}: {error}") from error
        write_json(root/"pages"/(code+".tui"), native)
        (root/"pages"/(code+".lua")).write_text(source+"\n", "utf-8")
    syntax = check_lua(sources)
    options = {}
    if receipt:
        options["summarize_pages"] = lambda items, home: _receipt(items, pages, home)
    report = hmi.check(root/"project.tnp", new_design=True, **options)
    require(report["success"], "; ".join(report["errors"][:5]))
    report.update(points=len(device["points"]), luaSyntax=syntax, businessVerified=False)
    if check_local:
        report["localStateCheck"] = "literal-field-names-only"
        if receipt and not report["staticReceipt"]["omitted"] and not report.get("warnings"):
            report["next"] = ("Static review complete. Do not rescan generated files for the same checks. "
                              "Report the project path and pending runtime verification.")
    if receipt and check_local and "localPoints" in original_spec.get("cycle", {}) and width >= 1000:
        fields = {name: kind for name, _, kind in original_spec["cycle"]["localPoints"]}
        review = _layout_review(original_spec["pages"], fields)
        if review:
            report["layoutReview"] = review
            report["next"] = "Review the named pages against the task. No blind retries or dummy readings."
    if batch_review:
        report["batchReview"] = batch_review
    if internal:
        report["internalPointIds"] = internal
    if gallery:
        report.update(sceneModelCount=len(gallery.models), sceneAssetCount=len(owned_assets))
    if terms:
        report["resolvedPictures"] = {key: pictures[key] for key in terms[:8]}
        report["resolvedPictureCount"] = len(terms)
    if stops:
        report["individualStops"] = stops
    if required:
        report["actionPages"] = actions
    if metrics:
        report["verifiedMetricCount"] = sum(map(len, metrics.values()))
    return report


def create(spec, destination, *, required_actions=(), required_independent=(), required_metrics=(), check_batch=False, receipt=False, check_local=False, required_stops=()):
    # Private sibling workspace. Do not open, merge into or replace an existing project.
    dest = page_target(destination/"pages/home.tui").parent.parent
    require(not dest.exists() and dest.parent.is_dir(),
            "Use a new directory under an existing parent. Change ONLY the destination argument "
            "to an unused child such as ./NewPanel01 (a sibling of spec.json). Do not create it first. "
            "Keep spec.json, Lua and --require-* unchanged. Never delete existing files.")
    # Use the same inherited workspace permissions as a normal new project.
    # Python 3.13's Windows mkdtemp creates an owner-only ACL that excludes
    # the DSH workspace principal and can also prevent subsequent cleanup.
    stage = dest.with_name(".hmi-new-" + uuid.uuid4().hex)
    stage.mkdir(mode=0o777 if os.name == "nt" else 0o700)
    identity = stage.stat()
    assets = set()
    try:
        report = compose(spec, stage, required_actions=required_actions, required_independent=required_independent,
                         required_metrics=required_metrics, owned_assets=assets, check_batch=check_batch, receipt=receipt,
                         check_local=check_local, required_stops=required_stops)
        if os.name == "nt":
            # Windows rename never replaces a concurrently created destination.
            stage.rename(dest)
            stage = None
            return report
        dest.mkdir()
        # Claim the destination exclusively and expose its entry point last.
        if assets:
            (stage/"assets").rename(dest/"assets")
        for name in ("device", "pages", "simulation.json", "project.tnp"):
            (stage/name).rename(dest/name)
    finally:
        if stage is not None:
            # Never recursively remove an unexpected folder or follow a junction.
            require(stage.resolve() == stage and os.path.samestat(stage.stat(), identity),
                    "Staging directory changed")
            generated = {"project.tnp", "simulation.json", "device/local_hmi.json"}
            if isinstance(spec, dict) and isinstance(spec.get("pages"), list):
                for item in spec["pages"]:
                    if isinstance(item, dict) and isinstance(item.get("page"), dict):
                        for suffix in (".lua", ".tui"):
                            generated.add(f"pages/{item['page'].get('ui_code')}{suffix}")
            generated.update(assets)
            for folder in (stage/"assets/3d", stage/"assets", stage/"device", stage/"pages", stage):
                if not folder.exists():
                    continue
                require(folder.resolve() == folder, "Unexpected staged path")
                for path in folder.iterdir():
                    if path.relative_to(stage).as_posix() in generated and path.is_file():
                        path.unlink()
                folder.rmdir()
    return report


def _sealed_lua(folder, path):
    """Only consume the exact reviewed bytes. Do not reopen parts after checking them."""
    import draft_parts
    import hmi_tasks as io
    modules = []
    size = 0
    def collect(name, raw):
        nonlocal size
        size += len(raw)+1
        require(name.endswith(".lua") and size <= io.MAX_BYTES, "Expected only Lua modules up to 8 MiB total")
        modules.append(raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n"))
    status = draft_parts.checkpoint(argparse.Namespace(folder=folder, source=[path], init=None, seal=None),
                                    collect=collect)
    require(status["state"] == "drafts_sealed",
            f"Draft {status['state']}: review {status['next']} before building")
    return "\n".join(modules)


def input_spec(path, shared_lua=None, shared_draft=None):
    if shared_draft is not None:
        require(shared_lua is None, "Choose only one shared Lua source")
        import hmi_tasks as io
        raw = io._json_bytes(path)
        spec = io.strict_json(raw)
        require(isinstance(spec, dict) and "sharedLua" not in spec, "Use either --shared-draft or sharedLua")
        spec["sharedLua"] = _sealed_lua(shared_draft, path)
        require(io._json_bytes(path) == raw, "Spec changed during draft assembly")
        return spec
    spec = read(path)
    if shared_lua is not None:
        require(isinstance(spec, dict) and "sharedLua" not in spec,
                "Use either --shared-lua or sharedLua, never both")
        require(shared_lua.suffix.lower() == ".lua", "Expected a .lua source file")
        spec["sharedLua"] = regular(shared_lua).read_text(encoding="utf-8-sig")
    return spec


def _repair_hints(spec, error=None):
    """Only diagnose the submitted draft after failure. Never auto-fix or loosen validation."""
    if not isinstance(spec, dict):
        if str(error) == "Duplicate JSON key: actions":
            return ['One cycle.actions object for the whole project, e.g. {"reset":"guarded"}. '
                    'Only design.actions is a list of [ID,title] per page. Omit pair IDs from both.']
        return []
    hints = []
    if str(error).startswith("Lua syntax check failed"):
        source = spec.get("sharedLua")
        if isinstance(source, str) and "//" in source:
            from project_references import lua_tokens
            tokens = lua_tokens(source)
            lines = sorted({line for i, (op, line) in enumerate(tokens)
                            if op == "/" and i and tokens[i-1] == ("/", line)})
            if lines:
                return ["Lua 5.1: replace // with math.floor(a / b) at shared Lua lines "
                        + ", ".join(map(str, lines[:8])) + ". Keep the remainder with a % b."]
        return ["Check Lua 5.1 syntax at the reported page line. Preserve the data bindings."]
    gallery_error = str(error).startswith("No verified static image.")
    if str(error).startswith("Each pair needs a primary reading and design.pairPictures"):
        hints.append("Keep --require-pair-pictures. For each pair use its numeric field in slot 5 "
                'and set design.pairPictures[runningField] to {"subject":"exact equipment name"}.')
    elif not gallery_error and isinstance(spec.get("cycle"), dict) and "interlock" in spec["cycle"]:
        if str(error).startswith("Set cycle.actions for every design action") and "No matching button:" in str(error):
            hints.append("Check each non-pair action against [ID,title] on the intended page. Match "
                         "cycle.actions and cmd_ID. withControls adds only confirm and reset.")
        if str(error) == "Use withRuns or withControls on a separate event page":
            return ["Keep pairs and pairPictures on the operations page. Do not duplicate them on the event "
                    "page. withRuns and withControls mirror all run lamps from the operations page. "
                    "Keep only one set of start/stop IDs and preserve the Lua and the checks."]
        hints.append("Interlock supplies the handlers. withControls includes confirm and reset, otherwise "
                     "put them in design.actions. Keep them and pair IDs out of "
                     "cycle.actions. Use stopped with cmd_ID for stopped-only actions. "
                     "An existing design.groupStop needs no actions entry. "
                     "Only if manual all-stop is requested, use design.groupStop or the explicit action and rule.")
    elif str(error).startswith("Set cycle.actions for every design action"):
        hints.append("Only non-pair buttons need [ID,title] in their page's design.actions "
                     "and a rule with the identical ID in cycle.actions. Use [clear, title], clear, cmd_clear(s), never clearBtn. Keep pairs unchanged.")
    if "Shorten caption or enlarge region:" in str(error) and str(error).endswith("_caption"):
        field = str(error).rsplit(": ",1)[-1].removesuffix("_caption")
        cycle = spec.get("cycle")
        rows = cycle.get("localPoints") if isinstance(cycle, dict) else None
        for i, row in enumerate(rows if isinstance(rows, list) else []):
            if isinstance(row, list) and row[:1] == [field]:
                hints.append(f"Check cycle.localPoints[{i}][1] for {field}. Pairs use this caption "
                             "for the lamp or LCD, separate from the unit title. Keep IDs and bindings.")
                break
    if gallery_error:
        pages = spec.get("pages")
        designs = [(i, item["design"]) for i, item in enumerate(pages if isinstance(pages, list) else ())
                   if isinstance(item, dict) and isinstance(item.get("design"), dict)]
        slots = [f"pages[{i}].design.pairPictures[{key}]"
                 for i, design in designs if isinstance(design.get("pairPictures"), dict)
                 for key, value in design["pairPictures"].items()
                 if isinstance(key, str) and len(key) <= 48 and isinstance(value, dict) and "subject" in value]
        if slots:
            hints.append(", ".join(slots[:4]) + ": review only unresolved subjects. Use a fitting exact "
                         "subject or replace its object with a verified shortFileName. Preserve required images, "
                         "running fields and Lua. Report unresolved equipment instead of substituting.")
        if not slots or any(d.get("units") or d.get("stages") for _, d in designs):
            hints.append("subject is an exact equipment name. Put a verified filename directly in row[1], "
                         "never inside subject. For optional design.units images only use null instead. "
                         "Keep required images and stages, report unresolved subjects. Do not substitute unrelated equipment.")
    def check_id(value, path):
        try:
            identifier(value)
        except ValueError:
            hints.append(path + ": use [A-Za-z_][A-Za-z_0-9]{0,47}, e.g. Panel_01, no hyphens")
    check_id(spec.get("name"), "name")
    cycle = spec.get("cycle")
    if isinstance(cycle, dict) and not isinstance(cycle.get("actions", {}), dict):
        hints.append('Use "cycle":{"actions":{"reset":"guarded"}} for rules. Keep labels in '
                     'design.actions only. Do not include pair IDs or add a behaviors property.')
    if isinstance(cycle, dict) and isinstance(cycle.get("actions"), dict):
        rows = cycle.get("localPoints")
        local_rows = rows if isinstance(rows, list) else ()
        wrong = [str(key)[:48] for key, val in cycle["actions"].items()
                 if (isinstance(val, list) and "guarded" in val) or
                 (val == {"guarded": True} and not any(
                     isinstance(row, list) and row[:1] == ["guarded"] for row in local_rows))]
        if wrong:
            hints.append('cycle.actions (' + ', '.join(wrong[:6]) +
                         '): use "guarded" directly with cmd_ID(s), e.g. {"go":"guarded"}')
    pages = spec.get("pages")
    for index, item in enumerate(pages if isinstance(pages, list) else ()):
        if len(hints) >= 4:
            break
        if not isinstance(item, dict):
            continue
        path = f"pages[{index}]"
        if isinstance(item.get("page"), dict):
            check_id(item["page"].get("ui_code"), path+".page.ui_code")
        design = item.get("design")
        pairs = design.get("pairs") if isinstance(design, dict) else None
        if isinstance(pairs, list) and any(not isinstance(row, list) or len(row) not in _PAIR_LENGTHS for row in pairs):
            hints.append(path + '.design.pairs: each row needs both [startID,title] and [stopID,title]. '
                         'Keep each stop and --require-stop. Omit both IDs from cycle.actions.')
        if isinstance(pairs, list) and "Pair needs a distinct numeric" in str(error):
            hints.append(path + ".design.pairs: use localPoints numeric field names for readings, "
                         "never widget IDs. Check every pair against its own fields.")
        if isinstance(pairs, list) and "Summary fits" in str(error):
            hints.append(path + '.design.pairs already shows each running lamp. Remove redundant '
                         'metrics on this page only. Move each unit reading into its pair as a fifth '
                         'field name. Keep shared readings and other pages intact.')
        if (isinstance(design, dict) and design.get("units") and
                ("No verified static image." in str(error) or "metric ID per unit" in str(error))):
            hints.append(path + ".design.units: use existing metric IDs (numeric, BOOL respectively). "
                         "Without per-unit numbers use pairs for independent start/stop, or metrics/actions. "
                         "Retain shared readings and alarms.")
        if not isinstance(design, dict):
            continue
        if isinstance(cycle, dict) and isinstance(cycle.get("localPoints"), list):
            fields = {r[0]: r[2] for r in cycle["localPoints"]
                      if isinstance(r, list) and len(r) == 3 and isinstance(r[0], str)}
            rows = design.get("metrics")
            metrics = {r[0]: r[2] for r in rows if isinstance(r, list) and len(r) == 3
                       and isinstance(r[0], str) and isinstance(r[2], str)} if isinstance(rows, list) else {}
            unknown = [name for name in metrics.values() if name not in fields]
            if unknown:
                hints.append(path + ".design.metrics: undeclared localPoints fields " +
                             ", ".join(unknown[:4])[:160] + ". Check names and initialize new fields in Lua.")
            scene = design.get("scene")
            lamps = [key for key, field in metrics.items() if fields.get(field) == "BOOL"]
            if isinstance(scene, list) and any(
                    isinstance(row, list) and len(row) == 4 and isinstance(row[3], list)
                    and row[3] and row[3][0] not in lamps for row in scene):
                hints.append(path + ".design.scene: feedback needs this page's BOOL metric ID, "
                             "not the point name. " + (", ".join(
                                 key + " reads " + metrics[key] for key in lamps[:6])[:240]
                                 or "Declare a BOOL metric in this page first."))
        if "shareTotal" not in design:
            continue
        metrics, parts = design.get("metrics"), design.get("share")
        if isinstance(metrics, list) and len(metrics) > 1:
            hints.append(path + ".design.metrics: keep only the independent total named by shareTotal. "
                         "share already provides each value and percentage. Never label counts as percentages.")
        if (isinstance(metrics, list) and len(metrics) == 1 and isinstance(metrics[0], list)
                and len(metrics[0]) == 3 and isinstance(parts, list)
                and any(isinstance(row, list) and len(row)==2 and row[1]==metrics[0][2] for row in parts)):
            hints.append(path + ".design.metrics[0][2]: bind an independent sum point, "
                         "declare it and keep it equal to the sum of share components in Lua")
    return hints[:4]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path,
                        help="NEW child folder, e.g. ./NewPanel01. Never pass the workspace or mkdir this folder.")
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--spec", type=Path)
    inputs.add_argument("--reply", type=Path,
                        help="Reviewed local training draft as DSH .jsonl or complete final text")
    parser.add_argument("--reply-sha256", help="Require the reply file to match the reviewed bytes")
    shared = parser.add_mutually_exclusive_group()
    shared.add_argument("--shared-lua", type=Path,
                        help="Separate editable Lua source instead of an escaped sharedLua string")
    shared.add_argument("--shared-draft", type=Path,
                        help="Ordered sealed .lua parts from draft_parts.py bound to --source spec.json")
    parser.add_argument("--receipt", action="store_true",
                        help="Summarize checked pages, navigation, callbacks and bindings without another scan")
    parser.add_argument("--unique-pair-readings", action="store_true",
                        help="Flag duplicate pair feedback in same-page metrics only")
    parser.add_argument("--check-local", action="store_true",
                        help="Check literal s.field accesses against cycle.localPoints. Reserve s for state.")
    parser.add_argument("--check-batch", action="store_true",
                        help="Reject unassigned readings in self-contained local batch training projects")
    parser.add_argument("--process-checks", type=Path,
                        help="Run trusted local --shared-lua only against a JSON sequence before creation")
    parser.add_argument("--require-stages", metavar="PAGE",
                        help="Require a gallery process sequence on this page")
    parser.add_argument("--require-action", action="append", default=[], metavar="ID",
                        help="Require a unique design.actions ID and global handler. Repeat per action.")
    parser.add_argument("--require-independent", action="append", default=[], metavar="ID",
                        help="Require an explicit local cycle action that also works on lost feedback.")
    parser.add_argument("--require-stop", action="append", default=[], metavar="ID=FIELD",
                        help="Require a dedicated local button clearing exactly one running BOOL. Repeat per unit.")
    parser.add_argument("--require-metric", action="append", default=[], metavar="PAGE.ID=POINT",
                        help="Pin page.widget=pointId or require local feedback by role, e.g. "
                             "@pairs=active or @confirm=@runs. Repeat as needed.")
    parser.add_argument("--require-pair-pictures", action="store_true",
                        help="Require a system picture for every paired unit")
    parser.add_argument("--require-interlock", choices=("exclusive","parallel"),
                        help="Reject a missing or incorrect local group mode before saving")
    args = parser.parse_args()
    spec = digest = None
    try:
        if args.reply is not None:
            from local_draft import read_reply
            require(not (args.shared_lua or args.shared_draft), "Do not mix --reply with other Lua sources")
            args.check_local = args.unique_pair_readings = args.receipt = True
            spec, logic, digest = read_reply(args.reply, args.reply_sha256)
            spec["sharedLua"] = logic
        else:
            require(args.reply_sha256 is None, "Use --reply-sha256 only with --reply")
            spec = input_spec(args.spec, args.shared_lua, args.shared_draft)
        if args.require_interlock:
            cycle = spec.get("cycle") if isinstance(spec, dict) else None
            require(isinstance(cycle, dict) and cycle.get("interlock") == args.require_interlock,
                    "Expected cycle.interlock=" + args.require_interlock + " as requested")
        if args.require_stages is not None:
            code = identifier(args.require_stages)
            require(any(item["page"]["ui_code"] == code and item.get("design", {}).get("stages")
                        for item in spec["pages"]),
                    code + ': require design.stages with 2..5 [id, {"subject":"equipment"}, title, caption]')
        if args.require_pair_pictures:
            check_pair_pictures(spec)
        if args.unique_pair_readings:
            check_pair_readings(spec)
        if args.process_checks is not None:
            require(args.shared_lua is not None and args.reply is None,
                    "Use --process-checks only with a reviewed local --shared-lua file")
            require(not args.destination.exists(), "Destination exists. Do not replay. Review existing receipt.")
            from process_replay import replay
            checked = replay(spec, args.process_checks)
            args.require_action.extend(checked["actions"])
        result = create(spec, args.destination, required_actions=args.require_action,
                        required_independent=args.require_independent, required_metrics=args.require_metric,
                        check_batch=args.check_batch, receipt=args.receipt, check_local=args.check_local,
                        required_stops=args.require_stop)
        if args.reply is not None:
            result["replySha256"] = digest
        if args.process_checks is not None:
            result["processChecks"] = checked
    except (ValueError, TaskError, OSError, KeyError, TypeError, IndexError, RecursionError) as error:
        failure = dict(success=False, error=str(error)[:800])
        if digest:
            failure["replySha256"] = digest
            if args.require_action and len(args.require_action) <= 64 and all(
                    key.isascii() and key.isidentifier() and len(key) <= 64 for key in args.require_action):
                failure["requiredActions"] = args.require_action
        if args.receipt and (hints := _repair_hints(spec, error)):
            failure["fix"] = hints
        print(json.dumps(failure, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
