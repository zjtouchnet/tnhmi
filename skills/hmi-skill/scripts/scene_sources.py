"""Consolidate optional inventories and visual observations outside the HMI project."""
import argparse
from collections import Counter, defaultdict
import csv
from decimal import Decimal
import hashlib
import io
import json
import math
from pathlib import Path
import posixpath
import re
import sys
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile


FORMAT = "tn-scene-sources-v1"
MAX_BYTES = 32 * 1024 * 1024
MAX_OBJECTS = 10000
ALIASES = {
    "id": "code tag 编号 编码 位号 标识 对象编号 设备编号 设备编码 资产编号 产品编号 房间编号 房号",
    "name": "label 名称 名字 品名 对象名称 设备名称 产品名称 房间名称 资产名称",
    "area": "zone room location 区域 分区 所属区域 位置 房间 车间",
    "floor": "楼层",
    "kind": "type category 分类 种类 类别 类型 设备类型 产品类型",
    "model": "spec 型号 规格 规格型号 设备型号 产品型号",
    "brand": "manufacturer 品牌 厂家 制造商",
    "size": "dimensions 尺寸 外形尺寸",
    "color": "颜色 色彩",
    "description": "notes 描述 说明 备注",
    "product": "产品 关联产品",
    "process": "operation 工序 工艺 关联工序",
    "quantity": "count qty 数量 台数",
    "yaw": "偏航角",
    "position": "坐标", "x": "x坐标", "y": "y坐标", "z": "z坐标",
}
COLUMNS = {alias: field for field, aliases in ALIASES.items() for alias in [field, *aliases.split()]}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def vector(value, length):
    require(isinstance(value, list) and len(value) == length and
            all(type(v) in (int, float, str) and math.isfinite(float(v)) for v in value),
            f"Expected {length} finite coordinates")
    return [float(v) for v in value]


def general_number_styles(styles):
    # Borders, alignment and fonts do not change numeric values. A date,
    # percent or zero-padded tag must never become its underlying number.
    parents = styles.findall("{*}cellStyleXfs/{*}xf")
    general = set()
    for index, style in enumerate(styles.findall("{*}cellXfs/{*}xf")):
        if style.get("numFmtId", "0") != "0":
            continue
        parent = style.get("xfId")
        if parent is not None:
            if not re.fullmatch("[0-9]{1,8}", parent) or int(parent) >= len(parents):
                continue
            if parents[int(parent)].get("numFmtId", "0") != "0":
                continue
        general.add(str(index))
    return general


def worksheet_rows(sheet, strings, *, review=False, hidden=False, general=("0",)):
    # Use actual cell addresses. Empty cells are often absent from worksheet XML.
    for row in sheet.findall(".//{*}sheetData/{*}row"):
        values = {}
        if review:
            issues = set()
            seen = set()
            if hidden or row.get("hidden", "0") not in ("0", "false"):
                issues.add("hidden")
        for cell in row.findall("{*}c"):
            ref = re.fullmatch(r"([A-Z]+)[0-9]+", cell.get("r", ""))
            require(ref, "Missing Excel cell reference")
            kind = cell.get("t")
            if review:
                require(ref[1] not in seen and cell.get("r") == ref[1] + row.get("r", ""),
                        "Inconsistent Excel cell references")
                seen.add(ref[1])
                if cell.find("{*}f") is not None or kind not in (None, "n", "s", "inlineStr"):
                    issues.add("nonLiteralCell")
                    continue
                if kind in (None, "n") and cell.get("s", "0") not in general and cell.findtext("{*}v"):
                    issues.add("formattedNumber")
            value = cell.findtext("{*}v") or ""
            if kind == "s":
                require(value.isdigit() and int(value) < len(strings), "Invalid Excel shared string")
                value = strings[int(value)]
            elif kind == "inlineStr":
                value = "".join(t.text or "" for t in cell.iterfind(".//{*}t"))
            require(kind != "e" and (cell.find("{*}f") is None or value),
                    f"Excel {cell.get('r')}: export calculated values before importing")
            if value.strip():
                values[ref[1]] = value.strip()
        if review:
            if values or issues - {"hidden"}:
                yield int(row.get("r")), values, sorted(issues)
        elif values:
            yield int(row.get("r")), values


def worksheets(path, *, review=False, selected=None, index_only=False):
    with ZipFile(path) as archive:
        require(sum(i.file_size for i in archive.infolist()) <= MAX_BYTES, "Workbook too large")

        def xml(name):
            data = archive.read(name)
            require(b"<!DOCTYPE" not in data, "Unexpected Excel DTD")
            return ET.fromstring(data)

        general = ("0",)
        if review and not index_only and "xl/styles.xml" in archive.namelist():
            general = general_number_styles(xml("xl/styles.xml"))
        strings = []
        if not index_only and "xl/sharedStrings.xml" in archive.namelist():
            strings = ["".join(t.text or "" for t in item.iterfind(".//{*}t"))
                       for item in xml("xl/sharedStrings.xml").findall("{*}si")]
        links = {link.get("Id"): link.get("Target") for link in xml("xl/_rels/workbook.xml.rels")
                 if link.get("Type", "").endswith("/worksheet") and link.get("TargetMode") != "External"}
        sheets = xml("xl/workbook.xml").findall(".//{*}sheet")
        names = [s.get("name", "") for s in sheets]
        require(all(names) and len({n.casefold() for n in names}) == len(names), "Invalid or duplicate worksheet")
        if selected is not None:
            require(selected in names, "Select an exact worksheet name")
        for sheet, name in zip(sheets, names):
            if selected is not None and selected != name:
                continue
            rid = next((v for k, v in sheet.items() if k.endswith("}id")), None)
            if rid in links:
                target = posixpath.normpath(posixpath.join("xl", links[rid])).lstrip("/")
                hidden = sheet.get("state", "visible") != "visible"
                require(selected is None or not hidden, "Cannot select a hidden worksheet")
                rows = None if index_only else worksheet_rows(
                    xml(target), strings, review=review, hidden=hidden, general=general)
                yield name, hidden, rows
            elif selected is not None:
                raise ValueError("Missing or unsupported worksheet link")


def csv_rows(path):
    data = path.read_bytes()
    try:
        content = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        content = data.decode("gb18030")
    reader = csv.reader(io.StringIO(content, newline=""), strict=True)
    for line in reader:
        if any(v.strip() for v in line):
            yield reader.line_num, {i: v.strip() for i, v in enumerate(line) if v.strip()}


PIPE_COLUMNS = {alias.casefold(): field for field, aliases in {
    "line": ("管线编号", "line_id"), "start": ("起点位号", "from_tag"), "end": ("终点位号", "to_tag"),
    "outlet": ("起点管口", "from_port"), "inlet": ("终点管口", "to_port"), "dn": ("公称直径", "DN")
}.items() for alias in aliases}
PIPE_REQUIRED = {"line", "start", "end"}


def pipe_table(path, sheet):
    """Read literal, direct point-to-point lines only. Never execute spreadsheet contents."""
    require(path.stat().st_size <= MAX_BYTES, "Pipe table too large")
    if path.suffix.lower() == ".csv":
        require(sheet == "CSV", "Use CSV for a standalone line list")
        rows = ((number, cells, []) for number, cells in csv_rows(path))
    else:
        require(path.suffix.lower() == ".xlsx", "Use one XLSX or CSV pipe table")
        found = [r for _, _, r in worksheets(path, review=True, selected=sheet)]
        require(len(found) == 1, "Select one exact pipe worksheet name")
        rows = found[0]
    headers, lines, used = {}, [], set()
    for number, cells, issues in rows:
        where = f"{path.name}/{sheet}:{number}"
        require(not issues, f"{where}: check hidden, formatted or non-literal cells {issues}")
        if not headers:
            headers = {key: PIPE_COLUMNS.get(value.casefold()) for key, value in cells.items()}
            names = set(headers.values())
            require(PIPE_REQUIRED <= names and None not in names and len(names) == len(headers),
                    f"{where}: expected line_id, from_tag, to_tag and optional from_port, to_port, DN")
            continue
        require(len(lines) < 200, "Split the pipe table into sets of at most 200 lines")
        require(cells.keys() <= headers.keys(), f"{where}: unexpected column")
        entry = {headers[key]: value for key, value in cells.items()}
        require(PIPE_REQUIRED <= entry.keys() and all(v.isprintable() and len(v) <= 128 for v in entry.values()),
                f"{where}: incomplete or invalid line")
        require(re.fullmatch(r"[a-zA-Z0-9_-]{1,44}", entry["line"]) and entry["line"] not in used,
                f"{where}: invalid or duplicate line ID")
        used.add(entry["line"])
        require(entry["start"] != entry["end"], f"{where}: same equipment at both ends")
        if "dn" in entry:
            match = re.fullmatch(r"(?:DN\s*)?([1-9][0-9]{0,4})", entry["dn"], re.I)
            require(match, f"{where}: invalid DN")
            entry["dn"] = int(match[1])
        lines.append(dict(row=number, **entry))
    require(lines, "Empty pipe table")
    return dict(success=True, pipeTable=dict(file=path.name, sheet=sheet, lines=lines))


