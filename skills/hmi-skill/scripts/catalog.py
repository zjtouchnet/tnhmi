"""Query packaged device, control, setting and interaction-action catalogs without TN software."""
import argparse
import csv
import hashlib
import json
import os
import re
from pathlib import Path
import sys
import io
from contextlib import redirect_stdout

if __name__ == "__main__" and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

SKILL = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True  # Read-only consumer queries must not create skill cache files.
sys.path.insert(0, str(SKILL / "scripts"))  # Packaged siblings only; also supports Python -I.
CATALOGS = SKILL / "catalogs"
from control_animations import discover
import control_choices
import visual_examples
from response_budget import add_budget_args, render
CONTROL_POLICY = CATALOGS / "controls/generation-policy.json"
ACTION_CATALOG = CATALOGS / "config/interaction_actions_v2.json"
PARAMETER_VALUE_CATALOG = CATALOGS / "config/interaction_parameter_values_v2.json"
ACTION_COMMON_ROUTES = (
    ("references/logic/actions.md", "动作参数与业务操作"),
    ("references/logic/interactions.md", "控件交互与触发器"),
)
ACTION_SPECIFIC_ROUTES = {
    "recipe.manage": (("references/logic/recipes.md", "配方定义、记录与 PLC 目标"),),
    "variable.write": (("references/devices/bindings-and-value-sources.md", "写入目标"),),
    "records.export_csv": (("references/logic/actions.md", "记录 CSV 的真实结构"),),
    "control.update": (
        ("references/logic/actions.md", "修改控件属性的完整步骤"),
        ("references/pages/property-semantics.md", "按任务选读"),
    ),
}
ALIASES = {
    "controls": {
        "复选框": ["checkbox"], "单选框": ["radiobutton"], "下拉框": ["combobox"],
        "列表框": ["listbox"], "按钮": ["button"], "文本": ["label", "edit"],
        "多行文本框": ["mult_edit"], "多行输入框": ["mult_edit"],
        "多行编辑框": ["mult_edit"], "多行文本": ["mult_edit"],
        "multiline text input": ["mult_edit"], "multi-line text input": ["mult_edit"],
        "multiline text box": ["mult_edit"], "multi-line text box": ["mult_edit"],
        "multiline input": ["mult_edit"], "multi-line input": ["mult_edit"],
        "液位容器": ["picture"], "容器液位": ["picture"], "储罐": ["picture"],
        "搅拌罐": ["picture"], "反应釜": ["picture"], "料斗": ["picture"],
        "仪表盘": ["picture"], "表盘": ["picture"], "指针表": ["picture"], "压力表": ["picture"],
        "平面饼图": ["pie-chart"], "二维饼图": ["pie-chart"], "2D饼图": ["pie-chart"],
        "三维饼图": ["pie3d-chart"], "立体饼图": ["pie3d-chart"], "3D饼图": ["pie3d-chart"],
        "饼图": ["pie-chart", "pie3d-chart"], "平面和三维饼图": ["pie-chart", "pie3d-chart"],
        "三维环形图": ["doughnut3d-chart"], "三维面积图": ["area3d-chart"],
        "三维漏斗图": ["funnel3d-chart"], "三维条形图": ["bar3d-chart"],
        "曲线": ["line-chart"], "折线图": ["line-chart"], "趋势图": ["line-chart"],
        "历史曲线": ["historical-line-chart"], "历史趋势图": ["historical-line-chart"],
        "SVG曲线": ["picture"], "SVG趋势图": ["picture"], "SVG折线图": ["picture"],
        "数值显示": ["lcd"], "数字显示": ["lcd"], "只读数值": ["lcd"],
        "实时读数": ["lcd"], "数值控件": ["lcd"], "数字控件": ["lcd"],
        "状态灯": ["bit_lamp"], "运行状态": ["bit_lamp"], "高温状态": ["bit_lamp"],
        "报警状态": ["bit_lamp"], "数值输入": ["edit"], "数字输入": ["edit"],
        "BCG数码管": ["numeric-indicator"], "BCG 数码管": ["numeric-indicator"],
        "数码管": ["lcd"], "进度条": ["progress", "prograss"], "图表": ["chart"],
        "仪表": ["gauge"], "图片": ["picture"], "管道": ["pipe"]
    },
    "settings": {
        "上报": ["report"], "报警": ["alarm"], "历史": ["history"],
        "语言": ["language"], "时区": ["timezone"], "时间": ["time"],
        "屏保": ["screensaver"], "网络": ["network"], "数据库": ["database"],
        "数据存储": ["data_storage_enabled", "data_storage_commit_seconds"],
        "存储目录": ["data_save_directory"], "保留策略": ["data_retention_days"],
        "用户": ["user"], "权限": ["permission"], "配方": ["recipe"]
    }
}


