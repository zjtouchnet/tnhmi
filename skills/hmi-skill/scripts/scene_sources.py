"""Consolidate optional inventories and visual observations outside the HMI project."""
import argparse
from collections import Counter, defaultdict
import csv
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


def worksheet_rows(sheet, strings):
    # Use actual cell addresses. Empty cells are often absent from worksheet XML.
    for row in sheet.findall(".//{*}sheetData/{*}row"):
        values = {}
        for cell in row.findall("{*}c"):
            ref = re.fullmatch(r"([A-Z]+)[0-9]+", cell.get("r", ""))
            require(ref, "Missing Excel cell reference")
            kind = cell.get("t")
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
        if values:
            yield int(row.get("r")), values


def worksheets(path):
    with ZipFile(path) as archive:
        require(sum(i.file_size for i in archive.infolist()) <= MAX_BYTES, "Workbook too large")

        def xml(name):
            data = archive.read(name)
            require(b"<!DOCTYPE" not in data, "Unexpected Excel DTD")
            return ET.fromstring(data)

        strings = []
        if "xl/sharedStrings.xml" in archive.namelist():
            strings = ["".join(t.text or "" for t in item.iterfind(".//{*}t"))
                       for item in xml("xl/sharedStrings.xml").findall("{*}si")]
        links = {link.get("Id"): link.get("Target") for link in xml("xl/_rels/workbook.xml.rels")
                 if link.get("Type", "").endswith("/worksheet") and link.get("TargetMode") != "External"}
        for sheet in xml("xl/workbook.xml").findall(".//{*}sheet"):
            rid = next((v for k, v in sheet.items() if k.endswith("}id")), None)
            if rid in links:
                target = posixpath.normpath(posixpath.join("xl", links[rid])).lstrip("/")
                yield sheet.get("name"), worksheet_rows(xml(target), strings)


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


def table_rows(path, warnings):
    sheets = worksheets(path) if path.suffix.lower() == ".xlsx" else [("", csv_rows(path))]
    for sheet, rows in sheets:
        headers = {}
        for row, cells in rows:
            if not headers:
                if any(COLUMNS.get(value.lower()) in ("id", "name") for value in cells.values()):
                    headers = cells
                    require(len(headers) == len(set(headers.values())), f"{sheet}: duplicate column")
                continue
            data = {headers[k]: v for k, v in cells.items() if k in headers}
            if not any(COLUMNS.get(k.lower()) in ("name", "id") for k in data):
                warnings.append(f"{path.name}/{sheet}:{row}: skipped row without name or id")
                continue
            yield {"file": path.name, "sheet": sheet, "row": row}, data
        if not headers:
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
        if calibration is not None:
            project = calibrate(calibration)
            source["calibration"] = calibration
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
                    choices = conflicts.setdefault(field, [fields[field]])
                    if value not in choices:
                        choices.append(value)
        if conflicts:
            issues.append("conflict")
        if any(row.get("calibrationResidual") for row in group):
            issues.append("calibrationResidual")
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


def add_arguments(parser):
    parser.add_argument("files", nargs="*", type=Path, help="CSV, XLSX or visual observations JSON")
    parser.add_argument("--previous", type=Path, help="Prior complete JSON for pagination or reimport")
    parser.add_argument("--out", type=Path, help="Create a full inventory JSON outside the project")
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--detail", action="store_true", help="Include evidence and conflicting values")


def run(args):
    require(args.files or args.previous, "Supply inventory files or --previous")
    require(0 <= args.offset and 1 <= args.limit <= 100, "Expected offset >= 0, limit 1..100")
    previous, warnings, rows = [], [], []
    if args.previous:
        require(args.previous.stat().st_size <= MAX_BYTES, "Prior inventory too large")
        saved = json.loads(args.previous.read_text(encoding="utf-8-sig"))
        require(saved["format"] == FORMAT, "Expected a complete saved inventory")
        previous = saved["objects"]
        require(len({o["objectId"] for o in previous}) == len(previous), "Duplicate objectId")
        if not args.files:
            warnings = saved["warnings"]
    require(len({p.name.casefold() for p in args.files}) == len(args.files), "Use distinct source filenames")
    require(sum(p.stat().st_size for p in args.files) <= MAX_BYTES, "Inputs too large")
    for path in args.files:
        suffix = path.suffix.lower()
        require(suffix in (".xlsx", ".csv", ".json"), f"Unsupported file: {path.name}")
        try:
            source = visual_rows(path) if suffix == ".json" else table_rows(path, warnings)
            for origin, values in source:
                require(len(rows) < MAX_OBJECTS, "Too many observations")
                rows.append(observation(origin, values))
        except (ET.ParseError, BadZipFile, csv.Error, KeyError, TypeError, AttributeError,
                OverflowError, ValueError) as error:
            raise ValueError(f"{path.name}: {error}") from error
    require(rows or not args.files, "No usable rows. Supply an id or name column")
    objects = consolidate(rows, previous) if rows else previous
    if args.out:
        target = args.out.resolve()
        require(target.suffix.lower() == ".json" and
                not any(any(folder.glob("*.tnp")) for folder in target.parents),
                "Use a new JSON outside the HMI project")
        saved = dict(format=FORMAT, objects=objects, warnings=warnings)
        payload = json.dumps(saved, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        require(len(payload) <= MAX_BYTES, "Inventory too large, split inputs into batches")
        with target.open("xb") as stream:
            stream.write(payload)
    end = args.offset + args.limit
    page = objects[args.offset:end]
    if not args.detail:
        page = [{k: v for k, v in obj.items() if k not in ("evidence", "baseline", "conflicts")}
                for obj in page]
    return dict(success=True, total=len(objects), offset=args.offset,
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