LENGTH_METRES = {"in": .0254, "ft": .3048, "mm": .001, "cm": .01, "m": 1}
AXIS_UNITS = {**LENGTH_METRES, "米": 1, "毫米": .001, "厘米": .01, "英寸": .0254, "英尺": .3048}


def metres(value, scale):
    # Convert once in decimal so 1001 mm and 1.001 m agree exactly. Do not
    # introduce a proximity tolerance for independent surveyed positions.
    return value if scale == 1 else float(Decimal(str(value)) * Decimal(str(scale)))


def coordinate_columns(headers):
    axes = {}
    for key, label in headers.items():
        column = label.lower().replace("（", "(").replace("）", ")")
        match = re.fullmatch(r"([xyz])(?:\s*坐标)?\s*(?:\(([^()]*)\))?", column)
        if not match:
            continue
        axis = match[1]
        unit = match[2].strip() if match[2] is not None else None
        require(unit is None or unit in AXIS_UNITS, f"Unsupported coordinate unit: {label}")
        require(axis not in axes, f"Duplicate coordinate column: {label}")
        axes[axis] = key, unit
    units = {unit for _, unit in axes.values()}
    require(None not in units or all(AXIS_UNITS.get(u, 1) == 1 for u in units),
            "Specify the unit on every coordinate column when using non-metre units")
    unit_keys = [k for k, label in headers.items() if label.lower() in ("坐标单位", "coordinate_unit")]
    require(len(unit_keys) <= 1, "Duplicate coordinate unit column")
    return axes, next(iter(unit_keys), None)


def table_rows(path, warnings, selected=None, sources=None, *, review=False):
    sheets = (worksheets(path, selected=selected, review=review or selected is not None)
              if path.suffix.lower() == ".xlsx" else [("", False, csv_rows(path))])
    for sheet, hidden, rows in sheets:
        headers = {}
        pipe_list = False
        count = 0
        for row, cells, *issues in rows:
            if issues and issues[0]:
                if hidden and selected is None and issues[0] == ["hidden"]:
                    if not headers:
                        warnings.append(f"{path.name}/{sheet}: hidden worksheet")
                else:
                    raise ValueError(f"{sheet}:{row}: check hidden, formatted or non-literal cells {issues[0]}")
            if not headers:
                if (PIPE_REQUIRED <= {PIPE_COLUMNS.get(v.casefold()) for v in cells.values()}
                        and not any(COLUMNS.get(v.lower()) in ("id", "name") for v in cells.values())):
                    # Companion worksheet is read separately, only on an explicit pipe request.
                    pipe_list = True
                    break
                if any(COLUMNS.get(value.lower()) in ("id", "name") for value in cells.values()):
                    headers = cells
                    axes, unit_key = coordinate_columns(headers)
                    require(len(headers) == len(set(headers.values())), f"{sheet}: duplicate column")
                continue
            data = {headers[k]: v for k, v in cells.items() if k in headers}
            if not any(COLUMNS.get(k.lower()) in ("name", "id") for k in data):
                warnings.append(f"{path.name}/{sheet}:{row}: skipped row without name or id")
                continue
            count += 1
            source = {"file": path.name, "sheet": sheet, "row": row}
            row_unit = str(cells.get(unit_key, "")).strip().lower()
            if unit_key is not None:
                require(not row_unit or row_unit in AXIS_UNITS, f"{sheet}:{row}: unsupported coordinate unit")
                for label in list(data):
                    if COLUMNS.get(label.lower()) == "position":
                        require(row_unit, f"{sheet}:{row}: missing coordinate unit")
                        data[label] = [metres(n, AXIS_UNITS[row_unit]) for n in vector(json.loads(data[label]), 3)]
                        source["coordinateUnits"] = {"position": row_unit}
            for axis, (key, unit) in axes.items():
                if key not in cells:
                    continue
                require(not (row_unit and unit) or AXIS_UNITS[row_unit] == AXIS_UNITS[unit],
                        f"{sheet}:{row}: conflicting units for {axis}")
                unit = unit or row_unit
                require(unit_key is None or unit, f"{sheet}:{row}: missing coordinate unit for {axis}")
                value = data.pop(headers[key])
                if unit:
                    source.setdefault("coordinateUnits", {})[axis] = unit
                    value = metres(vector([value], 1)[0], AXIS_UNITS[unit])
                data[axis] = value
            yield source, data
        if selected is not None:
            require(count, f"{sheet}: no equipment rows in selected worksheet")
        if count and sheet and sources is not None:
            sources.append(dict(file=path.name, sheet=sheet, hidden=hidden, rows=count))
        if not headers and not pipe_list:
            warnings.append(f"{path.name}/{sheet}: skipped sheet without name or id header")


def calibrate(spec):
    """Fit only the first pair. Keep all later landmarks independent for validation."""
    if "anchors" not in spec:
        u0, v0 = vector(spec["origin"], 2)
        sx, sz = vector(spec["scale"], 2)
        x0, z0 = vector(spec.get("offset", [0, 0]), 2)
        require(sx and sz, "Calibration scale cannot be zero")
        return lambda u, v: [x0 + (u-u0)*sx, 0, z0 + (v-v0)*sz]

    require(not {"origin", "scale", "offset"}.intersection(spec), "Use one calibration method per image")
    anchors = spec["anchors"]
    require(isinstance(anchors, list) and len(anchors) >= 2, "Expected two or more calibration anchors")
    tolerance = spec.get("tolerance", 0.1)
    require(type(tolerance) in (int, float) and math.isfinite(tolerance) and tolerance >= 0,
            "Expected a nonnegative calibration tolerance")
    points = [(complex(*vector(a["pixel"], 2)), complex(*vector(a["xz"], 2))) for a in anchors]
    (p0, w0), (p1, w1) = points[:2]
    require(p0 != p1 and w0 != w1, "Calibration anchors must be distinct")
    # Multiplication by a complex ratio applies a uniform scale and rotation.
    ratio = (w1-w0) / (p1-p0)
    require(math.isfinite(abs(ratio)) and ratio != 0, "Invalid calibration transform")

    def project(pixel):
        return w0 + (pixel-p0)*ratio

    def position(u, v):
        world = project(complex(u, v))
        return [round(world.real, 9), 0, round(world.imag, 9)]

    spec["residuals"] = [round(abs(project(pixel)-world), 9) for pixel, world in points[2:]]
    if any(error > tolerance for error in spec["residuals"]):
        return None
    return position


def perspective_frame(points):
    """Coordinates in the projective frame of four ordered, convex corners."""
    a, b, c, d = points
    edges = list(zip(points, (b, c, d, a)))

    def cross(u, v):
        return (u.conjugate() * v).imag

    turns = [cross(q-p, r-q) for (p, q), r in zip(edges, (c, d, a, b))]
    eps = 1e-9 * max(abs(q-p) for p, q in edges)**2
    require(min(turns) > eps or max(turns) < -eps, "Use four well-separated corners in perimeter order")

    def inside(p):
        sign = 1 if turns[0] > 0 else -1
        return all(sign * cross(v-u, p-u) >= -eps for u, v in edges)

    def weights(p):
        return (cross(b-p, c-p), cross(c-p, a-p), cross(a-p, b-p))

    return weights, weights(d), inside


