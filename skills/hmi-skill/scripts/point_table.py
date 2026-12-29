"""Review point tables locally. Emit only additive, revision-pinned workflow requests."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from device_task_io import capability
import hmi_tasks as io
from project_changes import Snapshot
from scene_sources import MAX_BYTES, csv_rows, require, worksheets


_COLUMNS = {
    "deviceId": "设备ID deviceid", "deviceCode": "设备编码 devicecode",
    "name": "点位名称 点名 变量名 点位名 pointname name",
    "segment": "地址段 段 寄存器区 segment", "offset": "偏移 偏移量 offset",
    "type": "数据类型 datatype type", "unit": "单位 unit",
    "access": "读写属性 读写 权限 accessmode access", "cycle": "采集周期ms cyclems",
    "description": "说明 描述 description", "source": "来源 source",
    "address": "地址 寄存器地址 address", "length": "长度 length",
}
_ALIASES = {alias.casefold(): key for key, names in _COLUMNS.items() for alias in names.split()}
_WIDTH = {"BOOL": 1, **{t + str(bits): max(1, bits // 16)
                       for t in ("INT", "UINT", "BCD", "REAL")
                       for bits in (16, 32, 64) if t != "REAL" or bits > 16}}


def rows(path, index, sheets):
    if path.suffix.lower() == ".xlsx":
        tables = worksheets(path, review=True)
    else:
        require(path.suffix.lower() == ".csv", "Expected XLSX or CSV")
        tables = [("", ((n, values, []) for n, values in csv_rows(path)))]
    for title, records in tables:
        tab = dict(file=index, title=title or "", status="noPointHeader")
        sheets.append(tab)
        header = None
        last = 0
        for number, cells, issues in records:
            require(number > last, "Invalid row order")
            last = number
            if header is None:
                columns = {i: _ALIASES.get(re.sub(r"[\s_]", "", v).casefold()) for i, v in cells.items()}
                keys = list(columns.values())
                if "name" not in keys or not {"address", "offset"}.intersection(keys):
                    continue
                tab["header"] = number
                if issues or None in keys or len(keys) != len(set(keys)):
                    tab["status"] = "reviewHeader"
                    break
                if not {"type", "segment"} <= set(keys) or not {"deviceId", "deviceCode"}.intersection(keys):
                    tab["status"] = "missingColumns"
                    break
                header = columns
                tab["status"] = "read"
                continue
            if cells.keys() - header.keys():
                issues.append("unmappedColumn")
            yield dict(sheet=len(sheets)-1, row=number, reasons=issues), {
                key: cells.get(i, "") for i, key in header.items()}


def locations(cap, segment, address, dtype):
    area = cap["segments"].get(segment.casefold()) if cap else None
    if not area or not re.fullmatch("[0-9]{1,10}", address) or dtype not in _WIDTH:
        return ()
    start = int(address)
    end = start + _WIDTH[dtype] - 1
    if (area["unit"] == "bit") != (dtype == "BOOL") or start < area["minimum"] or end > area["maximum"]:
        return ()
    return tuple((segment.casefold(), n) for n in range(start, end+1))


def devices(snapshot):
    by_id, by_code = {}, defaultdict(list)
    for path, doc in snapshot.documents.items():
        if path.parent != snapshot.devices:
            continue
        key = doc["deviceId"]
        require(key not in by_id, "Duplicate project device ID")
        if doc.get("deviceCode"):
            by_code[doc["deviceCode"]].append(key)
        by_id[key] = doc
    return by_id, by_code


def inventory(doc):
    flags = doc.get("featureFlags", 0)
    if doc["deviceId"] != "0" and (doc.get("enabled") is not False or type(flags) is not int or flags != 0):
        return "activeDevice"
    try:
        cap = capability(doc, io)
    except io.TaskError:
        return "unknownAddressBase"
    if not cap:
        return "unsupportedDriver"
    names, used = defaultdict(list), defaultdict(list)
    for p in doc.get("points", []):
        loc = locations(cap, p["segment"], str(p["address"]), p["dataType"])
        if not loc or p.get("length") != 1:
            return "unknownExistingSpan"
        names[p["name"].casefold()].append(p)
        for key in loc:
            used[key].append(p)
    return cap, names, used


def candidate(row, item, inv):
    reasons = item["reasons"]
    cap, names, used = inv
    name, seg, dtype = row["name"], row["segment"], row["type"].upper()
    addr = row.get("offset", "")
    if any(value.startswith(("=", "+", "@")) for value in row.values()):
        reasons.append("nonLiteralCell")
    if not name or len(name) > 128 or not name.isprintable():
        reasons.append("pointName")
    if row.get("address") or not addr:
        reasons.append("needExplicitOffset")
    if row.get("access", "read").casefold() not in ("只读", "读", "read", "r", "ro"):
        reasons.append("reviewAccess")
    if row.get("length", "1") != "1":
        reasons.append("reviewLength")
    if "unit" in row and not row["unit"] and dtype != "BOOL":
        reasons.append("missingUnit")
    cycle = row.get("cycle") or "1000"
    if not re.fullmatch("[1-9][0-9]{0,8}", cycle):
        reasons.append("cycleMs")
    area = cap["segments"].get(seg.casefold())
    if area and area["minimum"] != 0:
        reasons.append("reviewAddressBase")
    loc = locations(cap, seg, addr, dtype)
    if not loc:
        reasons.append("segmentTypeOrSpan")
    same = names.get(name.casefold(), [])
    if same:
        p = same[0]
        if (len(same) == 1 and loc and p["name"] == name and p["segment"].casefold() == seg.casefold()
                and p["dataType"] == dtype and int(p["address"]) == int(addr)
                and all(used[k] == [p] for k in loc) and p.get("fields", {}).get("bit_start", -1) == -1
                and p.get("accessMode") in ("read", "readWrite")):
            item["existingId"] = p["pointId"]
        else:
            reasons.append("existingName")
    elif any(k in used for k in loc):
        reasons.append("existingAddress")
    if not reasons and "existingId" not in item:
        note = " ".join(filter(None, (row.get("description"), row.get("unit"))))
        item["point"] = dict(name=name, segment=seg, dataType=dtype, address=str(int(addr)),
                             accessMode="read", description=note,
                             sampling=dict(enabled=False, periodMilliseconds=int(cycle)))
    return loc


def plan(snapshot, paths):
    by_id, by_code = devices(snapshot)
    tables, records, indexes = [], [], {}
    claims = defaultdict(list)
    for i, path in enumerate(paths):
        for item, row in rows(path, i, tables):
            require(len(records) < 10000, "Split tables into at most 10000 rows")
            records.append(item)
            code = row.get("deviceCode")
            ids = by_code.get(code, [])
            key = row.get("deviceId") or (ids[0] if len(ids) == 1 else None)
            if key not in by_id or (code and ids != [key]):
                item["reasons"].append("deviceIdentity")
                continue
            item.update(deviceId=key, name=row["name"], segment=row["segment"],
                        offset=row.get("offset"), dataType=row["type"])
            if key not in indexes:
                indexes[key] = inventory(by_id[key])
            inv = indexes[key]
            if isinstance(inv, str):
                item["reasons"].append(inv)
                continue
            loc = candidate(row, item, inv)
            if row["name"]:
                claims[key, "tableName", row["name"].casefold()].append(item)
            for cell in loc:
                claims[key, "tableAddress", cell].append(item)
    for (_, reason, location), group in claims.items():
        if len(group) > 1:
            for item in group:
                if reason not in item["reasons"]:
                    item["reasons"].append(reason)
                    if reason == "tableAddress":
                        item["overlapOffset"] = location[1]
    additions = defaultdict(list)
    for item in records:
        point = item.pop("point", None)
        if item["reasons"]:
            item["status"] = "review"
        elif "existingId" in item:
            item["status"] = "sameLayout"
        else:
            item["status"] = "add"
            additions[item["deviceId"]].append(point)
    operations = []
    for key, points in additions.items():
        for start in range(0, len(points), 1000):
            operations.append(dict(op="points.add", id="table"+str(len(operations)+1),
                                   deviceId=key, points=points[start:start+1000]))
    require(len(additions) <= 32, "Split the plan into at most 32 device files")
    return tables, records, operations


def prepare_workflow(project, output, expected):
    """Use the normal objects workflow, including its checks, without committing."""
    from types import SimpleNamespace
    import project_workflow
    folder = output/"work"
    folder.mkdir()
    args = SimpleNamespace(project=project, command="workflow", action="prepare", work_dir=folder,
                           operations_file=output/"operations.json", request=None, requests_file=None,
                           plan_hash=None, designer=None)
    prepared = project_workflow.run(args)
    require(prepared.get("success"), "Workflow prepare failed: " + prepared.get("code", "review"))
    args.action, args.operations_file = "plan", None
    args.pinned_work = prepared["workHash"]
    plan = project_workflow.run(args)
    require(plan.get("success"), "Workflow plan failed: " + plan.get("code", "review"))
    impact = plan["changeImpact"]
    objects, writes = impact["objects"], impact["writeImpact"]
    require(objects["added"] == expected and not (objects["removed"] or objects["modified"]
            or writes["added"] or writes["removed"]) and impact["modules"] == ["device"],
            "Unexpected change impact. Review the plan before continuing")
    return dict(workHash=prepared["workHash"], checks=plan["checks"], added=expected, written=False,
                writeImpact=0, readOnly=True, samplingEnabled=False)


def run(project, revision, paths, output, *, prepare=False):
    snap = Snapshot(project)
    require(snap.revision == revision, "Refresh project revision")
    output = io.output_path(output, snap.root)
    require(not output.is_relative_to(snap.root), "Use a new directory outside the project")
    files = [io.regular(p) for p in paths]
    require(1 <= len(files) <= 32 and sum(p.stat().st_size for p in files) <= MAX_BYTES,
            "Use up to 32 input files, 32 MiB total")
    sources = [dict(name=p.name, sha256=io.sha(p.read_bytes())) for p in files]
    sheets, records, operations = plan(snap, files)
    snap.verify(snap.hashes)
    require(all(io.sha(p.read_bytes()) == src["sha256"] for p, src in zip(files, sources)), "Input changed")
    summary = dict(revision=revision, sheets=dict(Counter(t["status"] for t in sheets)),
                   rows=dict(Counter(r["status"] for r in records)),
                   reasons=dict(Counter(reason for r in records for reason in r["reasons"])),
                   operations=len(operations))
    # Preserve source data locally. Return only enough context to explain
    # the first conflicts without loading the full operations or report.
    examples = []
    for record in records:
        if record["status"] != "review":
            continue
        tab = sheets[record["sheet"]]
        sample = dict(record, file=tab["file"], sheet=tab["title"])
        examples.append({k: v[:64] if isinstance(v, str) else v for k, v in sample.items()})
        if len(examples) == 6:
            break
    summary["reviewExamples"] = examples
    counts = defaultdict(Counter)
    for row in records:
        counts[row["sheet"]][row["status"]] += 1
    summary["bySheet"] = [dict(file=t["file"], sheet=t["title"][:64], **counts[i])
                          for i, t in enumerate(sheets[:12])]
    if "tableAddress" in summary["reasons"]:
        summary["tableAddress"] = "同一设备和段的寄存器跨度重叠，overlapOffset 为交叠偏移，冲突双方均跳过"
    if len(sheets) > 12:
        summary["moreSheets"] = len(sheets)-12
    output.mkdir()
    detail = dict(summary=summary, files=sources, sheets=sheets, records=records)
    io.write_new(output/"review.json", json.dumps(detail, ensure_ascii=False).encode())
    if operations:
        work = dict(revision=revision, operations=operations)
        io.write_new(output/"operations.json", json.dumps(work, ensure_ascii=False).encode())
        if prepare:
            del snap, records, detail, work, operations
            summary["workflow"] = prepare_workflow(project, output, summary["rows"]["add"])
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("tables", nargs="+", type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--prepare", action="store_true", help="Prepare and preview a private workflow, never save")
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.project, args.revision, args.tables, args.output,
                             prepare=args.prepare), ensure_ascii=False))
    except (OSError, ValueError, KeyError, TypeError, BadZipFile, ParseError, csv.Error) as error:
        parser.error(str(error))
