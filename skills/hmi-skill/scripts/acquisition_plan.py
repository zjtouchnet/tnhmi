"""Offline acquisition assistant. Produce review files only, never enable a device or edit a project."""
import argparse
import ipaddress
import json
from pathlib import Path
import re
import subprocess
import sys
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    require(path.stat().st_size <= 16 * 1024 * 1024, "Input too large")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def numbers(value):
    result = []
    for part in str(value).split(","):
        match = re.fullmatch(r"(\d+)(?:-(\d+))?", part.strip())
        require(match, "Expected comma-separated numbers or ranges")
        a, b = int(match[1]), int(match[2] or match[1])
        require(0 <= a <= b <= 65535 and b-a+len(result) < 1024, "Range too large")
        result.extend(range(a, b+1))
    require(len(set(result)) == len(result), "Repeated number")
    return result


def expand(group):
    fields = {"driver", "model", "code", "name", "com", "ip", "port", "baud", "station", "stations",
              "lastOctets", "exclude", "points", "cycleMs", "parity", "dataBits", "stopBits"}
    require(not group.keys()-fields and all(group.get(k) for k in ("driver", "model", "code")),
            "Supply exact driver, model, code and only supported parameters")
    require(bool(group.get("com")) != bool(group.get("ip")), "Specify IP or COM")
    require(not ("stations" in group and ("lastOctets" in group or "station" in group)), "One range per group")
    if group.get("ip"):
        ip = ipaddress.IPv4Address(group["ip"])
        require(not ip.is_multicast and not ip.is_unspecified, "Invalid IPv4")
    batch = "stations" in group or "lastOctets" in group
    require(not batch or re.search(r"\{nn?\}", group["code"]), "Use {n} or {nn} in batch code")
    values = numbers(group.get("stations", group.get("lastOctets", 0)))
    skip = set(numbers(group["exclude"])) if "exclude" in group else set()
    require(skip < set(values), "Invalid exclusions")
    for n in values:
        if n in skip:
            continue
        def label(s):
            return s.replace("{nn}", f"{n:02}").replace("{n}", str(n)) if batch else s
        host = group.get("ip", "")
        if "lastOctets" in group:
            require(host and 1 <= n <= 254, "Invalid last IPv4 octet")
            host = host.rsplit(".", 1)[0] + "." + str(n)
        yield [label(group["code"]), label(group.get("name", group["code"])), group["driver"], group["model"],
               host, group.get("port", ""), group.get("com", ""), n if "stations" in group else group.get("station", ""),
               group.get("baud", ""), group.get("parity", ""), group.get("dataBits", ""), group.get("stopBits", "")]


def workbook(spec):
    require(set(spec) == {"groups"} and 1 <= len(spec["groups"]) <= 1024, "Expected device groups")
    devices = [["DeviceCode", "DeviceName", "Driver", "Model", "IP", "Port", "COM", "Station",
                "Baud", "Parity", "DataBits", "StopBits"]]
    points = [["DeviceCode", "Point Name", "Segment", "Address", "Data Type", "Unit", "Description", "CycleMs", "Source"]]
    offsets = [points[0].copy()]
    offsets[0][3] = "Offset"
    codes, endpoints = set(), set()
    for group in spec["groups"]:
        for device in expand(group):
            code = device[0].strip().casefold()
            endpoint = tuple(str(s) for s in device[4:8])
            require(code and code not in codes and endpoint not in endpoints, "Duplicate device or endpoint")
            require(len(devices) <= 1024, "Too many devices")
            devices.append(device)
            codes.add(code)
            endpoints.add(endpoint)
            names = set()
            for p in group.get("points", []):
                require(set(p) <= {"name", "segment", "address", "offset", "type", "unit", "description",
                                   "cycleMs", "source"} and ("offset" in p) != ("address" in p),
                        "Provide one address or explicit offset per point")
                name = p["name"].strip().casefold()
                require(name and name not in names and p["type"] and str(p["source"]).strip(),
                        "A unique name, type and source reference are required")
                names.add(name)
                target = offsets if "offset" in p else points
                target.append([device[0], p["name"], p.get("segment", ""), p.get("offset", p.get("address")),
                               p["type"], p.get("unit", ""), p.get("description", ""),
                               p.get("cycleMs", group.get("cycleMs", "")), p["source"]])
                require(len(points)+len(offsets) <= 98000, "Split into smaller workbooks")
    return {"Devices": devices, "Points": points, "Offsets": offsets}