def ground_projection(spec, measured, group):
    require(not {"origin", "scale", "offset"}.intersection(spec), "Use one calibration method per image")
    anchors = spec.get("anchors")
    require(isinstance(anchors, list) and 5 <= len(anchors) <= 64,
            "Use four ground corners and at least one independent check point")
    tolerance = spec.get("tolerance", .1)
    require(type(tolerance) in (int, float) and math.isfinite(tolerance) and tolerance >= 0,
            "Expected a nonnegative calibration tolerance")
    heights = set(vector([spec["height"]], 1)) if "height" in spec else set()
    by_id = defaultdict(list)
    for row in group:
        if "id" in row["fields"]:
            by_id[row["fields"]["id"]].append(row)
    pixels, world = [], []
    for anchor in anchors:
        require(isinstance(anchor, dict) and ("xz" in anchor) != ("id" in anchor),
                "Each ground landmark needs either xz or an equipment ID")
        if "id" in anchor:
            code = anchor["id"]
            require(isinstance(code, str) and code in measured, f"Missing or ambiguous ground landmark: {code}")
            x, y, z = measured[code]
            heights.add(y)
            anchor["resolvedXZ"] = [x, z]
            if "pixel" not in anchor:
                matches = by_id[code]
                require(len(matches) == 1 and "pixel" in matches[0], f"Missing or ambiguous image point: {code}")
                anchor["pixel"] = matches[0]["pixel"]
        pixels.append(complex(*vector(anchor.get("pixel"), 2)))
        world.append(complex(*vector(anchor.get("xz", anchor.get("resolvedXZ")), 2)))
    require(len(heights) <= 1, "Ground landmarks must have the same elevation")
    require(len(set(pixels)) == len(set(world)) == len(anchors), "Ground landmarks must be distinct")
    spec["height"] = next(iter(heights), 0)
    weights, pixel_d, inside = perspective_frame(pixels[:4])
    _, world_d, _ = perspective_frame(world[:4])
    # A planar perspective map is diagonal in barycentric coordinates of
    # the first three corners. The fourth fixes the three scale factors.
    factors = [a/b for a, b in zip(world_d, pixel_d)]

    def project(pixel):
        if not inside(pixel):
            return None
        values = [w*k for w, k in zip(weights(pixel), factors)]
        total = sum(values)
        require(abs(total) > 1e-12 * sum(map(abs, values)), "Unstable perspective calibration")
        point = sum(w*q for w, q in zip(values, world[:3])) / total
        require(math.isfinite(abs(point)), "Invalid ground projection")
        return point

    errors = []
    for p, q in zip(pixels[4:], world[4:]):
        predicted = project(p)
        require(predicted is not None, "Check landmarks must lie inside the ground corners")
        errors.append(round(abs(predicted-q), 9))
    spec["residuals"] = errors
    return project if max(errors) <= tolerance else None


def align_dxf(rows, anchors, tolerance):
    """Register one plan against explicit table measurements. No scale or tilt fit."""
    require(3 <= len(anchors) <= 16 and len(set(anchors)) == len(anchors) and
            all(s.isprintable() and s.strip() == s and 1 <= len(s) <= 128 for s in anchors),
            "DXF alignment needs 3..16 distinct tags (origin, axis, independent checks)")
    require(tolerance is not None and math.isfinite(tolerance) and tolerance > 0,
            "Supply a positive DXF tolerance in metres")
    cad, table = defaultdict(list), defaultdict(list)
    for row in rows:
        tag = row["fields"].get("id")
        if "block" in row or "textAnchor" in row:
            cad[tag].append(row)
        elif tag and "sheet" in row:
            table[tag].append(row["fields"])

    def measured(tag):
        items = table.get(tag, [])
        if len(items) == 1 and items[0].get("quantity", 1) == 1:
            return items[0].get("position")

    for tag in anchors:
        require(len(cad.get(tag, [])) == 1 and measured(tag) is not None,
                f"DXF anchor {tag} requires one CAD position and one measured table row")

    def horizontal(p):
        return complex(p[0], p[2])

    points = [cad[tag][0]["fields"]["position"] for tag in anchors]
    start, target = points[0], measured(anchors[0])
    axis = horizontal(points[1]) - horizontal(start)
    reference = horizontal(measured(anchors[1])) - horizontal(target)
    require(min(abs(axis), abs(reference)) > 2 * tolerance, "DXF alignment axis too short")
    direction = axis / abs(axis)
    require(any(abs(((horizontal(p) - horizontal(start)) * direction.conjugate()).imag)
                > 2 * tolerance for p in points[2:]), "DXF needs an independent off-axis check")
    rotation = (reference / abs(reference)) * direction.conjugate()
    delta = -math.degrees(math.atan2(rotation.imag, rotation.real))

    def transform(p):
        xz = horizontal(target) + (horizontal(p) - horizontal(start)) * rotation
        return vector([round(v, 10) for v in (xz.real, p[1] - start[1] + target[1], xz.imag)], 3)

    errors = [math.dist(transform(p), measured(tag)) for tag, p in zip(anchors, points)]
    for tag, distance in zip(anchors, errors):
        require(distance <= tolerance, f"DXF anchor {tag} residual {distance:.6g} m exceeds tolerance")
    count = 0
    for tag, entries in cad.items():
        surveyed = measured(tag) if len(entries) == 1 else None
        for row in entries:
            fields = row["fields"]
            aligned = transform(fields["position"])
            row.update(cadPosition=fields["position"], alignedPosition=aligned)
            fields["position"] = aligned
            if "yaw" in fields:
                row["cadYaw"] = fields["yaw"]
                fields["yaw"] = round((fields["yaw"] + delta) % 360, 10) % 360
            if surveyed is not None:
                row["alignmentResidual"] = math.dist(aligned, surveyed)
                if row["alignmentResidual"] <= tolerance:
                    fields["position"] = surveyed
            count += 1
    return dict(file=cad[anchors[0]][0]["file"], anchors=anchors, tolerance=tolerance,
                maxCheckError=max(errors), yawDelta=delta, count=count)


def locate_photos(rows):
    # Defer until all files have been read. Never derive a control point from
    # another image, an inferred layout or an earlier edit of this inventory.
    views = defaultdict(list)
    for row in rows:
        spec = row.get("calibration")
        if spec and spec.get("method") == "perspective":
            views[id(spec)].append(row)
    if not views:
        return
    survey = defaultdict(list)
    for row in rows:
        code = row["fields"].get("id")
        if code and ("sheet" in row or "block" in row or "textAnchor" in row):
            survey[code].append(row)
    measured = {}
    for code, entries in survey.items():
        origins = {(r["file"], r.get("sheet")) for r in entries}
        fields = [r["fields"] for r in entries]
        positions = {tuple(f["position"]) for f in fields if "position" in f}
        if (len(origins) == len(entries) and len(positions) == 1
                and len({f["area"] for f in fields if "area" in f}) <= 1
                and all(f.get("quantity", 1) == 1 for f in fields)):
            measured[code] = positions.pop()
    for group in views.values():
        spec = group[0]["calibration"]
        try:
            project = ground_projection(spec, measured, group)
        except (OverflowError, ValueError) as error:
            raise ValueError(f"{group[0]['file']}/{group[0]['image']}: {error}") from error
        for row in group:
            if project is None:
                row["calibrationResidual"] = True
                continue
            if "pixel" not in row:
                continue
            point = project(complex(*row["pixel"]))
            if point is None:
                row["outsideCalibration"] = True
                continue
            position = [round(point.real, 9), spec["height"], round(point.imag, 9)]
            row["projectedPosition"] = position
            fields = row["fields"]
            prior = fields.get("position", measured.get(fields.get("id")))
            if prior is not None:
                row["positionResidual"] = round(math.dist(prior, position), 9)
                if row["positionResidual"] <= spec.get("tolerance", .1):
                    continue
                if "position" in fields:
                    row["calibrationResidual"] = True
                    continue
            fields["position"] = position