CONTROL_HINTS = {
    "chart": "先按数据用途查 references/pages/visual-selection.md，再查 references/pages/chart-styles.md。",
    "pipe": "接缝看 assets/examples/pipe-network-static/pages/home.tui；启停看 assets/examples/control-pages/pages/water.tui 和同名 Lua。",
    "line-chart": "密集曲线优先 BCG。见 assets/examples/process-trends-dark/pages/detail.tui 和同名 Lua，浅色用 process-trends-light。",
    "switch-gauge": "内置切换，控制只配一次 toggle，回显只读。见 assets/examples/svg-selector/pages/flat_2.tui。",
    "container": "已有原生容器保留 value/maximum 契约。新建罐体优先查 03_容器 中支持 value 的动态 SVG + picture。",
    "picture": "罐、釜、料斗优先查 03_容器 的动态液位 SVG，见 references/pages/picture-data-binding.md。仪表盘优先系统图库 00_常用/06_仪表盘 的动态 SVG，核对量程、单位与 value 绑定。见 assets/examples/svg-gauge-panel/README.md。",
    "lcd": '只读数值用 displayStyle:"text"，textStyle.backgroundColor 与底板同色，名称和单位用高对比 label。',
    "numeric-indicator": "仅维护已有或用户明确要求的分格数码管。普通读数选 lcd 文字模式，布尔状态选 bit_lamp 配文字。",
    "bit_lamp": "运行和报警位配文字说明两态，绑定反馈点。多状态枚举查 word_lamp。",
}