def save_book(sheets, path):
    # Inline strings retain leading zeros. Source text is never interpreted as an Excel formula.
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pkg = "http://schemas.openxmlformats.org/package/2006/relationships"
    content = "application/vnd.openxmlformats-officedocument.spreadsheetml."
    types = ['<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">',
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
             '<Default Extension="xml" ContentType="application/xml"/>',
             f'<Override PartName="/xl/workbook.xml" ContentType="{content}sheet.main+xml"/>']
    book = [f'<workbook xmlns="{main}" xmlns:r="{rel}"><sheets>']
    links = [f'<Relationships xmlns="{pkg}">']
    files = {"_rels/.rels": f'<Relationships xmlns="{pkg}"><Relationship Id="rId1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>'}
    for i, (title, rows) in enumerate(sheets.items(), 1):
        if len(rows) == 1:
            continue
        part = f'worksheets/sheet{i}.xml'
        types.append(f'<Override PartName="/xl/{part}" ContentType="{content}worksheet+xml"/>')
        book.append(f'<sheet name="{title}" sheetId="{i}" r:id="rId{i}"/>')
        links.append(f'<Relationship Id="rId{i}" Type="{rel}/worksheet" Target="{part}"/>')
        lines = [f'<worksheet xmlns="{main}"><sheetData>']
        for j, row in enumerate(rows, 1):
            lines.append(f'<row r="{j}">')
            for c, value in enumerate(row):
                require(type(value) in (str, int) and len(str(value)) <= 32767
                        and not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", str(value)), "Invalid cell")
                lines.append(f'<c r="{chr(65+c)}{j}" t="inlineStr"><is><t xml:space="preserve">{escape(str(value))}</t></is></c>')
            lines.append('</row>')
        files["xl/"+part] = "".join(lines) + "</sheetData></worksheet>"
    files.update({"[Content_Types].xml": "".join(types)+"</Types>", "xl/workbook.xml": "".join(book)+"</sheets></workbook>",
                  "xl/_rels/workbook.xml.rels": "".join(links)+"</Relationships>"})
    require(sum(len(v.encode()) for v in files.values()) <= 60*1024*1024, "Split into smaller workbooks")
    with ZipFile(path, "x", compression=ZIP_DEFLATED) as archive:
        for name, xml in files.items():
            archive.writestr(name, xml)


def objects(root, kind, revision):
    items = []
    while True:
        args = [sys.executable, "-B", str(Path(__file__).with_name("hmi.py")), "objects", str(root), "--kind", kind,
                "--max-bytes", "0", "--limit", "32", "--offset", str(len(items)), "--revision", revision]
        result = json.loads(subprocess.run(args, stdout=subprocess.PIPE, check=False).stdout)
        require(result["success"] and revision == result["revision"], "Refresh objects and revision")
        items.extend(result["items"])
        if len(items) == result["total"]:
            return items
        require(result["items"], "Incomplete object list")


def monitor(root, request):
    import sequence_plan
    revision = request["revision"]
    root = root.resolve()
    page = request["pageId"]
    require(re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,48}", page), "Invalid page ID")
    require(page.casefold() not in {o["target"]["id"].casefold() for o in objects(root, "page", revision)}, "Page exists")
    points = {(o["target"]["deviceId"], o["target"]["id"]): o for o in objects(root, "point", revision)}
    widgets, bindings, pending, seen = [], [], [], set()
    for key in request["points"]:
        ident = key["deviceId"], key["id"]
        require(ident in points and ident not in seen, "Unknown or repeated point")
        seen.add(ident)
        item = points[ident]
        path = (root / item["path"]).resolve()
        require(root in path.parents, "Invalid device path")
        device = read(path)
        point = next(p for p in device["points"] if str(p["pointId"]) == ident[1])
        if not device.get("enabled") or point.get("accessMode") not in ("read", "readWrite") or point.get("length", 1) != 1:
            pending.append(key)
            continue
        i = len(bindings)
        require(i < 30, "Select at most 30 readable values per page")
        x, y = 24 + i // 10 * 414, 78 + i % 10 * 61
        ref = "v"+str(i)
        unit = point.get("fields", {}).get("var_unit", "")
        name = (device.get("deviceCode") or device["displayName"]) + " · " + item["name"]
        if unit:
            name += " (" + unit + ")"
        widgets.extend([dict(type="label", tempRef="n"+str(i), x=x, y=y, width=245, height=42, props={"text":name}),
                        dict(type="label", tempRef=ref, x=x+248, y=y, width=145, height=42, props={"text":"—"})])
        bindings.append(dict(id="read"+str(i), op="bindRead", target=dict(kind="widget", pageId=page,
                             fromStep="screen", tempRef=ref), point=item["target"]))
    if not bindings:
        return None, pending
    title = request.get("title", page)
    widgets.insert(0,dict(type="label",tempRef="heading",x=24,y=16,width=1210,height=48,props={"text":title}))
    create = dict(id="overview", op="createPage", target=dict(kind="page",id=page),
                  page=dict(displayName=title,pageWidth=1280,pageHeight=720),widgets=widgets,lua="-- Read-only overview\n")
    spec = dict(revision=revision,steps=[dict(id="screen", operations=[create]),
                                       dict(id="wire",dependsOn=["screen"],operations=bindings)])
    sequence_plan.parse(spec)
    return spec, pending


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["workbook", "monitor"])
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--project", type=Path)
    args = parser.parse_args()
    request = read(args.input)
    if args.command == "workbook":
        require(args.output.suffix.lower()==".xlsx", "Expect a new XLSX file")
        sheets = workbook(request)
        save_book(sheets, args.output)
        print(json.dumps({k:len(v)-1 for k,v in sheets.items()}))
    else:
        require(args.project and args.output.suffix.lower()==".json" and
                args.project.resolve() not in args.output.resolve().parents, "Use a new JSON file outside the project")
        spec, pending = monitor(args.project, request)
        if spec:
            with args.output.open("x", encoding="utf-8") as f:
                json.dump(spec, f, ensure_ascii=False, indent=2)
        print(json.dumps(dict(planned=bool(spec), pending=pending)))


if __name__ == "__main__":
    main()
