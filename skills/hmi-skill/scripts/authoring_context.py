"""Get task documents, control defaults, picture presets and Lua signatures in one call.

Read-only; no source checkout or running designer needed. Picture requests use
the shipped static C++ helper once; other context queries remain stdlib scripts.
Example: python scripts/authoring_context.py --tasks create-basic-project add-control choose-or-replace-picture --controls label pipe picture --pictures requests.json
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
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


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def command(script, *args, input_text=None):
    started = time.perf_counter()
    run = subprocess.run([sys.executable, "-X", "utf8", str(SKILL / "scripts" / script), *args],
                         capture_output=True, encoding="utf-8", timeout=60, input=input_text)
    try:
        result = json.loads(run.stdout)
    except ValueError:
        result = {"error": run.stderr or run.stdout}
    return {"exitCode": run.returncode, "data": result,
            "elapsedMs": round((time.perf_counter() - started) * 1000, 3)}


def native_pictures(*args, input_text=None):
    """One complete picture query; never silently fall back to Python lookup."""
    candidates = []
    explicit = os.environ.get("TN_HMI_PICTURE_QUERY_PATH")
    if explicit:
        candidates.append(Path(explicit))
    elif os.environ.get("TN_HMI_DESIGNER_PATH"):
        candidates.append(Path(os.environ["TN_HMI_DESIGNER_PATH"]).parent
                          / "AI/resources/tools/hmi_picture_query.exe")
    else:
        candidates.append(SKILL.parent / "tools/hmi_picture_query.exe")
    executable = next((path for path in candidates if path.is_file()), None)
    if executable is None:
        return {"exitCode": 127, "data": {"success": False,
            "error": "Static hmi_picture_query.exe not found; supply TN_HMI_PICTURE_QUERY_PATH or the installed designer path. No Python picture fallback."},
            "elapsedMs": 0}
    started = time.perf_counter()
    run = subprocess.run([str(executable.resolve()), *args], capture_output=True,
                         encoding="utf-8", input=input_text, timeout=10)
    try:
        data = json.loads(run.stdout)
    except ValueError:
        data = {"success": False, "error": run.stderr or run.stdout or "Invalid native query JSON"}
    code = run.returncode
    if code == 0 and (not isinstance(data, dict) or not data.get("success")
            or not isinstance(data.get("results"), list) or not data["results"] or any(
            not item.get("presetComplete") or not isinstance(item.get("preset"), dict)
            for result in data.get("results", []) for item in result.get("items", []))):
        code = 1
        data = {"success": False, "error": "The installed picture tool does not return complete presets; update the native tool instead of running another Python lookup."}
    return {"exitCode": code, "data": data,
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
                       "widgetType": entry["widgetType"],
                       "animationCapabilities": discover(entry["widgetType"], properties),
                       "defaultSize": item.get("defaults", {}).get("defaultSize"),
                       "fields": selected, "fieldQueryKeys": list(properties),
                       "runtimeContracts": runtime_contracts,
                       "dedicatedOnlyPaths": [f["path"] for f in runtime_contracts if f["path"] in restricted],
                       "runtimeContractSource": str(schema_file.relative_to(SKILL)) if runtime_contracts else None,
                       "catalogEntry": entry,
                       "semanticReferences": references,
                       "fullQuery": "catalog.py controls show " + item["requestedType"],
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
    if pictures and picture_queries:
        raise ValueError("Choose --pictures JSON file or --picture-query strings, not both")
    if pictures and not Path(pictures).is_file():
        raise ValueError("--pictures requires an existing requests JSON file; for plain names use --picture-query \"离心泵\" \"设置图标\"")
    if len(picture_queries) > 30:
        raise ValueError("Maximum 30 picture queries")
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
    with ThreadPoolExecutor(max_workers=4) as pool:
        work = {}
        if controls and not verification_only:
            work["controls"] = pool.submit(command, "catalog.py", "controls", "show-many", *controls)
        if pictures:
            work["pictures"] = pool.submit(native_pictures, "batch", "--requests", str(Path(pictures).resolve()))
        elif picture_queries:
            payload = json.dumps({"requests": [{"id": str(index), "query": query, "limit": 1}
                                                for index, query in enumerate(picture_queries)]}, ensure_ascii=False)
            work["pictures"] = pool.submit(native_pictures, "batch", "--requests", "-", input_text=payload)
        for query in lua:
            work["lua:" + query] = pool.submit(command, "lua_api.py", query, "--max-examples", "1")
        for key, future in work.items():
            result[key] = future.result()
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
    """Bound each complete logical record below a conservative host tool-output limit."""
    directory = directory.resolve()
    if directory.is_relative_to(SKILL):
        raise ValueError("Context output must be outside the read-only skill library")
    output = directory / ("context-" + uuid.uuid4().hex[:12])
    records = [{"kind": "policy", "skillRoot": result["skillRoot"], "tasks": result["tasks"],
                "policy": result["policy"], "routes": result["routes"]}]
    records += [{"kind": "document", **doc} for doc in result["documents"]]
    for key, value in result.items():
        if key in ("deviceCommands", "editCommands", "structuralFileEditing", "runtimeVerification", "projectLookup"):
            records.append({"kind": key, "data": value})
        elif key == "controls" and "results" in value["data"]:
            records += [{"kind": "control", "data": item} for item in value["data"]["results"]]
        elif key == "pictures" and "results" in value["data"]:
            records += [{"kind": "picture-request", "data": item} for item in value["data"]["results"]]
        elif key.startswith("lua:") or key in ("controls", "pictures"):
            records.append({"kind": key, **value})
    chunks, pending = [], []
    def encode(items):
        blocks = []
        for item in items:
            if item["kind"] == "document" and "content" in item:
                blocks.append("## Packaged document: " + item["path"] + "\n\n" + item["content"])
            else:
                blocks.append("## " + item["kind"] + "\n\n```json\n" + json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n```\n")
        return "\n\n".join(blocks)
    for record in records:
        if len(encode([record]).encode("utf-8")) > 40000:
            raise ValueError("One logical record exceeds the bounded output; query it separately: " + record["kind"])
        if len(encode(pending + [record]).encode("utf-8")) > 40000 or encode(pending + [record]).count("\n") > 1800:
            chunks.append(pending)
            pending = []
        pending.append(record)
    if pending:
        chunks.append(pending)
    output.mkdir(parents=True, exist_ok=False)
    parts = []
    for number, chunk in enumerate(chunks, 1):
        path = output / ("part-%02d.md" % number)
        text = encode(chunk)
        with path.open("w", encoding="utf-8", newline="\n") as stream:
            stream.write(text + "\n")
        parts.append({"path": str(path), "bytes": len(text.encode("utf-8")), "records": len(chunk)})
    return {"success": result["success"], "unresolvedPictureRequests": result.get("unresolvedPictureRequests", []),
            "queryErrors": result.get("queryErrors", []),
            "mustReadParts": parts, "output": str(output),
            "instruction": ("Read the listed parts once. Compact parts contain routes/selected fields, not full reference content; consult only the needed references."
                            if result.get("detail") == "compact" else
                            "Read every listed part once; full requested documents are included. Do not reread the original documents or catalogs.")}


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
    parser.add_argument("--tasks", nargs="+", required=True)
    parser.add_argument("--detail", choices=("compact", "full"), default="compact",
                        help="Default: small task routes and selected fields, not complete documents")
    parser.add_argument("--properties", nargs="*", default=[], help="Exact control field keys needed this round")
    parser.add_argument("--controls", nargs="*", default=[],
                        help="Native target types; verification-only tasks return operation rules without saved defaults")
    parser.add_argument("--pictures", type=Path)
    parser.add_argument("--picture-query", nargs="+", default=[], help="Plain image search strings; no requests file needed")
    parser.add_argument("--lua", nargs="*", default=[])
    parser.add_argument("--output", type=Path, help="Write bounded complete parts to an isolated project scratch directory")
    args = parser.parse_args()
    try:
        result = build(args.tasks, args.controls, args.pictures, args.lua, args.picture_query,
                       detail=args.detail, properties=args.properties)
        if args.output:
            result = save_parts(result, args.output)
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        result = {"success": False, "error": str(error)}
        if str(error).startswith("Unknown task:"):
            result["example"] = CLI_EXAMPLE
    encoded = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
    if not args.output and len(encoded.encode("utf-8")) > 40000:
        result = {"success": False, "error": "Context exceeds 40 KiB; select fewer task/field queries or use --output for complete parts. Nothing was truncated."}
        encoded = json.dumps(result, ensure_ascii=False)
    print(encoded)
    return 0 if result["success"] else 1


if __name__ == "__main__":
    sys.exit(main())