def control_hint(entry, query=""):
    kind = entry["requestedType"]
    if kind in ("pie-chart", "pie3d-chart"):
        return ("平面与三维共用 assets/examples/energy-share/pages/share.tui 和同名 Lua。"
                "图内小字无底框。目标色与内置主题有差异，先读 references/pages/chart-styles.md。")
    if kind == "picture" and any(k in query for k in ("曲线", "趋势图", "折线图")):
        return ("少量展示用系统图库 SVG，见 assets/examples/process-trends-dark/pages/summary.tui，"
                "浅色用 process-trends-light。密集曲线优先 BCG。")
    if kind not in ("picture", "pipe"):
        # Keep the generic hint and exampleRef on the same default page.
        default_ref = visual_examples.usage_index()[0].get(kind, ("", ""))[0]
        for route in visual_examples.ROUTES:
            if route[0] == kind and route[1] == default_ref:
                return visual_examples.hint(route)
    return (CONTROL_HINTS.get(kind) or visual_examples.usage_index()[0].get(kind, ("", ""))[1]
            or CONTROL_HINTS.get(entry["widgetType"]))


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def emit(value):
    print(json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def write_external_json(path_argument, value):
    """Create one full UTF-8 JSON result without overwriting or writing into the skill."""
    requested = Path(path_argument).expanduser()
    if requested.is_symlink():
        raise ValueError("--output must not be a symbolic link")
    if requested.suffix.casefold() != ".json":
        raise ValueError("--output must use a .json extension")
    try:
        parent = requested.parent.resolve(strict=True)
    except OSError as error:
        raise ValueError("--output parent directory must already exist") from error
    if not parent.is_dir():
        raise ValueError("--output parent must be a directory")
    target = parent / requested.name
    resolved = target.resolve()
    try:
        resolved.relative_to(SKILL.resolve())
    except ValueError:
        pass
    else:
        raise ValueError("--output must be outside the read-only HMI skill directory")
    if target.exists():
        raise ValueError("--output already exists; refusing to overwrite it")

    raw = (json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode("utf-8")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    try:
        descriptor = os.open(str(target), flags, 0o600)
    except FileExistsError as error:
        raise ValueError("--output appeared during the write; refusing to overwrite it") from error
    with os.fdopen(descriptor, "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return {
        "output": str(target.resolve()),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "bytes": len(raw),
    }


def contains(value, query):
    return query.casefold() in str(value).casefold()


def query_terms(domain, query):
    terms = [query]
    if domain == "controls":
        # A specific control phrase owns its characters. Do not expand the
        # nested generic "文本" in "多行文本框" to unrelated label/edit types.
        # Separate phrases (e.g. "多行文本框和按钮") still expand independently.
        remaining = re.sub(r"(svg|[23]d)\s+(?=[曲折趋饼])", r"\1", query.strip().casefold())
        remaining = remaining.replace("饼状图", "饼图")
        # A bare process quantity suggests a readout, not every phrase containing it.
        if remaining in {"压力", "温度", "流量", "液位", "转速", "负载", "压力显示", "温度显示", "流量显示"}:
            return [query, "lcd"]
        for key, values in sorted(ALIASES[domain].items(), key=lambda item: -len(item[0])):
            if key.casefold() in remaining:
                terms.extend(values)
                remaining = remaining.replace(key.casefold(), " ")
        return list(dict.fromkeys(terms))
    for key, values in ALIASES.get(domain, {}).items():
        if key in query:
            terms.extend(values)
    return list(dict.fromkeys(terms))


def parse_meta(path):
    result = {"header": [], "sections": {}}
    section = "header"
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            result["sections"].setdefault(section, [])
            continue
        row = next(csv.reader([raw]))
        if section == "header":
            result["header"].append(row)
        else:
            result["sections"].setdefault(section, []).append(row)
    return result


def device_summary(driver_id, file_name, driver_file=None, *, parsed=None):
    if parsed is None:
        parsed = parse_meta(CATALOGS / "devices" / file_name)
    company = next((r[1:] for r in parsed["header"] if r and r[0] == "company"), [])
    models = []
    for row in parsed["sections"].get("models", []):
        if row and row[0] == "model":
            models.append({"values": row[1:-1], "interfaces": row[-1].split(";") if len(row) > 1 else []})
    return {"driverId": driver_id, "file": file_name, "metadataFile": file_name,
            "driverFile": driver_file, "company": company, "models": models,
            "fileMapping": "file/metadataFile are knowledge inputs only; persist driver.file from driverFile, never from a .meta.txt filename"}


def devices(args):
    draft_mode = getattr(args, "draft_mode", None)
    if draft_mode and args.action == "show":
        from device_defaults import create_defaults
        try:
            draft = create_defaults(SKILL, args.driver_id, args.model, args.interface, draft_mode)
        except (ValueError, KeyError, TypeError, OSError, AttributeError, IndexError) as error:
            emit({"success": False, "error": str(error), "draftMode": draft_mode})
            return 1
        emit({"success": True, "createDefaultsDraft": draft,
              "reference": "references/devices/drivers-and-connections.md"})
        return 0
    if args.action == "show" and args.driver_id.casefold() == "local_hmi":
        if args.model or args.interface:
            emit({"success": False, "driverId": "local_hmi",
                  "error": "Built-in Local HMI has no plugin model/interface selection; omit --model/--interface and use device 0 template."})
            return 1
        emit({"success": True, "driverId": "local_hmi", "kind": "builtin-local-device",
              "deviceTemplate": load(SKILL / "assets/starter/device/local_hmi.json"),
              "reference": "references/devices/local-hmi.md",
              "warning": "Built-in device 0, not a plugin metadata driver. Edit the copied local point list for the requested task; never use it as PLC identity or acquisition proof."})
        return 0
    index = load(CATALOGS / "devices/index.json")
    entries = index["drivers"]
    if args.action == "search":
        matches = []
        for entry in entries:
            summary = device_summary(entry["driverId"], entry["file"], entry.get("driverFile"))
            if contains(summary, args.query):
                matches.append(summary)
        if not args.full:
            matches = [{"driverId": item["driverId"], "driverFile": item["driverFile"],
                        "metadataFile": item["metadataFile"],
                        "company": list(dict.fromkeys(value for value in item["company"] if value)),
                        "models": [{"values": list(dict.fromkeys(model["values"])),
                                    "interfaces": model["interfaces"]} for model in item["models"]]}
                       for item in matches]
        emit({"success": bool(matches), "query": args.query, "count": len(matches), "results": matches[:args.limit],
              "truncated": args.limit is not None and len(matches) > args.limit,
              "warning": "A metadata match is a configuration candidate, not discovered-device identity or live communication proof."})
        return 0 if matches else 1
    entry = next((e for e in entries if e["driverId"].casefold() == args.driver_id.casefold()), None)
    if not entry:
        emit({"success": False, "error": "Unknown driverId", "driverId": args.driver_id})
        return 1
    parsed = parse_meta(CATALOGS / "devices" / entry["file"])
    if args.section is not None:
        sections = parsed["sections"]
        matched_section = next((name for name in sections if name.casefold() == args.section.casefold()), None)
        result = {"success": matched_section is not None, "driverId": entry["driverId"],
                  "metadataFile": entry["file"]}
        if matched_section is None:
            emit({**result, "error": "Unknown metadata section", "section": args.section,
                  "availableSections": list(sections)})
            return 1
        emit({**result, "section": matched_section, "rows": sections[matched_section]})
        return 0
    output = device_summary(entry["driverId"], entry["file"], entry.get("driverFile"), parsed=parsed)
    output["availableDraftModes"] = ["wizardInitial", "metadataPreset"]
    if args.raw:
        output["rawSections"] = parsed["sections"]
    selection_valid = True
    if args.model or args.interface:
        model = args.model or ""
        interface = args.interface or ""
        model_row = next((r for r in parsed["sections"].get("models", [])
                          if len(r) > 3 and r[0] == "model"
                          and any(model.casefold() == value.casefold() for value in r[1:-1])), None)
        model_names = set(model_row[1:-1]) if model_row else set()
        interface_valid = bool(model_row and any(interface.casefold() == value.casefold()
                                                 for value in model_row[-1].split(";")))
        selected_sets = [r for r in parsed["sections"].get("model_segment_sets", [])
                         if len(r) > 3
                         and (not model or any(r[1].casefold() == value.casefold() for value in model_names))
                         and (not interface or r[2].casefold() == interface.casefold())]
        set_names = {r[3] for r in selected_sets}
        selection_valid = bool(model_row and interface_valid and selected_sets)
        output["selection"] = {
            "model": args.model, "interface": args.interface,
            "valid": selection_valid,
            "matchedModelValues": sorted(model_names, key=lambda value: (value.casefold(), value)),
            "defaults": [r for r in parsed["sections"].get("defaults", [])
                         if (not model or r and any(r[0].casefold() == value.casefold() for value in model_names))
                         and (not interface or len(r) > 1 and r[1].casefold() == interface.casefold())],
            "modelSegmentSets": selected_sets,
            "segments": [r for r in parsed["sections"].get("segments", []) if r and r[0] in set_names],
            "params": parsed["sections"].get("params", []),
            "exactMatchRequired": True,
            "authoringGuidance": {
                "scope": "Raw selected metadata; request an explicit typed projection with --draft-mode. Neither is an existing-file deletion allowlist or live-device evidence",
                "typedDefaults": {
                    "option": "--draft-mode",
                    "wizardInitial": "Actual initial wizard serialization, including global parameter precedence; advanced dialog not confirmed",
                    "metadataPreset": "Exact model/interface metadata precedence; absent values and semantic conflicts remain explicit",
                    "knownSelectionFastPath": "When driver/model/interface are already known, call show with --draft-mode directly; a preliminary raw show is not required",
                    "businessFieldsAssigned": False,
                    "communicationValidated": False,
                },
                "reference": "references/devices/drivers-and-connections.md",
                "fixedConnectionKeys": ["tcp_ip", "tcp_port", "com_port", "baud_rate", "data_bits", "stop_bits", "parity"],
                "fixedConnectionDestination": "connection; do not mechanically copy defaults into new extProperties",
                "advancedKeys": "Keys containing timeout plus integer max_read/max_write limits",
                "comPortSaveRange": [1, 256],
                "comPortZeroDefaultProjection": 1,
                "comPortProjectionIsNotHardwarePresence": True,
                "stationFields": "connection.stationNumber and driver-specific station_no may be independent; do not synchronize by name",
                "existingAliases": "Preserve existing valid typed aliases; when a connection is intentionally edited, keep existing overriding aliases consistent",
                "runtimeOrCommunicationValidated": False,
            }
        }
        if selection_valid and not (args.full or args.raw):
            output.pop("models")
    output["success"] = selection_valid
    emit(output)
    return 0 if selection_valid else 1


def controls(args, emit=emit, shared=None):
    # Share immutable lookups only for this call. Defaults remain per control.
    if shared is None:
        shared = {}

    def common(path):
        if path not in shared:
            shared[path] = load(path)
        return shared[path]

    if args.action == "show-many":
        brief = getattr(args, "brief", False)
        if brief and (args.full or args.output):
            raise ValueError("Use --brief for selection or --output for full defaults, not both")
        names = list(dict.fromkeys(args.types))
        if not 1 <= len(names) <= 20:
            raise ValueError("show-many requires 1..20 exact control types")
        results = []
        for name in names:
            output = []
            code = controls(argparse.Namespace(
                action="show", control_type=name, property=None,
                compact=not (args.full or args.output)), output.append, shared)
            item = output[0]
            if brief and item["success"]:
                defaults = item["defaults"]
                item = {"success": True, "widgetType": defaults["widgetType"],
                        "defaultSize": defaults["defaultSize"],
                        "defaultsFile": "catalogs/controls/" + item["catalogEntry"]["defaults"],
                        "reference": (item.get("semanticCoverage") or {}).get("semanticReference")}
            results.append({"requestedType": name, "exitCode": code, **item})
        success = all(item["success"] for item in results)
        if args.output:
            if not success:
                emit({"success": False, "count": len(results),
                      "error": "One or more control queries failed; no output file was written",
                      "queryErrors": [{key: value for key, value in item.items()
                                       if key in ("requestedType", "error", "controlType", "replacement", "suggestedControlType")}
                                      for item in results if not item["success"]]})
                return 1
            saved = write_external_json(args.output, {"success": True, "results": results})
            emit({"success": True, "count": len(results), **saved})
        else:
            emit({"success": success, "results": results})
        return 0 if success else 1
    policy = common(CONTROL_POLICY)
    forbidden = policy.get("forbiddenWidgetTypes", {})
    requested = (args.query if args.action == "search" else args.control_type).casefold()
    if requested in forbidden:
        rule = forbidden[requested]
        emit({"success": False,
              "error": "Forbidden legacy control type; use the replacement control",
              "controlType": requested,
              "replacement": rule.get("replacement", "pipe"),
              "replacementProperties": rule.get("replacementProperties", {}),
              "reason": rule.get("reason", "")})
        return 1
    index = common(CATALOGS / "controls/authoritative-index.json")["controls"]
    if args.action == "search":
        terms = query_terms("controls", args.query)
        native = any(e["requestedType"].casefold() == args.query.casefold() for e in index)
        named = visual_examples.named_type(requested)
        choices = None if native or named == "slider" else control_choices.select(args.query)
        if choices:
            selected = choices[0]
            if selected.get("widgetType"):
                terms = [selected["widgetType"]]
            elif selected["role"] == "只读反馈":
                terms = ["bit_lamp" if selected["frames"] == 2 else "word_lamp", "picture"]
            elif selected["family"].endswith("按钮"):
                terms = ["button"]
            else:
                terms = ["picture", "set_word"]
        elif choices == []:
            terms = []
        if named and not native and choices is None and requested not in ALIASES["controls"]:
            terms = [named]
        matches = [e for e in index
                   if e.get("requestedType", "").casefold() not in forbidden
                   and e.get("widgetType", "").casefold() not in forbidden
                   and any(contains(e, term) for term in terms)]
        example = visual_examples.find(args.query) if not native and choices is None else None
        if example and named and named in terms and named != example[0]:
            # A named variant (e.g. vertical or ring progress) wins over a
            # shorter generic keyword like "progress".
            example = None
        if example:
            preferred = example[0]
            matches = ([e for e in index if e["requestedType"] == preferred]
                       + [e for e in matches if e["requestedType"] != preferred])
            if preferred not in terms:
                terms.append(preferred)
        elif native or "line-chart" in terms or named in terms:
            preferred = args.query.casefold() if native else (named if named in terms else "line-chart")
            matches.sort(key=lambda e: e["requestedType"].casefold() != preferred)
        if args.query.casefold() == "switch":
            matches.sort(key=lambda e: e["widgetType"] != "switch-gauge")
        if choices:
            order = {term: i for i, term in enumerate(terms)}
            matches = sorted((e for e in matches if e["widgetType"] in order),
                             key=lambda e: order[e["widgetType"]])
        if not args.full:
            matches = [{key: e[key] for key in ("requestedType", "widgetType", "fieldCount")}
                       for e in matches]
            for match in matches:
                if choices and selected.get("widgetType"):
                    match["authoringHint"] = CONTROL_HINTS["switch-gauge"]
                elif choices:
                    match["authoringHint"] = (selected["role"] + " · " + selected["family"]
                        + "。按 references/pages/control-choices.md 查询多状态 SVG。"
                        + ("不绑定写入或点击。" if selected["role"] == "只读反馈" else "确认实际写入方式与读回。"))
                    if selected["family"] == "消音按钮":
                        match["authoringHint"] += " 现场报警条已自带消音，查「报警横幅」的 fieldalarm / banner。"
                    if selected.get("example"):
                        match["authoringHint"] += " 档位示例 assets/examples/svg-selector/pages/" + selected["example"] + ".tui。"
                elif example and match["requestedType"] == example[0]:
                    match["authoringHint"] = visual_examples.hint(example)
                elif hint := control_hint(match, args.query):
                    match["authoringHint"] = hint
                # Only attach a validated page to the primary choice. Specific gallery
                # selectors and SVG trends have their own examples, not a generic picture.
                kind = match["requestedType"]
                if match is matches[0]:
                    match.update(visual_examples.search_reference(
                        kind, requested, example, selected if choices else None))
        emit({"success": bool(matches), "query": args.query, "interpretedTerms": terms,
              "count": len(matches), "results": matches[:args.limit],
              "truncated": args.limit is not None and len(matches) > args.limit})
        return 0 if matches else 1
    entry = next((e for e in index if e["requestedType"].casefold() == args.control_type.casefold()), None)
    if not entry:
        failure = {"success": False, "error": "Unknown requested control type", "controlType": args.control_type}
        if args.control_type.casefold() == "table" and any(e["requestedType"] == "grid" for e in index):
            failure["suggestedControlType"] = "grid"
        emit(failure)
        return 1
    base = CATALOGS / "controls"
    coverage_file = base / "semantic-coverage.json"
    coverage = common(coverage_file).get("controls", []) if coverage_file.is_file() else []
    semantic = next((e for e in coverage if e["widgetType"].casefold() == entry["widgetType"].casefold()), None)
    defaults = load(base / entry["defaults"])
    # Native type hints are maintenance evidence; fields already expose their
    # resolved types. Avoid duplicating the entire hint list in model context.
    defaults.pop("defaultPropertyTypes", None)
    fields = load(base / entry["fields"])
    animations = discover(entry["widgetType"], [args.property] if args.property else [])
    if args.property:
        query = args.property.casefold()
        matched = []
        for field in fields.get("fields", []):
            components = [str(value) for value in field.get("pathComponents", [])]
            joined = ".".join(components)
            if query == joined.casefold() or query == (components[-1].casefold() if components else ""):
                matched.append(field)
        result = {"success": bool(matched), "catalogEntry": entry, "propertyQuery": args.property,
                  "fields": matched, "semanticCoverage": semantic,
                  "warning": "pathComponents are authoritative; a component containing a dot is one literal key."}
        if not matched:
            # These files describe native defaults, not every dialog/runtime
            # property. Keep a miss unsuccessful, without denying the feature
            # or inventing a default for fields absent from the snapshot.
            result["lookupStatus"] = "not-in-default-snapshot"
            result["supportConclusion"] = "undetermined"
            result["nextRead"] = (semantic or {}).get("semanticReference")
            result["nextAction"] = "Read nextRead for this property's contract; do not repeat the full catalog or guess unsupported CLI flags."
        if query.removeprefix("props.") == "animations" or any(
                key in animations for key in ("doNotWrite", "definitions", "unsupported")):
            result["animationCapabilities"] = animations
            result["nextRead"] = animations["reference"]
            available = bool(animations.get("definitions") or
                             (query.removeprefix("props.") == "animations" and animations["types"]))
            result.update(success=available, lookupStatus="animation-capability",
                          supportConclusion="published" if available else "not-a-writable-animation",
                          nextAction="Use only listed types and color targets. Query animations.<type> for exact parameters.")
            emit(result)
            return 0 if available else 1
        emit(result)
        return 0 if matched else 1
    hint = control_hint(entry)
    emit({"success": True, "catalogEntry": entry, "defaults": defaults,
          **visual_examples.reference(entry["requestedType"]),
          **({"authoringHint": hint} if hint else {}),
          "animationCapabilities": animations,
          "fields": None if args.compact else fields, "semanticCoverage": semantic,
          "fractionalValuePaths": [field["pathComponents"] for field in fields.get("fields", [])
                                   if field.get("type") == "number" and type(field.get("default")) is int],
          "warning": "Defaults and field presence do not prove behavior. Read the linked semantic reference before changing nontrivial properties."})
    return 0


def settings(args):
    fields = load(CATALOGS / "site-settings.json")["fields"]
    if args.action == "search":
        terms = query_terms("settings", args.query)
        matches = [e for e in fields if any(contains(e, term) for term in terms)]
        if not args.full:
            matches = [e if e["setName"].casefold() == args.query.casefold() else
                       {key: e[key] for key in ("setName", "label", "groupName", "editorKind")}
                       for e in matches]
        emit({"success": bool(matches), "query": args.query, "interpretedTerms": terms,
              "count": len(matches), "results": matches[:args.limit],
              "truncated": args.limit is not None and len(matches) > args.limit})
        return 0 if matches else 1
    entry = next((e for e in fields if e["setName"].casefold() == args.set_name.casefold()), None)
    if not entry:
        emit({"success": False, "error": "Unknown setting setName", "setName": args.set_name})
        return 1
    emit({"success": True, "setting": entry})
    return 0


def semantic_routes_for_action(action_id):
    """Return only existing public semantic routes relevant to one action."""
    route_specs = list(ACTION_COMMON_ROUTES)
    route_specs.extend(ACTION_SPECIFIC_ROUTES.get(action_id, ()))
    routes = {}
    for relative, section in route_specs:
        path = (SKILL / relative).resolve()
        if not path.is_relative_to(SKILL.resolve()) or not path.is_file():
            raise ValueError("Missing packaged action reference: " + relative)
        if section not in path.read_text(encoding="utf-8-sig"):
            raise ValueError("Missing action-reference section: " + relative + " / " + section)
        route = routes.setdefault(relative, {"path": relative, "sections": []})
        if section not in route["sections"]:
            route["sections"].append(section)
    return list(routes.values())


def interaction_actions(args):
    requested = list(dict.fromkeys(args.ids)) if args.action == "show-many" else [args.action_id]
    if not 1 <= len(requested) <= 20:
        raise ValueError("show-many requires 1..20 exact action IDs")
    full = args.full or bool(args.output)
    parameter_key = getattr(args, "parameter", None)

    action_catalog = load(ACTION_CATALOG)
    parameter_catalog = load(PARAMETER_VALUE_CATALOG)
    definitions = action_catalog.get("actions", [])
    by_id = {item["id"]: item for item in definitions if isinstance(item, dict) and item.get("id")}
    parameter_types = parameter_catalog.get("types", {})
    action_key_rules = parameter_catalog.get("actionKeyRules", {})
    action_authoring = action_catalog.get("authoringContract", {})
    authoring_types = action_authoring.get("parameterTypes", {})
    runtime_effects = action_authoring.get("runtimeEffectsByActionId", {})

    results = []
    query_errors = []
    for action_id in requested:
        definition = by_id.get(action_id)
        if definition is None:
            query_errors.append({"requestedActionId": action_id, "error": "Unknown exact action ID"})
            continue
        parameters = definition.get("parameters", [])
        if parameter_key is not None:
            parameters = [parameter for parameter in parameters if parameter.get("key") == parameter_key]
            if not parameters:
                query_errors.append({"requestedActionId": action_id, "parameter": parameter_key,
                                     "error": "Unknown exact parameter key"})
                continue
            definition = {**definition, "parameters": parameters}
        referenced_types = list(dict.fromkeys(
            parameter.get("type") for parameter in parameters
            if isinstance(parameter, dict) and isinstance(parameter.get("type"), str)
        ))
        missing_contracts = [name for name in referenced_types
                             if name not in parameter_types or name not in authoring_types]
        if missing_contracts:
            query_errors.append({"requestedActionId": action_id,
                                 "error": "Missing referenced parameter-type contract",
                                 "parameterTypes": missing_contracts})
            continue
        rule_prefix = action_id if parameter_key is None else action_id + "." + parameter_key
        result = {
            "requestedActionId": action_id,
            "actionDefinition": definition,
        }
        if full or parameter_key is not None:
            result["parameterTypeContracts"] = {name: parameter_types[name] for name in referenced_types}
            result["parameterTypeAuthoring"] = {name: authoring_types[name] for name in referenced_types}
        result.update({
            "actionKeyRules": {key: value for key, value in action_key_rules.items()
                               if key in (action_id, rule_prefix) or key.startswith(rule_prefix + ".")},
            "runtimeEffects": runtime_effects.get(action_id, []),
            "semanticRoutes": semantic_routes_for_action(action_id),
        })
        results.append(result)

    if query_errors:
        emit({"success": False, "count": len(requested),
              "error": "One or more exact action queries failed" + ("; no output file was written" if args.output else ""),
              "queryErrors": query_errors})
        return 1

    document = {
        "success": True,
        "requestedIds": requested,
    }
    if full:
        document["sourceCatalogs"] = {
            "actions": {"path": "catalogs/config/interaction_actions_v2.json",
                        "schemaVersion": action_catalog.get("schemaVersion")},
            "parameterValueContracts": {
                "path": "catalogs/config/interaction_parameter_values_v2.json",
                "schemaVersion": parameter_catalog.get("schemaVersion"),
                "authority": parameter_catalog.get("authority"),
                "parameterMetadata": parameter_catalog.get("parameterMetadata"),
            },
        }
    document.update(count=len(results), results=results)
    if args.output:
        saved = write_external_json(args.output, document)
        emit({"success": True, "count": len(results), **saved})
    else:
        emit(document)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    domains = parser.add_subparsers(dest="domain", required=True)
    for domain in ("devices", "controls", "settings"):
        sub = domains.add_parser(domain)
        actions = sub.add_subparsers(dest="action", required=True)
        search = actions.add_parser("search")
        search.add_argument("query")
        search.add_argument("--limit", type=int, help="Limit the total number of matches; stdout pages by byte budget by default")
        search.add_argument("--full", action="store_true", help="Include the complete catalog record for every match")
        add_budget_args(search)
        show = actions.add_parser("show")
        add_budget_args(show)
        if domain == "devices":
            show.add_argument("driver_id")
            show.add_argument("--model")
            show.add_argument("--interface")
            metadata = show.add_mutually_exclusive_group()
            metadata.add_argument("--raw", action="store_true", help="Include every unfiltered metadata row")
            metadata.add_argument("--section", help="Return rows from one exact unfiltered metadata section")
            show.add_argument("--full", action="store_true", help="Include all model candidates with an exact model/interface selection")
            show.add_argument("--draft-mode", choices=("wizardInitial", "metadataPreset"),
                              help="Return typed new-device defaults for one exact model/interface; never assign ID/location/enabled")
        elif domain == "controls":
            show.add_argument("control_type")
            show.add_argument("--property", help="Return exact fields matching a final key or full path")
            detail = show.add_mutually_exclusive_group()
            detail.add_argument("--compact", action="store_true", default=True, help="Omit the complete field list (default)")
            detail.add_argument("--full", dest="compact", action="store_false", help="Include the complete field list")
            many = actions.add_parser("show-many", help="Return typed defaults and semantic routes for multiple exact types")
            many.add_argument("types", nargs="+")
            many.add_argument("--full", action="store_true", help="Include the complete field lists")
            many.add_argument("--brief", action="store_true",
                              help="List native type, size and defaults file only. No default values.")
            many.add_argument("--output", type=Path,
                              help="Write the full UTF-8 result to a new JSON file outside the skill directory")
            add_budget_args(many)
        else:
            show.add_argument("set_name")
    action_domain = domains.add_parser("actions", help="Query exact interaction action definitions and referenced contracts")
    action_commands = action_domain.add_subparsers(dest="action", required=True)
    action_show = action_commands.add_parser("show", help="Return the definition of one exact action ID")
    action_show.add_argument("action_id")
    action_show.add_argument("--parameter", help="Return one exact parameter and its value contract")
    action_many = action_commands.add_parser("show-many", help="Return definitions for exact action IDs")
    action_many.add_argument("ids", nargs="+")
    for action in (action_show, action_many):
        action.add_argument("--full", action="store_true", help="Include referenced parameter value contracts and authoring status")
        action.add_argument("--output", type=Path,
                            help="Write the full UTF-8 result to a new JSON file outside the skill directory")
        add_budget_args(action)
    args = parser.parse_args()
    if getattr(args, "limit", None) is not None and args.limit < 1:
        raise ValueError("--limit must be positive")
    file_output = getattr(args, "output", None)
    if file_output and args.cursor is not None:
        raise ValueError("--cursor cannot be used with --output")
    if getattr(args, "section", None) is not None and (args.model or args.interface or args.draft_mode or
                                                        args.driver_id.casefold() == "local_hmi"):
        raise ValueError("--section requires a plugin driver without a model/interface or draft selection")
    captured = io.StringIO()
    with redirect_stdout(captured):
        code = {"devices": devices, "controls": controls, "settings": settings,
                "actions": interaction_actions}[args.domain](args)
    print(render(json.loads(captured.getvalue()), 0 if file_output else args.max_bytes, args.cursor))
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
        print(render({"success": False, "error": type(error).__name__ + ": " + str(error)}, 0))
        sys.exit(1)