def visual_rows(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    require(isinstance(data, dict) and "format" not in data, "Use --previous for a saved inventory")
    images = data.get("images", [])
    require(isinstance(images, list), "Expected images array")
    for group in [data, *images]:
        require(isinstance(group, dict), "Expected image object")
        source = {"file": path.name}
        calibration = group.get("calibration")
        if group is not data:
            require(isinstance(group.get("image"), str) and group["image"].strip(), "Missing image label")
            source["image"] = group["image"]
        project = None
        if calibration is not None:
            require(isinstance(calibration, dict), "Expected calibration object")
            source["calibration"] = calibration
            if calibration.get("method") == "perspective":
                require("image" in source, "Specify an image for perspective calibration")
            else:
                project = calibrate(calibration)
                if project is None:
                    source["calibrationResidual"] = True
        objects = group.get("objects", [])
        require(isinstance(objects, list), "Expected objects array")
        for row, item in enumerate(objects, 1):
            require(isinstance(item, dict), "Expected object record")
            item = item.copy()
            for field in ("area", "floor"):
                if field in group:
                    item.setdefault(field, group[field])
            evidence = dict(source, row=row)
            if "confidence" in item:
                score = item.pop("confidence")
                require(type(score) in (int, float) and 0 <= score <= 1, "Confidence outside 0..1")
                evidence["confidence"] = score
            if "box" in item:
                left, top, right, bottom = evidence["box"] = vector(item.pop("box"), 4)
                require(left < right and top < bottom, "Invalid image box")
            if "pixel" in item:
                u, v = evidence["pixel"] = vector(item.pop("pixel"), 2)
                if calibration is not None and project is not None:
                    item.setdefault("position", project(u, v))
            yield evidence, item


def dxf_section(pairs):
    # Group 2 also occurs in HEADER variables such as $DIMBLK.
    return next((value.upper() for code, value in pairs if code == 2), None)


def dxf_encoding(path):
    # Inspect only the first record. Read-ahead can already contain legacy
    # Chinese text, so defer strict decoding until the actual import.
    with path.open("rb") as stream:
        if stream.read(3) == b"\xef\xbb\xbf":
            return "utf-8-sig"
    kind, pairs = next(dxf_records(path, errors="surrogateescape"), (None, []))
    if kind == "SECTION" and dxf_section(pairs) == "HEADER":
        variables = {}
        for i, (code, name) in enumerate(pairs):
            if code == 9 and name in ("$ACADVER", "$DWGCODEPAGE"):
                expected = 1 if name == "$ACADVER" else 3
                require(i + 1 < len(pairs) and pairs[i+1][0] == expected and name not in variables,
                        "Invalid DXF header variable: " + name)
                variables[name] = pairs[i+1][1].upper()
        # R2007 and later use UTF-8 even when an old ANSI code page remains.
        version = variables.get("$ACADVER", "")
        if variables.get("$DWGCODEPAGE") == "ANSI_936" and (
                not version or (re.fullmatch(r"AC\d{4}", version) and version < "AC1021")):
            return "gbk"
    return "utf-8-sig"


def dxf_text(value):
    prefix = "\\U+"
    if prefix not in value:
        return value
    result = re.sub(re.escape(prefix) + r"([0-9A-Fa-f]{4})", lambda m: chr(int(m[1], 16)), value)
    require(not re.search(r"[\x00-\x1f\x7f\ud800-\udfff]", result), "Invalid DXF name escape")
    return result


def dxf_records(path, encoding="utf-8-sig", errors="strict"):
    with path.open(encoding=encoding, errors=errors) as stream:
        kind, values = None, []
        for line, key in enumerate(stream, 1):
            require(line <= 1000000, "Too many DXF pairs")
            raw = stream.readline()
            require(raw and len(raw) <= 65536, "Invalid DXF pair")
            code, value = int(key), raw.strip()
            if code == 0:
                if kind is not None:
                    yield kind, values
                kind, values = value.upper(), []
                if kind == "EOF":
                    return
            elif kind is not None:
                require(len(values) < 65536, "DXF record too large")
                values.append((code, value))
    raise ValueError("Incomplete text DXF")


def dxf_position(fields, parents, scale):
    # Work in CAD coordinates from the tagged INSERT out to model space.
    def point(record):
        return vector([record[10], record[20], record.get(30, 0)], 3)

    x, y, z = point(fields)
    yaw, = vector([fields.get(50, 0)], 1)
    for insert, base in reversed(parents):
        bx, by, bz = point(base)
        tx, ty, tz = point(insert)
        angle, sx, sy, sz = vector([insert.get(k, 0 if k == 50 else 1) for k in (50, 41, 42, 43)], 4)
        require(sx == sy and sx > 0 and sz > 0, "Unsupported DXF assembly scale: " + insert[2])
        theta = math.radians(angle)
        c, s = math.cos(theta), math.sin(theta)
        dx, dy = x - bx, y - by
        x = tx + sx * (c * dx - s * dy)
        y = ty + sx * (s * dx + c * dy)
        z = tz + sz * (z - bz)
        yaw += angle
    position = [metres(n, scale) for n in (x, z, -y)]
    if parents:
        # Remove rotation noise before comparing CAD with measured table values.
        position = [round(v, 12) for v in position]
        yaw = round(yaw % 360, 10) % 360
    return position, yaw


def dxf_text_anchor(kind, fields):
    # Only explicit label anchors. Never infer equipment yaw from a text baseline.
    label = dxf_text(fields.get(1, ""))
    require(1 <= len(label) <= 128 and label.isprintable() and 3 not in fields and
            not any(c in label for c in ("\\", "{", "}", "%%", "%<")),
            "Expected a single plain equipment tag on the selected DXF layer")
    require(all(float(fields.get(k, v)) == v for k, v in ((210, 0), (220, 0), (230, 1), (60, 0))),
            "Expected visible DXF text on the XY plane: " + label)
    offset = 0
    if kind == "TEXT":
        h, v = int(fields.get(72, 0)), int(fields.get(73, 0))
        require((h in (0, 1, 2) and v in range(4)) or (h == 4 and v == 0),
                "Unsupported DXF text justification: " + label)
        if h or v:
            offset = 1
    require(10 + offset in fields and 20 + offset in fields, "Missing DXF text anchor: " + label)
    return label, {k: fields.get(k + offset, 0) for k in (10, 20, 30)}


def dxf_rows(path, tag, units, warnings, text_layer=None, *, block_layer=None, index=None):
    # Both inspection and import walk the same model-space instances, including
    # layer 0 children that inherit their containing INSERT's layer.
    listing = index is not None
    layers, disabled = {}, set()
    codes = {1: "in", 2: "ft", 4: "mm", 5: "cm", 6: "m"}
    section, count, skipped = None, 0, 0
    blocks, roots, children = {}, [], None
    require(tag.strip(), "Specify a DXF attribute tag for the equipment ID")
    records = dxf_records(path, dxf_encoding(path))
    for kind, pairs in records:
        if kind == "SECTION":
            section = dxf_section(pairs)
            if section == "HEADER":
                for i, pair in enumerate(pairs):
                    if pair != (9, "$INSUNITS"):
                        continue
                    require(i+1 < len(pairs) and pairs[i+1][0] == 70, "Invalid DXF units")
                    code = int(pairs[i+1][1])
                    if code:
                        require(code in codes and units in (None, codes[code]), "Unsupported or conflicting DXF units")
                        units = codes[code]
            continue
        if kind == "ENDSEC":
            require(children is None, "Missing DXF ENDBLK")
            section = None
        if section == "TABLES" and kind == "LAYER":
            layer = dict(pairs)
            if int(layer.get(62, 7)) < 0 or int(layer.get(70, 0)) & 1:
                disabled.add(dxf_text(layer[2]).casefold())
            continue
        text = (listing or text_layer is not None) and kind in ("TEXT", "MTEXT")
        if section not in ("BLOCKS", "ENTITIES") or not (text or kind in ("BLOCK", "ENDBLK", "INSERT")):
            continue
        fields = {k: dxf_text(v) if k in (2, 8) else v for k, v in pairs}
        if section == "BLOCKS" and kind == "BLOCK":
            key = fields[2].casefold()
            require(key and key not in blocks and children is None, "Invalid or duplicate DXF block: " + key)
            children = []
            blocks[key] = fields, children
            continue
        if section == "BLOCKS" and kind == "ENDBLK":
            require(children is not None, "Unexpected DXF ENDBLK")
            children = None
            continue
        if not text and kind != "INSERT":
            continue
        tags = []
        if not text and int(fields.get(66, 0)) == 1:
            for entity, attrs in records:
                if entity == "SEQEND":
                    break
                require(entity == "ATTRIB", "Missing DXF SEQEND")
                attr = dict(attrs)
                if listing:
                    name = dxf_text(attr.get(2, ""))
                    if name and attr.get(1):
                        require(len(name) <= 255 and name.isprintable(), "Invalid DXF attribute name")
                        tags.append(name)
                elif text_layer is None and dxf_text(attr.get(2, "")).casefold() == tag.casefold():
                    tags.append(dxf_text(attr.get(1, "")))
            else:
                raise ValueError("Incomplete DXF attributes")
        if listing:
            tags = set(tags)
            require(len(tags) <= 512, "Too many DXF attributes to list")
        if int(fields.get(67, 0)) != 0:
            if block_layer is None and not listing:
                skipped += 1
            continue
        target = roots if section == "ENTITIES" else children
        require(target is not None, "DXF INSERT outside block")
        target.append((fields, tags, kind))

    require(children is None, "Missing DXF ENDBLK")
    # Only expand definitions reached from model space. Count all visits,
    # including untagged references, to bound repeated assembly expansion.
    visits = 0
    external = 0

    hidden_count = attributes = 0

    def walk(entries, parents=(), layer="0", parent_hidden=False):
        nonlocal count, skipped, visits, external, hidden_count, attributes
        for fields, tags, kind in entries:
            visits += 1
            require(visits <= 100000, "Too many expanded DXF blocks")
            effective = fields.get(8, "0")
            if effective == "0":
                effective = layer
            text = kind != "INSERT"
            hidden = parent_hidden or int(fields.get(60, 0)) != 0 or effective.casefold() in disabled
            if listing:
                if hidden:
                    hidden_count += 1
                else:
                    require(0 < len(effective) <= 255 and effective.isprintable(), "Invalid DXF layer name")
                    row = layers.setdefault(effective, dict(layer=effective, blocks=0, texts=0, attributes=Counter()))
                    row["texts" if text else "blocks"] += 1
                    names = row["attributes"]
                    previously = len(names)
                    names.update(tags)
                    attributes += len(names) - previously
                    require(len(layers) <= 256 and attributes <= 512, "Too many DXF layers or attributes to list")
                if text:
                    continue
            elif text and effective != text_layer:
                continue
            elif text or (tags and block_layer in (None, effective)):
                require(not hidden, "Hidden DXF equipment anchor on layer " + effective)
                require(units in LENGTH_METRES, "DXF units missing, supply --dxf-unit")
                evidence = dict(file=path.name, layer=effective, handle=fields.get(5), units=units)
                if text:
                    label, anchor = dxf_text_anchor(kind, fields)
                    evidence["textAnchor"] = kind
                else:
                    require(len(tags) == 1 and tags[0], "Missing or ambiguous DXF equipment ID")
                    label, anchor = tags[0], fields
                    evidence["block"] = fields[2]
                    require(all(float(fields.get(k, 1)) == 1 for k in (41,42,43)),
                            "Use unscaled DXF equipment blocks: " + label)
                for item in [anchor, *(ref for ref, _ in parents)]:
                    require(all(float(item.get(k, v)) == v for k, v in
                                ((70,1),(71,1),(210,0),(220,0),(230,1))),
                            "Use individual DXF blocks on the XY plane: " + label)
                position, yaw = dxf_position(anchor, parents, LENGTH_METRES[units])
                if parents:
                    evidence["parents"] = [dict(block=ref[2], handle=ref.get(5)) for ref, _ in parents]
                count += 1
                if text:
                    yield evidence, dict(id=label, position=position)
                    continue
                yield evidence, dict(id=label, position=position, yaw=yaw)

            name = fields[2]
            key = name.casefold()
            base, nested = blocks.get(key, ({}, []))
            if int(base.get(70, 0)) & (4 | 8 | 16):
                external += 1
            elif nested:
                require(len(parents) < 16, "Too many nested DXF blocks")
                require(all(ref[2].casefold() != key for ref, _ in parents), "Circular DXF block: " + name)
                yield from walk(nested, parents + ((fields, base),), effective, hidden)
            elif not tags and not listing and block_layer in (None, effective):
                skipped += 1

    yield from walk(roots)
    if listing:
        index.update(unit=units, layers=[layers[k] for k in sorted(layers)],
                     hiddenCount=hidden_count, externalCount=external)
        return
    if external:
        warnings.append(f"{path.name}: did not expand {external} external block references")
    if text_layer is not None:
        require(count, "No model-space equipment text on layer " + text_layer)
    else:
        require(count, "No model-space INSERT with attribute " + tag +
                (" on layer " + block_layer if block_layer else ""))
    if skipped and text_layer is None:
        warnings.append(f"{path.name}: skipped {skipped} untagged or paper-space blocks")


def observation(source, row):
    fields, extra = {}, {}
    # A product named alongside another object is its explicit association.
    primary = {COLUMNS.get(k.strip().lower()) for k in row if k not in ("产品名称", "产品编号")}
    for key, value in row.items():
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        name = COLUMNS.get(key.strip().lower())
        if key == "产品名称" and "name" in primary:
            name = "product"
        if key == "产品编号" and "id" in primary:
            name = None
        if not name:
            extra[key] = value
            continue
        require(name not in fields, f"Duplicate field {name}")
        if name == "position" or (name == "size" and isinstance(value, list)):
            fields[name] = vector(json.loads(value) if isinstance(value, str) else value, 3)
        elif name == "yaw":
            fields[name] = vector([value], 1)[0]
        elif name == "quantity":
            require(str(value).isdigit() and 1 <= int(value) <= 512, "Quantity must be 1..512")
            fields[name] = int(value)
        else:
            require(type(value) in (str, float, int) and len(str(value)) <= 4096, f"Invalid {name}")
            fields[name] = str(value).strip()
    if any(k in fields for k in ("x", "y", "z")):
        require("x" in fields and "z" in fields and "position" not in fields, "Supply X and Z together")
        fields["position"] = vector([fields.pop("x"), fields.pop("y", 0), fields.pop("z")], 3)
    if "floor" in fields:
        floor = fields.pop("floor")
        fields["area"] = floor + " / " + fields["area"] if "area" in fields else floor
    require("id" in fields or "name" in fields, "Expected id or name")
    if extra:
        source["extra"] = extra
    return dict(source, fields=fields)


def fingerprint(key):
    return hashlib.sha256(json.dumps(key, sort_keys=True, allow_nan=False).encode()).hexdigest()[:20]


def match(rows):
    # Never use proximity or a product model to infer identity.
    named = defaultdict(set)
    areas = defaultdict(set)
    for row in rows:
        f = row["fields"]
        if "id" in f:
            if "area" in f:
                areas[f["id"]].add(f["area"])
            if "name" in f:
                named[f.get("area"), f["name"]].add(f["id"])
    groups = defaultdict(list)
    issues = defaultdict(list)
    for row in rows:
        f = row["fields"]
        name = f.get("area"), f.get("name")
        ids = named[name]
        code = f.get("id") or (next(iter(ids)) if len(ids) == 1 else None)
        if code:
            key = ("id", code)
            if len(areas[code]) > 1:
                key += (f.get("area"),)
                issues[key] = ["multipleAreas"]
        else:
            key = ("name", *name)
            if len(ids) > 1:
                issues[key] = ["ambiguousName"]
        groups[key].append(row)
    for key, group in groups.items():
        origins = [(r["file"], r.get("sheet"), r.get("image")) for r in group]
        if len(set(origins)) == len(origins):
            yield key, group, issues[key]
        else:
            # An ambiguous group must not collapse multiple physical instances into one.
            counts = Counter()
            for origin, row in zip(origins, group):
                part = fingerprint([origin, row["fields"], row.get("box"), row.get("pixel")])
                counts[part] += 1
                yield (*key, part, counts[part]), [row], [*issues[key], "duplicateIdentity"]


def preferred_projection(group):
    # Compare only inferred coordinates of one tagged device on the same
    # ground plane. Never relax equality for surveyed or explicit positions.
    views = [r for r in group if "position" in r["fields"]]
    if not 2 <= len(views) <= 64 or any(
            "id" not in r["fields"] or "projectedPosition" not in r or "positionResidual" in r
            for r in views):
        return None
    points = [r["projectedPosition"] for r in views]
    if len({p[1] for p in points}) != 1:
        return None
    tolerance = min(r["calibration"].get("tolerance", .1) for r in views)
    if any(math.dist(p, q) > tolerance for i, p in enumerate(points) for q in points[:i]):
        return None
    # Retain an actual observation, including the alternatives in evidence.
    best = min(views, key=lambda r: (-r.get("confidence", 0), max(r["calibration"]["residuals"]),
                                    r["file"], r["image"]))
    for row in views:
        row["selectedProjection"] = row is best
    return best["projectedPosition"]


def consolidate(rows, previous):
    objects = []
    old = {item["objectId"]: item for item in previous}
    # After a name-only inventory gains codes, keep its existing owner IDs.
    prior_codes, prior_names = defaultdict(list), defaultdict(list)
    for item in previous:
        if {"multipleAreas", "duplicateIdentity", "ambiguousName"}.intersection(item["review"]):
            continue
        base = item["baseline"]
        if "id" in base:
            prior_codes[base["id"], item["ordinal"]].append(item["objectId"])
        elif "name" in base:
            prior_names[(base.get("area"), base["name"]), item["ordinal"]].append(item["objectId"])
    groups = list(match(rows))
    # A coded item may still own a name-derived ID after a rename. A new
    # unnumbered item using that former name must not acquire the same ID.
    reserved = {owner for owners in prior_codes.values() for owner in owners}
    names = Counter()
    for _, group, _ in groups:
        names.update({(row["fields"].get("area"), row["fields"].get("name")) for row in group})
    expanded = 0
    for key, group, issues in groups:
        # Lists precede photographs. Preserve each incompatible value for review.
        fields, conflicts = {}, {}
        for row in sorted(group, key=lambda r: ("image" in r, -r.get("confidence", 0))):
            for field, value in row["fields"].items():
                if fields.setdefault(field, value) != value:
                    if field == "yaw" and math.isclose(math.remainder(value - fields[field], 360), 0, abs_tol=1e-9):
                        continue
                    choices = conflicts.setdefault(field, [fields[field]])
                    if value not in choices:
                        choices.append(value)
        if (not issues and set(conflicts) == {"position"} and fields.get("quantity", 1) == 1):
            selected = preferred_projection(group)
            if selected is not None:
                fields["position"] = selected
                del conflicts["position"]
        if conflicts:
            issues.append("conflict")
        if any(row.get("calibrationResidual") for row in group):
            issues.append("calibrationResidual")
        if any(row.get("outsideCalibration") for row in group):
            issues.append("outsideCalibration")
        if all("block" in r or "textAnchor" in r for r in group):
            issues.append("cadOnly")
        if all("image" in r for r in group):
            issues.append("visualOnly")
        quantity = fields.get("quantity", 1)
        expanded += quantity * len(json.dumps([group, conflicts, fields, fields], ensure_ascii=False,
                                              allow_nan=False).encode("utf-8"))
        require(expanded <= MAX_BYTES, "Expanded inventory too large, split inputs into batches")
        for ordinal in range(1, quantity + 1):
            require(len(objects) < MAX_OBJECTS, "Too many expanded instances")
            identity = "src_" + fingerprint([key, ordinal])
            if key[0] == "name":
                generation = 0
                while identity in reserved:
                    generation += 1
                    identity = "src_" + fingerprint([key, ordinal, generation])
            if key[0] == "id" and len(key) == 2 and identity not in old:
                candidates = prior_codes[fields["id"], ordinal]
                name = fields.get("area"), fields.get("name")
                if not candidates and names[name] == 1:
                    candidates = prior_names[name, ordinal]
                if len(candidates) == 1 and candidates[0] in old:
                    identity = candidates[0]
            base = fields.copy()
            if ordinal > 1:
                base.pop("position", None)
            item = dict(base, objectId=identity, ordinal=ordinal, baseline=base, evidence=group,
                        conflicts=conflicts, review=issues.copy(), manualFields=[])
            prior = old.pop(identity, None)
            if prior:
                for field in ALIASES.keys() - {"quantity", "x", "y", "z"}:
                    if prior.get(field) != prior["baseline"].get(field) or field in prior["manualFields"]:
                        item["manualFields"].append(field)
                        if field in prior:
                            item[field] = prior[field]
                        else:
                            item.pop(field, None)
                item["manualFields"].sort()
            objects.append(item)
    require(len(objects) + len(old) <= MAX_OBJECTS, "Too many retained instances")
    for prior in old.values():
        if "unseen" not in prior["review"]:
            prior["review"].append("unseen")
        objects.append(prior)
    require(len({obj["objectId"] for obj in objects}) == len(objects), "Ambiguous previous object IDs")
    return objects


# Only these template names and validated numbers can enter generated Python.
# User labels, IDs and notes belong in the scene patch or source evidence.
INDUSTRIAL = {
    "pump": ("水泵 泵 离心泵", {"motor_length": (.45, 1.8)}),
    "tank": ("储罐 立式储罐", {"diameter": (.6, 8), "shell_height": (1, 12)}),
    "filter": ("过滤器 立式过滤器", {"diameter": (.6, 4), "shell_height": (1, 6)}),
    "conveyor": ("输送机 辊筒输送机", {"length": (1.6, 12), "roller_width": (.3, 2),
                                   "pitch": (.08, .30), "roller_diameter": (.06, .26)}),
    "robot": ("机械臂 工业机械臂", {"upper_arm": (.5, 2.5), "forearm": (.5, 2.5)}),
    "gauge": ("压力表 圆盘压力表", {"case_diameter": (.06, 1.2), "case_depth": (.02, .4)}),
    "cabinet": ("电柜 电控柜", {"width": (.8, 2), "depth": (.25, 1.2), "body_height": (1.4, 2.5)}),
    "platform": ("平台 检修平台", {"length": (1.2, 4), "width": (1, 3), "deck_height": (.6, 3)}),
}
SIZE_COLUMNS = {
    "电机筒长": "motor_length", "筒体直径": "diameter", "筒高": "shell_height",
    "侧轨长": "length", "侧轨长度": "length", "辊面宽": "roller_width", "辊距": "pitch",
    "辊径": "roller_diameter", "肩肘中心距": "upper_arm", "前臂长": "forearm",
    "表壳直径": "case_diameter", "壳深": "case_depth", "柜宽": "width", "柜深": "depth",
    "柜身高": "body_height", "台面长": "length", "台面宽": "width", "台面离地": "deck_height",
}


DN_COLUMNS = {
    "进口dn": "inlet_dn", "入口dn": "inlet_dn", "进水口dn": "inlet_dn", "inlet_dn": "inlet_dn",
    "出口dn": "outlet_dn", "出水口dn": "outlet_dn", "outlet_dn": "outlet_dn",
}


def industrial_code(item, *, port_targets=None):
    names = {str(value).strip().lower() for row in item["evidence"] if "sheet" in row
             for key, value in row.get("extra", {}).items() if key.lower() in ("工业模板", "industrial_template")}
    require(len(names) <= 1, "Conflicting industrial templates")
    name = next(iter(names), str(item.get("kind", "")).strip().lower())
    kind = next((k for k, (aliases, _) in INDUSTRIAL.items() if name in [k, *aliases.split()]), None)
    require(kind, "Specify an industrial template in kind or industrial_template")
    fields = INDUSTRIAL[kind][1]
    require("size" not in item, "Replace ambiguous overall size with named dimensions and units")
    sizes, ports = {}, {}
    for source in item["evidence"]:
        if "sheet" not in source:
            continue
        for key, raw in source.get("extra", {}).items():
            column = key.strip().lower().replace("（", "(").replace("）", ")")
            match = re.fullmatch(r"(.+?)\s*\(([^()]*)\)", column)
            label = match[1].strip() if match else column
            dn_label = label.replace(" ", "") + ("dn" if match and match[2] == "dn" else "")
            if dn_label in DN_COLUMNS:
                require(kind in ("pump", "tank", "filter"), f"Unexpected {key} for {kind}")
                require(not match or match[2] == "dn", f"Use nominal DN without a length unit for {key}")
                number = re.fullmatch(r"(?:dn\s*)?([0-9]{1,3})(?:\.0+)?", str(raw).strip().lower())
                require(number and 15 <= int(number[1]) <= 150, f"{key} requires integer DN 15..150")
                field, dn = DN_COLUMNS[dn_label], int(number[1])
                require(ports.setdefault(field, dn) == dn, f"Conflicting {field}")
                continue
            require(label not in ("dn", "口径", "公称直径", "进口口径", "出口口径", "进口", "出口")
                    and not (match and match[2] == "dn"), "Specify inlet_dn and outlet_dn separately")
            field = SIZE_COLUMNS.get(label, label)
            if label not in SIZE_COLUMNS and field not in fields:
                if not match or match[2] not in ("m", "mm", "米", "毫米"):
                    continue
                raise ValueError(f"Unknown dimension {key} for {kind}")
            require(field in fields and (not label.startswith("台面") or kind == "platform")
                    and (not label.startswith("侧轨") or kind == "conveyor")
                    and (not label.startswith("柜") or kind == "cabinet"), f"Unexpected {key} for {kind}")
            require(match and match[2] in ("m", "mm", "米", "毫米"), f"Specify m or mm for {key}")
            require(type(raw) in (str, int, float) and re.fullmatch(r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", str(raw)),
                    f"Invalid number in {key}")
            value = float(raw) / (1000 if match[2] in ("mm", "毫米") else 1)
            low, high = fields[field]
            require(low <= value <= high, f"{key} must be {low}..{high} metres")
            require(sizes.setdefault(field, value) == value, f"Conflicting {field}")
    if kind == "conveyor" and "roller_diameter" in sizes:
        require(sizes["roller_diameter"] < sizes.get("pitch", .26), "Set roller_diameter smaller than pitch")
    args = ", dimensions=" + repr(dict(sorted(sizes.items()))) if sizes else ""
    args += "".join(f", {key}={value}" for key, value in sorted(ports.items()))
    if ports and port_targets is not None:
        port_targets[item["objectId"]] = ports
    return f"tn_industrial('{kind}'{args})"


def scene_owner_index(scene):
    require(isinstance(scene, list) and len(scene) <= 50000, "Invalid scene snapshot")
    owners, tags = {}, defaultdict(list)
    for item in scene:
        require(isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"].strip()
                and item["id"] not in owners and isinstance(item.get("deviceId", ""), str),
                "Incomplete scene or duplicate object ID")
        owners[item["id"]] = item
        if item.get("deviceId"):
            tags[item["deviceId"]].append(item["id"])
    return owners, tags


def equipment_placement(objects, scene, move_tags, rotate_tags):
    """Apply only explicitly requested axes. An angle-only sheet needs no model data."""
    moving, rotating = set(move_tags), set(rotate_tags)
    wanted = moving | rotating
    require(len(moving) == len(move_tags) and len(rotating) == len(rotate_tags)
            and 1 <= len(wanted) <= 100, "Specify up to 100 distinct equipment tags")
    owners, tags = scene_owner_index(scene)
    changes, seen = {}, set()
    for item in objects:
        tag = item.get("id")
        if tag not in wanted:
            continue
        oid = item["objectId"]
        require(tag.strip() and len(tag) <= 128 and tag not in seen and item.get("quantity", 1) == 1
                and not item.get("review") and not item.get("conflicts")
                and re.fullmatch(r"src_[a-f0-9]{20}", oid) and tags.get(tag) == [oid],
                f"Resolve inventory or scene identity for {tag} before placement")
        seen.add(tag)
        current = owners[oid]
        patch = {}
        if tag in moving:
            require("position" in item, f"Missing position for {tag}")
            x, _, z = vector(item["position"], 3)
            old_x, _, old_z = vector(current.get("position"), 3)
            if any(not math.isclose(a, b, abs_tol=1e-6, rel_tol=1e-7)
                   for a, b in ((x, old_x), (z, old_z))):
                patch.update(x=x, z=z)
        if tag in rotating:
            require("yaw" in item, f"Missing explicit yaw for {tag}")
            yaw, old_yaw = vector([item["yaw"], current.get("yaw")], 2)
            require(-360 <= yaw <= 360, f"Expected absolute yaw in -360..360 degrees for {tag}")
            if abs(math.remainder(yaw - old_yaw, 360)) > .0001:
                patch["yaw"] = yaw
        if patch:
            changes[oid] = dict(deviceId=tag, **patch)
    require(seen == wanted, "Requested equipment not in inventory")
    return dict(status="placement" if changes else "aligned", placement=changes)


def remaining_equipment(groups, scene, review_page=None):
    """Keep placed objects only on an unambiguous match of both identifiers."""
    owners, tags = scene_owner_index(scene)
    page = (review_page or 1) - 1
    kept, difference_count, missing = 0, 0, 0
    differences, remaining = [], defaultdict(list)
    matched_tags, missing_tags = [], []
    for area, rows in groups.items():
        for oid, code, patch in rows:
            tag = patch["deviceId"]
            current = owners.get(oid)
            if current is None and tag not in tags:
                remaining[area].append((oid, code, patch))
                missing += 1
                if page * 20 < missing <= (page + 1) * 20:
                    missing_tags.append(tag)
                continue
            require(current is not None and tags.get(tag) == [oid],
                    f"Object ID and equipment tag must match uniquely for {tag}")
            kept += 1
            if len(matched_tags) < 20:
                matched_tags.append(tag)
            fields = []
            if current.get("label") != patch["label"]:
                fields.append("label")
            if any(not math.isclose(a, b, abs_tol=1e-6, rel_tol=1e-7)
                   for a, b in zip(vector(current.get("position"), 3), patch["position"])):
                fields.append("position")
            yaw, = vector([current.get("yaw")], 1)
            if abs(math.remainder(yaw - patch["yaw"], 360)) > .0001:
                fields.append("yaw")
            if fields:
                difference_count += 1
                if page * 10 < difference_count <= (page + 1) * 10:
                    detail = dict(deviceId=tag, fields=fields)
                    if review_page is not None:
                        detail["expected"] = {key: patch[key] for key in fields}
                        detail["actual"] = {key: current.get(key) for key in fields}
                    differences.append(detail)
    return remaining, dict(kept=kept, missing=missing,
                           keptSample=matched_tags, missingSample=missing_tags,
                           differenceCount=difference_count, differences=differences)


def blender_batch(objects, index, scene=None, review_page=None, move_tags=(), rotate_tags=()):
    """Prepare a reviewable edit for new owners only. Never start Blender here."""
    require(index >= 1, "Batch numbering starts at 1")
    require(len(objects) <= MAX_OBJECTS, "Too many instances")
    require(objects, "Empty inventory")
    if move_tags or rotate_tags:
        require(index == 1 and scene is not None and review_page is None, "Placement requires the current scene")
        return equipment_placement(objects, scene, move_tags, rotate_tags)
    seen, issues, groups = set(), [], defaultdict(list)
    port_targets = {}
    for item in objects:
        oid = item["objectId"]
        try:
            require(re.fullmatch(r"src_[a-f0-9]{20}", oid), "Invalid objectId")
            tag = item.get("id")
            require(isinstance(tag, str) and tag.strip() and len(tag) <= 128 and tag not in seen
                    and item.get("quantity", 1) == 1,
                    "Supply one unique equipment ID per instance")
            seen.add(tag)
            require(not item.get("review") and not item.get("conflicts"), "Resolve inventory review first")
            require("position" in item, "Missing placement")
            pos = vector(item["position"], 3)
            yaw = vector([item.get("yaw", 0)], 1)[0]
            code = industrial_code(item, port_targets=port_targets if scene is not None else None)
            label = item.get("name") or tag
            require(isinstance(label, str) and len(label) <= 128, "Check equipment label length")
            patch = dict(position=pos, yaw=yaw, deviceId=tag, label=label)
            groups[item.get("area", "")].append((oid, code, patch))
        except ValueError as exc:
            issues.append(dict(objectId=oid, id=item.get("id"), reason=str(exc)))
    if issues:
        start = ((review_page or 1) - 1) * 20
        return dict(status="review", issueCount=len(issues), issues=issues[start:start + 20])
    summary = {}
    if scene is not None:
        require(index == 1, "Resume always starts at the first missing batch")
        groups, summary["resume"] = remaining_equipment(groups, scene, review_page)
        # Only retained owners need a comparison. Never infer unspecified DNs
        # from template defaults or parse a generated Blender script.
        for rows in groups.values():
            for oid, _, _ in rows:
                port_targets.pop(oid, None)
        if port_targets:
            summary["portTargets"] = port_targets
        if not groups:
            return dict(status="present", totalBatches=0, **summary)
        if review_page is not None:
            return dict(status="missing", **summary)
    batches = []
    for area, rows in groups.items():
        scripts, owners, more = {}, {}, []
        for oid, code, patch in rows:
            if len(owners) == 100 or (code not in scripts and len(scripts) == 16):
                scripts, owners, more = {}, {}, []
            if not owners:
                request = dict(mode="edit", owner=oid, code=code, patch=dict(objects=owners))
                batches.append(dict(area=area, request=request))
            else:
                job = dict(owner=oid)
                if code in scripts:
                    job["copyOf"] = scripts[code]
                else:
                    job["code"] = code
                more.append(job)
                request["additionalModels"] = more
            scripts.setdefault(code, oid)
            owners[oid] = patch
    require(index <= len(batches), f"Only {len(batches)} Blender batches")
    return dict(status="ready", batch=index, totalBatches=len(batches), **summary, **batches[index-1])


def add_arguments(parser):
    parser.add_argument("files", nargs="*", type=Path, help="CSV, XLSX, text DXF or visual observations JSON")
    parser.add_argument("--dxf-anchor", action="append", help="Table and DXF tag, repeat for origin, axis and checks")
    parser.add_argument("--dxf-tolerance", type=float, help="Maximum DXF registration error in metres")
    cad = parser.add_mutually_exclusive_group()
    cad.add_argument("--dxf-id", default="TAG", help="INSERT attribute containing the equipment ID")
    cad.add_argument("--list-dxf", action="store_true", help="Inspect model-space layers without importing")
    parser.add_argument("--dxf-block-layer", help="Confirmed layer of tagged equipment INSERTs")
    cad.add_argument("--dxf-text-layer", help="Confirmed equipment anchor layer with plain TEXT/MTEXT IDs")
    parser.add_argument("--dxf-unit", choices=["in", "ft", "mm", "cm", "m"], help="Unit for unitless plans")
    parser.add_argument("--list-sheets", action="store_true", help="List visible worksheets without reading rows")
    parser.add_argument("--equipment-sheet", help="Exact visible equipment worksheet in one XLSX")
    parser.add_argument("--pipe-sheet", help="Inspect a named XLSX pipe table, or CSV for a separate line list")
    parser.add_argument("--rotate-tag", action="append", help="Propose absolute yaw for this existing equipment tag")
    parser.add_argument("--move-tag", action="append", help="Propose X/Z placement only for this existing equipment tag")
    parser.add_argument("--review-page", type=int, help="Read-only discrepancy page with --resume-scene (1-based)")
    parser.add_argument("--resume-scene", type=Path, help="Scene object snapshot JSON for missing equipment only")
    parser.add_argument("--blender-batch", type=int, help="Preview one numbered industrial draft batch (1-based)")
    parser.add_argument("--previous", type=Path, help="Prior complete JSON for pagination or reimport")
    parser.add_argument("--out", type=Path, help="Create a full inventory JSON outside the project")
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--detail", action="store_true", help="Include evidence and conflicting values")


def run(args):
    require(args.files or args.previous, "Supply inventory files or --previous")
    require(0 <= args.offset and 1 <= args.limit <= 100, "Expected offset >= 0, limit 1..100")
    move_tags = getattr(args, "move_tag", None) or ()
    rotate_tags = getattr(args, "rotate_tag", None) or ()
    review_page = getattr(args, "review_page", None)
    if move_tags or rotate_tags:
        require(args.resume_scene and not args.out and review_page is None and len(set(move_tags) | set(rotate_tags)) <= 100
                and not (rotate_tags and args.previous), "Placement requires --resume-scene without output or review paging. Rotate from source files")
    if review_page is not None:
        require(1 <= review_page <= 5000 and args.resume_scene and not args.out,
                "Review requires --resume-scene, page 1..5000 and no output file")
    sheet = getattr(args, "pipe_sheet", None)
    selected = getattr(args, "equipment_sheet", None)
    text_layer = getattr(args, "dxf_text_layer", None)
    block_layer = getattr(args, "dxf_block_layer", None)
    if getattr(args, "list_dxf", False):
        require(len(args.files) == 1 and args.files[0].suffix.lower() == ".dxf" and
                args.files[0].stat().st_size <= MAX_BYTES and selected is None and sheet is None and
                not (args.previous or args.out or args.resume_scene or args.dxf_anchor or args.dxf_unit or
                     args.dxf_tolerance is not None or args.blender_batch is not None or args.list_sheets or
                     block_layer is not None), "List layers on one DXF without import options")
        index = dict(success=True, drawing=args.files[0].name)
        try:
            list(dxf_rows(args.files[0], "TAG", None, [], index=index))
        except (KeyError, OverflowError) as exc:
            raise ValueError("Invalid DXF index") from exc
        return index
    layer = text_layer if text_layer is not None else block_layer
    if layer is not None:
        require((text_layer is None or block_layer is None) and
                layer.isprintable() and layer.strip() == layer and 1 <= len(layer) <= 255
                and sum(p.suffix.lower() == ".dxf" for p in args.files) == 1
                and any(p.suffix.lower() in (".csv", ".xlsx") for p in args.files),
                "DXF anchors require one text or block layer, one DXF and an equipment table")
    if getattr(args, "list_sheets", False):
        require(len(args.files) == 1 and args.files[0].suffix.lower() == ".xlsx" and
                args.files[0].stat().st_size <= MAX_BYTES and selected is None and sheet is None and
                not (args.previous or args.out or args.resume_scene or args.dxf_anchor or args.dxf_unit or
                     args.dxf_tolerance is not None or args.blender_batch is not None),
                "List worksheets on one XLSX without model or pipe options")
        try:
            index = list(worksheets(args.files[0], index_only=True))
        except (ET.ParseError, BadZipFile, KeyError) as exc:
            raise ValueError("Invalid worksheet index") from exc
        require(len(index) <= 256, "Too many worksheets to list")
        return dict(success=True, workbook=args.files[0].name, sheets=[n for n, hidden, _ in index if not hidden],
                    hiddenCount=sum(hidden for _, hidden, _ in index))
    if selected is not None:
        require(sheet is None and 0 < len(selected) <= 31 and selected.strip() and selected.isprintable() and
                [p.suffix.lower() for p in args.files if p.suffix.lower() in (".xlsx", ".csv")] == [".xlsx"],
                "Select an equipment sheet in one XLSX, separately from pipes and other tables")
    if sheet is not None:
        require(len(args.files) == 1 and not (args.previous or args.out or args.resume_scene or
                args.dxf_anchor or args.dxf_unit or args.dxf_tolerance is not None or args.blender_batch is not None),
                "Inspect a single pipe list separately from model batches")
        return pipe_table(args.files[0], sheet)
    previous, warnings, rows, sources = [], [], [], []
    alignment = text_anchors = block_anchors = None
    anchors, tolerance = getattr(args, "dxf_anchor", None), getattr(args, "dxf_tolerance", None)
    if anchors or tolerance is not None:
        require(sum(p.suffix.lower() == ".dxf" for p in args.files) == 1,
                "DXF alignment requires exactly one DXF file")
    if args.previous:
        require(args.previous.stat().st_size <= MAX_BYTES, "Prior inventory too large")
        saved = json.loads(args.previous.read_text(encoding="utf-8-sig"))
        require(saved["format"] == FORMAT, "Expected a complete saved inventory")
        previous = saved["objects"]
        require(len({o["objectId"] for o in previous}) == len(previous), "Duplicate objectId")
        if not args.files:
            warnings = saved["warnings"]
            alignment = saved.get("dxfAlignment")
            text_anchors = saved.get("dxfTextAnchors")
            block_anchors = saved.get("dxfBlockAnchors")
    require(len({p.name.casefold() for p in args.files}) == len(args.files), "Use distinct source filenames")
    require(sum(p.stat().st_size for p in args.files) <= MAX_BYTES, "Inputs too large")
    for path in args.files:
        suffix = path.suffix.lower()
        require(suffix in (".xlsx", ".csv", ".json", ".dxf"), f"Unsupported file: {path.name}")
        try:
            if suffix == ".dxf":
                source = dxf_rows(path, getattr(args, "dxf_id", "TAG"), getattr(args, "dxf_unit", None),
                                  warnings, text_layer, block_layer=block_layer)
            else:
                source = visual_rows(path) if suffix == ".json" else table_rows(
                    path, warnings, selected, sources, review=args.blender_batch is not None or bool(args.out))
            for origin, values in source:
                require(len(rows) < MAX_OBJECTS, "Too many observations")
                rows.append(observation(origin, values))
        except (ET.ParseError, BadZipFile, csv.Error, KeyError, TypeError, AttributeError,
                OverflowError, ValueError) as error:
            raise ValueError(f"{path.name}: {error}") from error
    require(rows or not args.files, "No usable rows. Supply an id or name column")
    if layer is not None:
        quantities = defaultdict(list)
        seen = set()
        for row in rows:
            if "sheet" in row:
                quantities[row["fields"].get("id")].append(row["fields"].get("quantity", 1))
        for row in rows:
            if ("textAnchor" if text_layer else "block") in row:
                code = row["fields"]["id"]
                require(code not in seen and quantities.get(code) == [1],
                        f"Expected one DXF {'text' if text_layer else 'block'} anchor and one equipment row for {code}")
                seen.add(code)
        if text_layer:
            text_anchors = dict(layer=text_layer, count=len(seen))
        else:
            block_anchors = dict(layer=block_layer, attribute=args.dxf_id, count=len(seen))
    if anchors or tolerance is not None:
        alignment = align_dxf(rows, anchors or [], tolerance)
    locate_photos(rows)
    objects = consolidate(rows, previous) if rows else previous
    plan = {"dxfAlignment": alignment} if alignment else {}
    if text_anchors:
        plan["dxfTextAnchors"] = text_anchors
    if block_anchors:
        plan["dxfBlockAnchors"] = block_anchors
    index = getattr(args, "blender_batch", None)
    resume = getattr(args, "resume_scene", None)
    scene = None
    if resume is not None:
        require(index == 1 and resume.stat().st_size <= MAX_BYTES, "Resume requires batch 1 and a bounded snapshot")
        scene = json.loads(resume.read_text(encoding="utf-8-sig"))
        require(isinstance(scene, list), "Expected scene objects")
    if index is not None:
        if sources:
            plan["equipmentSheets"] = sources
        if warnings:
            plan["blenderPlan"] = dict(status="review", issueCount=len(warnings),
                                       issues=[dict(reason=message) for message in
                                               warnings[((review_page or 1)-1)*20:(review_page or 1)*20]])
        else:
            plan["blenderPlan"] = blender_batch(objects, index, scene, review_page, move_tags, rotate_tags)
        views = {}
        for record in rows:
            spec = record.get("calibration")
            if spec and spec.get("method") == "perspective" and id(spec) not in views:
                # Match the one-based point numbers in the local survey dialog.
                errors = spec["residuals"]
                checks = []
                for number, (anchor, error) in enumerate(zip(spec["anchors"][4:], errors), start=5):
                    point = {"number": number, "error": error}
                    if "id" in anchor:
                        point["id"] = anchor["id"]
                    checks.append(point)
                # The same tag can occur in several views. Keep the complete
                # measured set for each view, including non-maximum residuals.
                worst = max(checks, key=lambda point: point["error"])
                views[id(spec)] = dict(image=record["image"], tolerance=spec.get("tolerance", .1),
                                       checkCount=len(errors), checks=checks, maxCheckError=worst["error"],
                                       worstCheck={k: v for k, v in worst.items() if k != "error"})
                if len(views) == 8:
                    break
        if views:
            plan["blenderPlan"]["views"] = list(views.values())
    if args.out:
        target = args.out.resolve()
        require(target.suffix.lower() == ".json" and
                not any(any(folder.glob("*.tnp")) for folder in target.parents),
                "Use a new JSON outside the HMI project")
        saved = dict(format=FORMAT, objects=objects, warnings=warnings)
        if alignment:
            saved["dxfAlignment"] = alignment
        if text_anchors:
            saved["dxfTextAnchors"] = text_anchors
        if block_anchors:
            saved["dxfBlockAnchors"] = block_anchors
        payload = json.dumps(saved, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        require(len(payload) <= MAX_BYTES, "Inventory too large, split inputs into batches")
        with target.open("xb") as stream:
            stream.write(payload)
    end = args.offset + args.limit
    page = objects[args.offset:end]
    if not args.detail:
        page = [{k: v for k, v in obj.items() if k not in ("evidence", "baseline", "conflicts")}
                for obj in page]
    return dict(success=True, total=len(objects), offset=args.offset, **plan,
                nextOffset=end if end < len(objects) else None, objects=page,
                reviewCount=sum(bool(o["review"]) for o in objects),
                warningCount=len(warnings), warnings=warnings[:10])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    add_arguments(parser)
    try:
        print(json.dumps(run(parser.parse_args()), ensure_ascii=False, allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(json.dumps(dict(success=False, error=str(error)), ensure_ascii=False))
        sys.exit(1)
