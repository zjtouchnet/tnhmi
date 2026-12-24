"""Get task documents, control defaults, picture presets and Lua signatures in one call.

Read-only; no source checkout or running designer needed. Picture requests use
the shipped static C++ helper once; other context queries remain stdlib scripts.
Example: python scripts/authoring_context.py --tasks create-basic-project add-control choose-or-replace-picture --controls label pipe picture --pictures requests.json
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import re
from pathlib import Path
import subprocess
import sys
import time
import uuid

SKILL = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(SKILL / "scripts"))
from control_animations import discover
import control_choices
from lua_api import context_queries
from picture_lookup import Lookup, batch_requests, native_helper_path, shortlist
from response_budget import add_budget_args, render


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def command(script, *args):
    if (script == "catalog.py" and args[:2] == ("controls","show-many")
            and 2 < len(args) <= 22 and all(not name.startswith("-") for name in args[2:])):
        return control_batch(*args[2:])
    if script == "catalog.py":
        # Consume the complete child result. Budget only the public stdout.
        args = (*args, "--max-bytes", "0")
    started = time.perf_counter()
    run = subprocess.run([sys.executable, "-X", "utf8", str(SKILL / "scripts" / script), *args],
                         capture_output=True, encoding="utf-8", timeout=60)
    try:
        result = json.loads(run.stdout)
    except ValueError:
        result = {"error": run.stderr or run.stdout}
    return {"exitCode": run.returncode, "data": result,
            "elapsedMs": round((time.perf_counter() - started) * 1000, 3)}


def control_batch(*names):
    """Return the same compact control batch without a second Python process."""
    import catalog
    from types import SimpleNamespace
    started = time.perf_counter()
    rows = []
    try:
        code = catalog.controls(SimpleNamespace(action="show-many", types=names, full=False, output=None),
                                rows.append)
        result = rows[0]
    except (OSError, ValueError, KeyError, TypeError) as error:
        code, result = 1, {"success": False, "error": type(error).__name__ + ": " + str(error)}
    return {"exitCode": code, "data": result,
            "elapsedMs": round((time.perf_counter() - started) * 1000, 3)}


def preferred_pictures(requests, selections):
    """Do not turn a missing position count into an unrelated keyword hit."""
    valid = [row for row in requests if selections.get(row["id"]) != []]
    result = native_pictures(valid) if valid else {
        "exitCode": 0, "data": {"success": True, "results": []}, "elapsedMs": 0}
    if not selections or result["exitCode"]:
        return result
    live = iter(result["data"]["results"])
    rows = []
    for request in requests:
        choices = selections.get(request["id"])
        if choices == []:
            rows.append({"id": request["id"], "query": request["query"], "status": "not-found",
                         "items": [], "reason": "No compatible switch type, style or count."})
            continue
        row = next(live)
        if choices:
            if not row.get("items") or not control_choices.validate(choices[0], row["items"][0]):
                row.update(status="not-found", items=[], reason="Live gallery does not match selected group.")
        rows.append(row)
    result["data"]["results"] = rows
    return result


def native_pictures(requests):
    """Query the native gallery in one batch, splitting at its output limit."""
    if native_helper_path() is None:
        return {"exitCode": 127, "data": {"success": False,
            "error": "Static hmi_picture_query.exe not found; supply TN_HMI_PICTURE_QUERY_PATH or the installed designer path. No Python picture fallback."},
            "elapsedMs": 0}
    started = time.perf_counter()
    lookup = Lookup()
    try:
        rows = lookup._canonical_native(requests, split_large=True)
        if any(
            not item.get("presetComplete") or not isinstance(item.get("preset"), dict)
            for result in rows for item in result.get("items", [])
        ):
            raise ValueError("The installed picture tool does not return complete presets; update the native tool.")
        data = {**lookup.last_metadata, "results": rows}
    except (OSError, ValueError, KeyError, TypeError) as error:
        data = {"success": False, "error": str(error)}
    return {"exitCode": 0 if data["success"] else 1, "data": data,
            "elapsedMs": round((time.perf_counter() - started) * 1000, 3)}


def split_identifiers(values, *, case_insensitive=False):
    """Expand shell-separated and comma-separated identifiers, then deduplicate."""
    expanded = []
    seen = set()
    for value in values:
        if not isinstance(value, str):
            raise ValueError("Control types and Lua queries must be strings")
        for part in re.split(r"[,，]", value):
            name = part.strip()
            if not name:
                continue
            key = name.casefold() if case_insensitive else name
            if key not in seen:
                seen.add(key)
                expanded.append(name)
    return expanded


def compact_controls(data, properties):
    """Return only requested fields; the builder supplies complete defaults."""
    output = []
    for item in data.get("results", []):
        if not item.get("success"):
            output.append(item)
            continue
        entry = item["catalogEntry"]
        fields = read_json(SKILL / "catalogs/controls" / entry["fields"]).get("fields", []) if properties else []
        selected = [field for field in fields if any(
            query.casefold() in (str(field.get("pathComponents", [""])[-1]).casefold(),
                                 ".".join(map(str, field.get("pathComponents", []))).casefold())
            for query in properties)]
        schema_file = SKILL / "catalogs/controls/controls" / (entry["widgetType"] + ".schema.json")
        schema = read_json(schema_file) if properties and schema_file.is_file() else {}
        optional = schema.get("optionalPropertyDefs", [])
        restricted = set(schema.get("nonAuthoritativeDedicatedPaths", []))
        runtime_contracts = [field for field in optional if field.get("sourceLayer") != "runtime-marker" and any(
            query.casefold() in (str(field.get("path", "")).casefold(),
                                 str(field.get("path", "")).rsplit(".", 1)[-1].casefold())
            for query in properties)]
        coverage = item.get("semanticCoverage") or {}
        references = list(coverage.get("mustRead", coverage.get("references", [])))
        # The packaged semantic-coverage catalog publishes one topic under
        # semanticReference. Preserve it even when an optional/runtime field
        # has no authoritative default entry; absence must not force a second
        # full-default query or be mistaken for unsupported behavior.
        reference = coverage.get("semanticReference")
        if reference and reference not in references:
            references.append(reference)
        output.append({"success": True, "requestedType": item["requestedType"],
                       **({"authoringHint": item["authoringHint"]} if "authoringHint" in item else {}),
                       "widgetType": entry["widgetType"],
                       "animationCapabilities": discover(entry["widgetType"], properties),
                       "defaultSize": item.get("defaults", {}).get("defaultSize"),
                       "fields": selected, "fieldQueryKeys": list(properties),
                       "runtimeContracts": runtime_contracts,
                       "dedicatedOnlyPaths": [f["path"] for f in runtime_contracts if f["path"] in restricted],
                       "runtimeContractSource": str(schema_file.relative_to(SKILL)) if runtime_contracts else None,
                       "catalogEntry": entry,
                       "semanticReferences": references,
                       "fullQuery": "catalog.py controls show " + item["requestedType"] + " --full",
                       "warning": "Do not infer generic write permission for dedicatedOnlyPaths. No field match is not proof of unsupported functionality. Query the exact contract if needed; defaults are supplied by page_builder."})
    result = {"success": data.get("success", False), "results": output}
    requested = list(dict.fromkeys(item["requestedType"] for item in output if item.get("success")))
    if requested:
        result["fullQueryBatch"] = "python scripts/catalog.py controls show-many " + " ".join(requested)
    return result


def compact_runtime_rules(controls):
    """Quote relevant rows of the maintained guide, not native property defaults."""
    source = "references/verification/runtime-operation-matrix.md"
    prefixes = {
        "button": ("button、", "页面导航"),
        "function_key": ("button、", "页面导航"),
        "combo_button": ("combo_button组合按钮",),
        "color_button": ("调色按钮 color_button",),
        "set_bit": ("button、",), "set_word": ("button、",),
        "checkbox": ("checkbox/",), "radiobutton": ("checkbox/",),
        "switch-gauge": ("checkbox/",),
        "edit": ("edit普通输入", "密码输入"), "mult_edit": ("专用mult_edit",),
        "combobox": ("单选combobox", "可编辑/多选选择器"),
        "listbox": ("单选listbox", "可编辑/多选选择器"),
        "tree": ("tree",), "grid": ("grid",),
        "slider": ("slider",), "knob": ("knob",),
    }
    wanted = tuple(dict.fromkeys(prefix for kind in controls
                                for prefix in prefixes.get(kind.casefold(), ())))
    rows = []
    for line in (SKILL / source).read_text(encoding="utf-8-sig").splitlines():
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) == 4 and wanted and cells[0].startswith(wanted):
            rows.append(dict(zip(("target", "operation", "observations", "pitfalls"), cells)))
    return {"sourceDocument": source, "requestedControlTypes": list(controls), "rows": rows,
            "unmappedControlTypes": [kind for kind in controls if kind.casefold() not in prefixes],
            "boundary": "Documentation only: confirm the current tool schema and artifact scope. These are operation/observation rules, not saved props or proof that a bundle supports every operation. Missing observations are not false/zero/empty. visible=true and complete text do not prove an unobscured control or unclipped pixels. For data bindings, distinguish the authorized test source from static control defaults. Compute expectations from the request, retain failed receipts, and do not repeat an unchanged failed request or an action already dispatched."}


def build(tasks, controls=(), pictures=None, lua=(), picture_queries=(), *, detail="full", properties=()):
    if detail not in ("compact", "full"):
        raise ValueError("detail must be compact or full")
    if len(properties) > 40 or any(not isinstance(key, str) for key in properties):
        raise ValueError("Maximum 40 property queries")
    tasks = list(dict.fromkeys(tasks))
    # Commas separate published method identifiers, never part of an API name.
    controls = split_identifiers(controls, case_insensitive=True)
    lua = split_identifiers(lua)
    index = read_json(SKILL / "catalogs/task-index.json")
    routes = {item["id"]: item for item in index["tasks"]}
    unknown = [task for task in tasks if task not in routes]
    if unknown:
        raise ValueError("Unknown task: " + ", ".join(unknown) + "; available: " + ", ".join(routes))
    if len(tasks) > 20 or len(controls) > 20 or len(lua) > 20:
        raise ValueError(
            "Maximum 20 task routes, 20 expanded control types and 20 Lua queries"
        )
    selections = {}
    if pictures is not None and picture_queries:
        raise ValueError("Choose --pictures JSON file or --picture-query strings, not both")
    if len(picture_queries) > 30:
        raise ValueError("Maximum 30 picture queries")
    if pictures is not None:
        if isinstance(pictures, list):
            payload = pictures
        else:
            path = Path(pictures)
            if not path.is_file():
                raise ValueError("--pictures requires an existing requests JSON file; for plain names use --picture-query \"离心泵\" \"设置图标\"")
            payload = read_json(path)
        requests = payload.get("requests") if isinstance(payload, dict) else payload
        requests = batch_requests(requests)
    else:
        # Only plain, exact vessel names are preferences. Explicit gallery
        # requests above keep all their filters and source selections.
        choices = read_json(SKILL / "assets/ui-style/vessel-choices.json") if picture_queries else {}
        requests = []
        for index, query in enumerate(picture_queries):
            if not isinstance(query, str) or not query.strip():
                raise ValueError("A picture query must be a non-empty string")
            preferred = choices.get(query.strip())
            candidates = control_choices.select(query) if not preferred else None
            if candidates is not None:
                selections[str(index)] = candidates
                if candidates and candidates[0].get("widgetType"):
                    native_type = candidates[0]["widgetType"]
                    if native_type not in controls:
                        if len(controls) >= 20:
                            raise ValueError("Maximum 20 expanded control types including native switches")
                        controls.append(native_type)
                    continue
                if candidates:
                    preferred = candidates[0]["file"]
            target = {"shortFileName": preferred} if preferred else {"query": query}
            requests.append({"id": str(index), **target, "limit": 1})
    paths = list(dict.fromkeys(path for task in tasks for path in routes[task].get("mustRead", [])))
    documents = []
    for name in paths:
        path = (SKILL / name).resolve()
        if not path.is_relative_to(SKILL) or not path.is_file():
            raise ValueError("Invalid packaged document: " + name)
        documents.append({"path": name, **({"content": path.read_text(encoding="utf-8-sig")}
                                          if detail == "full" else {})})
    result = {"success": True, "skillRoot": str(SKILL), "tasks": tasks,
              "documents": documents, "routes": [routes[task] for task in tasks],
              "policy": "These are the full mustRead documents for the requested tasks. Do not re-read the same files. Write the first working project now; only consult optional/source evidence for a specifically missing or conflicting contract. Preserve unrequested fields and IDs. Check, render and read the final PNG before claiming completion."}
    result["detail"] = detail
    if detail == "compact":
        result["policy"] = "This is a task index, not full documentation or validation. Read only the linked contract needed for the requested change; use --detail full when full task documents are needed. Do not load the full library/history or reread unchanged results. Same-page changes use one page_builder update with the inspected hash. Verification follows the user's scope and affected behavior."
        result["editCommands"] = {
            "discoverUnknownIds": "page_builder.py list --page <target.tui> --types <native types...> --limit 40 (or --find-text <text>); bounded IDs/text summaries only",
            "inspect": "page_builder.py inspect --page <target.tui> --ids <IDs...> --properties <literal keys...>",
            "update": "page_builder.py update --page <target.tui> --expected-sha256 <inspected hash> --spec <one batch.json or ->"
        }
        result["editCommands"]["updateSpec"] = {"changes": [{"id": "<existing widgetId>", "props": {}}]}
        result["editCommands"]["writeKeys"] = "changes modifies existing widgets; widgets adds controls. Use props for writes; properties is only an inspect result, not an update key."
    device_tasks = {"add-device-and-points", "modify-device-and-points", "manage-device-point-bindings",
                    "batch-edit-points", "delete-device-or-points", "bind-control"}
    selected_tasks = set(tasks)
    if "write-custom-lua" in selected_tasks:
        result["protocolSelection"] = {
            "designer": "hmi_device_catalog_query → hmi_device_add → hmi_external_plc_apply",
            "offline": "python -B scripts/catalog.py devices search <型号或协议>",
            "standard": "add-device-and-points",
            "rule": routes["write-custom-lua"]["scope"],
        }
        if selected_tasks == {"write-custom-lua"}:
            result.pop("editCommands", None)
            result["policy"] = result["protocolSelection"]["rule"]
    existing_tasks = {"continue-project-task", "modify-existing-project", "modify-control",
                      "modify-control-structure", "modify-page-structure", "bind-control",
                      "modify-device-and-points", "manage-device-point-bindings", "batch-edit-points",
                      "delete-device-or-points", "configure-button-interaction", "write-lua"}
    if selected_tasks & existing_tasks and "create-basic-project" not in selected_tasks:
        result["projectLookup"] = {
            "inspect": "python scripts/hmi.py inspect <project>",
            "trace": "python scripts/hmi.py trace <project> --page <ui_code> --widget <widgetId>",
            "widgetRefs": "python scripts/hmi.py refs <project> --page <ui_code> --widget <widgetId>",
            "pageRefs": "python scripts/hmi.py refs <project> --page <ui_code>",
            "pointRefs": "python scripts/hmi.py refs <project> --point <pointId>",
            "scope": "Use the needed read-only queries on current files. Match ui_code and exact widgetId together. "
                     "Trace follows outgoing actions and Lua on one page. Use refs for incoming or cross-page dependencies. "
                     "Continue with --offset nextOffset while present. Resolve needsReview before changing a target. "
                     "Keep manual overrides and re-read changed hashes."
        }
        if detail == "full":
            result["policy"] = ("Use the included documents and projectLookup for the requested edits. "
                                "Read the affected files and preserve unrelated fields, IDs, scripts and individual overrides. "
                                "Verify the affected scope after editing.")
    verification_only = selected_tasks == {"verify-runtime-interaction"}
    if "verify-runtime-interaction" in selected_tasks and detail == "compact":
        result["runtimeVerification"] = compact_runtime_rules(controls)
        if verification_only:
            result.pop("editCommands", None)
            result["policy"] = "Use the target-specific runtimeVerification rows and actual native status/schema. This read-only verification route intentionally omits saved control defaults and edit commands: props are not runtime observations. Read the linked guide only for missing details; do not reload unrelated controls or histories."
    if selected_tasks & device_tasks:
        result["deviceCommands"] = {
            "inspect": "hmi_tasks.py device-inspect --project <project.tnp> (optionally --device-ids <IDs...> or --point-ids <IDs...>)",
            "plan": "hmi_tasks.py device-plan --project <project.tnp> --spec <operations.json> --output <new-plan.json>",
            "apply": "hmi_tasks.py device-apply --project <project.tnp> --plan <plan.json> --plan-sha256 <returned SHA256> --receipt <new-receipt.json>",
            "contract": "references/devices/device-point-binding-workflow.md",
            "scope": "Optional helper for native device CRUD, supported point batches and registered-point bindings. Its numeric adapters cover LOCAL LB/LW/RW and generic modbus_tcp only; these are helper limits, not all designer capabilities. No automatic driver/model migration or dynamic Lua rewriting.",
            "bindingBranch": "Registered point: device-inspect then binding.set/binding.batch in device-plan. Direct address, expression or specialized nested binding: actual control contract and page_builder; never create a point just to fit this helper.",
            "guards": "Use the actual snapshot and plan hashes; preserve unknown data. Do not bypass a rejected structural operation with scalar edits or claim file commit as runtime/PLC verification."
        }
        if selected_tasks <= device_tasks - {"bind-control"} and not controls:
            result.pop("editCommands", None)
            result["policy"] = "Directly edit the actual native device/point JSON using the linked file-authoring contract. deviceCommands are optional helpers, not a mandatory planning layer. Read actual target IDs/fields and needed references once; query exact metadata only for unknown selection, missing values, readiness or changed address semantics. Preserve unknown data. Do not bypass permissions, stale-source, read-only or unsafe-reference protections, query Lua protocol APIs or claim communication proof from file edits."
        else:
            result["policy"] += " Device/registered-point tasks use deviceCommands; page editCommands apply only to requested UI changes or the direct-address/expression/specialized binding branch."
    structure_tasks = {"modify-control-structure", "modify-page-structure"}
    if selected_tasks & structure_tasks:
        result["structuralFileEditing"] = {
            "mode": "direct-native-file-edit",
            "contract": "references/pages/structural-file-editing.md",
            "files": [".tui", "paired .lua when affected", ".tnp when home/order/references change"],
            "workflow": "Read actual targets and references once; make one coherent edit per file with existing read/edit/write tools; re-read conflicts and verify only affected scope.",
            "existingHelpers": "With Python, hmi.py apply/undo supports addWidget, copyWidgets and removeWidget on existing pages plus paired Lua replaceText and appendText in one round. Use tempRef for allocated CIDs. For page creation/renaming or other unsupported structures use direct file edits. No MCP required.",
            "preserve": "Unknown fields, typed presets, original IDs, unrelated scripts/actions and source encoding. Remap only real copied/deleted/renamed references. Do not add runtime Lua or a new batch executor for design structure."
        }
        if selected_tasks <= structure_tasks:
            result.pop("editCommands", None)
            result["policy"] = "Use structuralFileEditing and the linked native-file contract. Existing file editing is the authoring path; do not invent a Lua/CLI structure layer. Read only affected records, keep a coherent cross-file change set and preserve unrequested data. Existing helper limits do not prohibit authorized direct file edits; never bypass host write/permission rejections. No old-case reruns or product build for skill maintenance."
        else:
            result["policy"] += " Structural identity/array operations use structuralFileEditing directly; generic editCommands apply only where the existing helper actually supports the requested operation."
    if not verification_only and selected_tasks & {"create-basic-project", "add-control", "choose-or-replace-picture"}:
        result["policy"] += " 新建罐、釜、料斗优先查 03_容器 的动态液位 SVG + picture，核对 value 量程与绘制。"
    if not verification_only and selected_tasks & {"create-basic-project", "add-control"}:
        result["policy"] += ' 仪表盘优先系统图库 00_常用/06_仪表盘 动态 SVG + picture。只读数值用 lcd 的 displayStyle:"text"，布尔状态用 bit_lamp 配文字，输入用 edit。'
    with ThreadPoolExecutor(max_workers=4) as pool:
        work = {}
        if controls and not verification_only:
            work["controls"] = pool.submit(command, "catalog.py", "controls", "show-many", *controls)
        if selections:
            result["controlSelections"] = {
                key: {"query": picture_queries[int(key)], "choice": rows[0] if rows else None,
                      "alternativeIds": [r["id"] for r in rows[1:5]]}
                for key, rows in selections.items()}
            result["policy"] += " 按 controlSelections 选型。切换用内置 switch-gauge，直接取 controls。只读反馈不配写入或点击，帧数不等于档位。"
        if requests:
            if selections:
                work["pictures"] = pool.submit(preferred_pictures, requests, selections)
            else:
                work["pictures"] = pool.submit(native_pictures, requests)
        queries = context_queries(lua, full=detail == "full")
        for key, future in work.items():
            queries[key] = future.result()
        for key, query in queries.items():
            result[key] = query
            if key == "controls" and detail == "compact":
                result[key]["data"] = compact_controls(result[key]["data"], properties)
            if result[key]["exitCode"] != 0:
                result["success"] = False
                data = result[key]["data"]
                failed = [item for item in data.get("results", []) if not item.get("success", True)]
                for item in failed or [data]:
                    result.setdefault("queryErrors", []).append({
                        "query": key,
                        **{name: value for name, value in item.items()
                           if name in ("requestedType", "error", "controlType", "replacement", "suggestedControlType")}
                    })
            if key == "pictures" and result[key]["exitCode"] == 0:
                unresolved = [item.get("id") for item in result[key]["data"].get("results", [])
                              if item.get("status") == "not-found"]
                result["unresolvedPictureRequests"] = unresolved
                if unresolved:
                    result["success"] = False
    return result


def save_parts(result, directory):
    """Save the complete JSON and bounded reading parts outside the skill."""
    directory = directory.resolve()
    if directory.is_relative_to(SKILL):
        raise ValueError("Context output must be outside the read-only skill library")
    output = directory / ("context-" + uuid.uuid4().hex[:12])
    records = [{"kind": "policy", "skillRoot": result["skillRoot"], "tasks": result["tasks"],
                "policy": result["policy"], "routes": result["routes"]}]
    records += [{"kind": "document", **doc} for doc in result["documents"]]
    for key, value in result.items():
        if key in ("deviceCommands", "editCommands", "structuralFileEditing", "runtimeVerification", "projectLookup",
                   "protocolSelection"):
            records.append({"kind": key, "data": value})
        elif key == "controls" and "results" in value["data"]:
            records += [{"kind": "control", "data": item} for item in value["data"]["results"]]
        elif key == "pictures" and "results" in value["data"]:
            records += [{"kind": "picture-request", "data": item} for item in value["data"]["results"]]
        elif key.startswith("lua:") or key in ("controls", "pictures"):
            records.append({"kind": key, **value})
    chunks = []
    pending = []
    def flush():
        if pending:
            chunks.append(("\n\n".join(pending), len(pending)))
            pending.clear()
    for record in records:
        if record["kind"] == "document" and "content" in record:
            block = "## Packaged document: " + record["path"] + "\n\n" + record["content"]
        else:
            block = "## " + record["kind"] + "\n\n```json\n" + json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n```\n"
        if fits_part(block):
            if not fits_part("\n\n".join([*pending, block])):
                flush()
            pending.append(block)
        else:
            flush()
            chunks.extend((part, 1) for part in split_part(block))
    flush()
    output.mkdir(parents=True, exist_ok=False)
    complete = output / "context.json"
    with complete.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, ensure_ascii=False, separators=(",", ":"))
        stream.write("\n")
    parts = []
    for number, (text, count) in enumerate(chunks, 1):
        path = output / ("part-%02d.md" % number)
        with path.open("w", encoding="utf-8", newline="\n") as stream:
            stream.write(text + "\n")
        parts.append({"path": str(path), "bytes": len(text.encode("utf-8")), "records": count})
    receipt = {"success": result["success"], "unresolvedPictureRequests": result.get("unresolvedPictureRequests", []),
            "queryErrors": result.get("queryErrors", []),
            "mustReadParts": parts, "output": str(output), "resultFile": str(complete),
            "instruction": ("Read only the relevant records from resultFile by path. Use parts for selected defaults and routes."
                            if result.get("detail") == "compact" else
                            "Use resultFile for exact JSON. Read only needed parts in order; do not reload source catalogs.")}
    manifest = output / "parts.json"
    receipt["partsFile"] = str(manifest)
    with manifest.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(receipt, stream, ensure_ascii=False, separators=(",", ":"))
        stream.write("\n")
    return receipt


def fits_part(text):
    return len(text.encode("utf-8")) <= 40000 and text.count("\n") <= 1800


def split_part(text):
    remaining = text.encode("utf-8")
    while remaining:
        prefix = remaining[:40000]
        lines = prefix.split(b"\n", 1801)
        if len(lines) > 1801:
            prefix = b"\n".join(lines[:1800]) + b"\n"
        # A byte boundary can fall inside one UTF-8 code point. Its complete
        # bytes remain at the start of the next part.
        part = prefix.decode("utf-8", errors="ignore")
        yield part
        remaining = remaining[len(part.encode("utf-8")):]


def stdout_context(result):
    """Keep content stable across lookups and keep image presets on demand."""
    projected = {}
    for key, value in result.items():
        if key in ("controls", "pictures") or key.startswith("lua:"):
            value = {field: item for field, item in value.items() if field != "elapsedMs"}
            if key == "pictures":
                data = {field: item for field, item in value["data"].items() if field != "elapsedMs"}
                if result["detail"] == "compact" and "results" in data:
                    data["results"] = [shortlist(row) for row in data["results"]]
                    data["shortlistOnly"] = True
                    data["instruction"] = "Select a candidate by its original basename and review status. Read the complete preset for the selected appearance before authoring."
                    data["presetLookup"] = "python scripts/picture_lookup.py show <matchedSource or shortFileName> --output <new-file.json>"
                value["data"] = data
        projected[key] = value
    return projected


def context_request(args):
    if not args.request_file:
        if not args.tasks:
            raise ValueError("Provide --tasks or --request-file")
        return {"tasks": args.tasks, "controls": args.controls or (), "pictures": args.pictures,
                "lua": args.lua or (), "picture_queries": args.picture_query or (),
                "detail": args.detail or "compact", "properties": args.properties or ()}
    if any(value is not None for value in (args.tasks, args.controls, args.pictures, args.lua,
                                           args.picture_query, args.detail, args.properties)):
        raise ValueError("--request-file supplies the query and cannot be combined with individual query arguments")
    path = None if args.request_file == "-" else Path(args.request_file).resolve()
    data = read_json(path) if path else json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("The context request must be a JSON object")
    list_fields = {"tasks", "controls", "lua", "pictureQueries", "properties"}
    extra = data.keys() - list_fields - {"pictures", "detail"}
    if extra:
        raise ValueError("Unknown context request fields: " + ", ".join(sorted(extra)))
    for key in list_fields:
        values = data.get(key, [])
        if not isinstance(values, list) or any(not isinstance(value, str) or not value.strip() for value in values):
            raise ValueError(key + " must be a JSON array of nonempty strings")
    if not data.get("tasks"):
        raise ValueError("The context request requires at least one task")
    pictures = data.get("pictures")
    if isinstance(pictures, str) and pictures.strip():
        pictures = (path.parent if path else Path.cwd()) / pictures
    elif pictures is not None and not isinstance(pictures, list):
        raise ValueError("pictures must be a requests file path or a JSON array of picture request objects")
    return {"tasks": data["tasks"], "controls": data.get("controls", ()), "pictures": pictures,
            "lua": data.get("lua", ()), "picture_queries": data.get("pictureQueries", ()),
            "detail": data.get("detail", "compact"), "properties": data.get("properties", ())}


CLI_EXAMPLE = "python scripts/authoring_context.py --tasks add-control --controls label button --properties text textStyle"


class ContextArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        # Native compaction can discard a previously read CLI signature. Give
        # one runnable recovery example; never guess tasks or execute a repair.
        print(json.dumps({"success": False, "error": message,
                          "example": CLI_EXAMPLE}, ensure_ascii=False))
        self.exit(2)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = ContextArgumentParser(description=__doc__)
    parser.add_argument("--tasks", nargs="+", help="Task route IDs")
    parser.add_argument("--request-file", help="Read the context request from a UTF-8 JSON file or - for stdin")
    parser.add_argument("--detail", choices=("compact", "full"),
                        help="Default: small task routes and selected fields, not complete documents")
    parser.add_argument("--properties", nargs="*", help="Exact control field keys needed this round")
    parser.add_argument("--controls", nargs="*",
                        help="Native target types; verification-only tasks return operation rules without saved defaults")
    parser.add_argument("--pictures", type=Path)
    parser.add_argument("--picture-query", nargs="+", help="Plain image search strings; no requests file needed")
    parser.add_argument("--lua", nargs="*")
    parser.add_argument("--output", type=Path, help="Write bounded complete parts to an isolated project scratch directory")
    add_budget_args(parser)
    args = parser.parse_args()
    if args.output and args.cursor is not None:
        parser.error("Use --cursor for read-only stdout continuation without --output")
    try:
        result = build(**context_request(args))
        if args.output:
            result = save_parts(result, args.output)
            if args.max_bytes and len(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) + 2 > args.max_bytes:
                result = {key: result[key] for key in ("success", "output", "resultFile", "partsFile")}
        else:
            result = stdout_context(result)
        encoded = render(result, 0 if args.output else args.max_bytes, args.cursor)
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        result = {"success": False, "error": str(error)}
        if str(error).startswith(("Unknown task:", "Provide --tasks")):
            result["example"] = CLI_EXAMPLE
        encoded = render(result, args.max_bytes)
    print(encoded)
    return 0 if result["success"] else 1


if __name__ == "__main__":
    sys.exit(main())
