"""Generate a multi-page control fixture from a portable skill package only.

This is a source-format/default-render coverage fixture, not a configured PLC
project or a proof that every control interaction works. No TN program, C++
source, network connection, or third-party Python package is used.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import sys


SKILL = Path(__file__).resolve().parents[2]
INERT_TYPES = {
    "timer", "sync_plc", "button", "set_bit", "set_word", "function_key",
    "combo_button", "multi_state_switch", "edit", "mult_edit", "sci_edit",
    "checkbox", "radiobutton", "switch", "toggle_switch", "slider",
    "color_button", "toolbar", "dock", "recipe_view",
}


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2,
                               allow_nan=False) + "\n", encoding="utf-8")


def merge(left, right):
    result = copy.deepcopy(left)
    for key, value in right.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def readable_defaults(value):
    if isinstance(value, dict):
        return {k: readable_defaults(v) for k, v in value.items()}
    if isinstance(value, list):
        return [readable_defaults(v) for v in value]
    if isinstance(value, str) and value.startswith("@trs:"):
        return value[5:]
    # A fixed date makes repeated fixtures byte-for-byte reproducible.
    if isinstance(value, str) and value.startswith("@today:"):
        return {"yyyy-MM-dd": "2026-01-01", "yyyy-MM": "2026-01"}.get(
            value[7:], "2026-01-01")
    return value


def load_native_schemas(directory: Path | None):
    """Accept individual widgetSchema objects or arrays/wrappers of objects."""
    schemas = {}
    if directory is None:
        return schemas
    if not directory.exists():
        raise ValueError("Schema path does not exist: " + str(directory))

    def visit(value):
        if isinstance(value, dict):
            if (isinstance(value.get("defaultProperties"), dict)
                    and value.get("requestedType") and value.get("widgetType")):
                key = value["requestedType"]
                if key in schemas and schemas[key] != value:
                    raise ValueError("Conflicting native schema: " + key)
                schemas[key] = value
            else:
                for child in value.values():
                    if isinstance(child, (dict, list)):
                        visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    files = [directory] if directory.is_file() else sorted(directory.rglob("*.json"))
    for file in files:
        visit(read_json(file))
    return schemas


def reference_schema(skill: Path, entry):
    relative = entry.get("detailedReference")
    if not relative:
        return None
    path = (skill / "catalogs" / relative).resolve()
    if not path.is_relative_to((skill / "catalogs").resolve()):
        raise ValueError("Catalog reference escapes the package")
    return read_json(path)


def load_specs(skill: Path, schema_path: Path | None):
    index = read_json(skill / "catalogs/widget-types.json")
    defaults = read_json(skill / "catalogs/config/widget_default_props.json")
    native = load_native_schemas(schema_path)
    specs, missing, notices = [], [], []
    entries = {entry["widgetType"]: entry for entry in index["types"]}
    requested = [(key, entries[key], None) for key in sorted(entries)]
    for command in index.get("commands", []):
        # A gauge command already represented by its identical canonical type
        # is covered by that same fixture item; chart presets need distinct ones.
        if command["commandKey"] != command["widgetType"]:
            requested.append((command["commandKey"],
                              entries.get(command["widgetType"], {}), command))
    seen = set()
    for key, entry, command in requested:
        if key in seen:
            raise ValueError("Duplicate fixture request: " + key)
        seen.add(key)
        schema = native.get(key)
        if schema:
            props = copy.deepcopy(schema["defaultProperties"])
            widget_type = schema["widgetType"]
            size = schema.get("defaultSize", {})
            source = "native-widget-schema"
        elif command:
            missing.append({"requestedType": key,
                            "reason": "Exact BCG command defaultProperties are absent"})
            continue
        else:
            schema = reference_schema(skill, entry)
            widget_type = key
            if schema:
                props = copy.deepcopy(schema.get("defaultProps", {}))
                size = schema.get("defaultLayout", {})
                source = entry["detailedReference"]
            elif key in defaults.get("typeProps", {}):
                props = merge(defaults.get("baseSurfaceProps", {}),
                              defaults["typeProps"][key])
                size = {}
                source = "config/widget_default_props.json"
                notices.append({"requestedType": key,
                                "reason": "Config defaults only; no dedicated schema"})
            else:
                missing.append({"requestedType": key,
                                "reason": "No packaged native schema or type defaults"})
                continue
        if command:
            # Some schemas report chart as canonical; retain the command key.
            props["bcg.commandKey"] = command["commandKey"]
        specs.append({"requestedType": key, "widgetType": widget_type,
                      "properties": readable_defaults(props), "defaultSize": size,
                      "catalogSource": source})
    return index, specs, missing, notices


def make_inert(props, widget_type):
    changes = []
    for key in ("readDevice", "writeDevice"):
        if key in props:
            props[key] = {"enabled": False, "deviceId": "", "segment": "", "address": ""}
            changes.append(key + " cleared for unbound rendering")
    for key in ("animations", "actions", "action", "interactions"):
        if key in props:
            props.pop(key)
            changes.append(key + " removed from static fixture")
    for key in ("gridBindings", "gridBindingCells", "chartBindings"):
        if key in props:
            props[key] = []
    if isinstance(props.get("comboButton"), dict):
        props["comboButton"]["actions"] = []
    if widget_type == "web":
        props["address"] = ""
        props["source"] = ""
        changes.append("web source cleared to avoid network requests")
    if "target.ref" in props:
        props["target.ref"] = ""
    if widget_type == "pipe":
        props["pipe.enable_flow"] = False
        props["pipe.connections"] = {}
    if widget_type in INERT_TYPES:
        changes.append("interactive control disabled; no live target configured")
    return changes


def image_references(value):
    refs = set()
    if isinstance(value, dict):
        for key, child in value.items():
            if key in {"imageSource", "iconSource", "filePath", "source"}:
                if isinstance(child, str) and child.strip():
                    refs.add(child)
            refs.update(image_references(child))
    elif isinstance(value, list):
        for child in value:
            refs.update(image_references(child))
    return refs


def write_fixture(skill: Path, output: Path, specs, index, notices, columns, rows):
    if output.exists():
        raise ValueError("Output must be a new directory: " + str(output))
    starter = skill / "assets/starter"
    manifest = read_json(starter / "project.tnp")
    page_template = read_json(starter / "pages/home.tui")
    output.parent.mkdir(parents=True, exist_ok=True)
    # All catalog requirements were resolved before this first mutation.
    shutil.copytree(starter, output)
    manifest.update(projectId="project.control_catalog_fixture",
                    name="ControlCatalogFixture", displayName="Control Catalog Fixture")
    manifest["paths"]["buildOutput"] = "build/ControlCatalogFixture.xdp"
    page_dir = output / manifest["paths"]["pages"]
    # Reuse the starter's home instead of deleting any copied content.
    manifest["homePageId"] = "home"
    report = {"schemaVersion": 1, "purpose": "default-render-and-source-format-coverage",
              "canonicalTypes": sorted(entry["widgetType"] for entry in index["types"]),
              "bcgCommands": sorted(entry["commandKey"] for entry in index.get("commands", [])),
              "catalogNotices": notices, "items": [], "pages": [],
              "notVerified": ["native load/render/compile", "live bindings and writes",
                              "external resources", "all parameter combinations and events"]}
    per_page = columns * rows
    page_width, page_height = 1920, 1080
    margin, title_height, gap = 24, 64, 24
    cell_width = (page_width - 2 * margin - (columns - 1) * gap) / columns
    cell_height = (page_height - title_height - margin - (rows - 1) * gap) / rows
    for page_index in range(math.ceil(len(specs) / per_page)):
        page_id = "home" if page_index == 0 else f"controls_{page_index + 1:03d}"
        page = copy.deepcopy(page_template)
        page.update(ui_code=page_id, displayName=f"Controls {page_index + 1}",
                    pageWidth=page_width, pageHeight=page_height, showTitle=False,
                    launcherVisible=True, launcherOrder=page_index, bindings=[],
                    lifecycle={"enable_init_script": False, "enable_end_script": False,
                               "enable_user_timer": False, "user_timer_interval_ms": 1000,
                               "initScriptBase64": "", "closeScriptBase64": "",
                               "userTimerScriptBase64": ""})
        page.pop("pageFolderId", None)
        widgets = []
        for slot, spec in enumerate(specs[page_index * per_page:(page_index + 1) * per_page]):
            requested = spec["requestedType"]
            widget_id = "control_" + re.sub(r"[^A-Za-z0-9_]", "_", requested)
            x = margin + (slot % columns) * (cell_width + gap)
            y = title_height + (slot // columns) * (cell_height + gap)
            widgets.append({"widgetId": widget_id + "_caption", "widgetType": "label",
                            "displayName": requested, "x": x, "y": y, "z": 100,
                            "width": cell_width, "height": 28,
                            "enabled": True, "visible": True, "readOnly": False,
                            "locked": False, "group_id": 0,
                            "props": {"text": requested, "backgroundColor": "transparent",
                                      "textStyle": {"size": 12, "bold": True}}})
            size = spec["defaultSize"]
            width = float(size.get("width", min(360, cell_width)))
            height = float(size.get("height", min(240, cell_height - 40)))
            if not math.isfinite(width) or not math.isfinite(height) or width <= 0 or height <= 0:
                raise ValueError("Invalid packaged default size: " + requested)
            scale = min(1, cell_width / width, (cell_height - 40) / height)
            props = copy.deepcopy(spec["properties"])
            adjustments = make_inert(props, spec["widgetType"])
            widgets.append({"widgetId": widget_id, "widgetType": spec["widgetType"],
                            "displayName": requested, "x": x, "y": y + 36, "z": slot,
                            "width": round(width * scale, 3), "height": round(height * scale, 3),
                            "enabled": spec["widgetType"] not in INERT_TYPES,
                            "visible": True, "locked": False, "readOnly": False,
                            "group_id": 0, "props": props})
            report["items"].append({"requestedType": requested, "widgetType": spec["widgetType"],
                                    "page": page_id, "widgetId": widget_id,
                                    "catalogSource": spec["catalogSource"],
                                    "fixtureAdjustments": adjustments,
                                    "resourceReferences": sorted(image_references(props))})
        page["widgets"] = widgets
        write_json(page_dir / (page_id + ".tui"), page)
        (page_dir / (page_id + ".lua")).write_text(
            "-- Static catalog fixture. No startup or device write scripts.\n", encoding="utf-8")
        report["pages"].append(page_id)
    write_json(output / "project.tnp", manifest)
    report["itemCount"] = len(specs)
    report["pageCount"] = len(report["pages"])
    report["catalogIndexSha256"] = hashlib.sha256(
        (skill / "catalogs/widget-types.json").read_bytes()).hexdigest()
    write_json(output / "control-fixture-report.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New output directory; existing paths are refused")
    parser.add_argument("--skill-root", type=Path, default=SKILL)
    parser.add_argument("--schema-dir", type=Path,
                        help="Packaged native widgetSchema JSON directory or aggregate file")
    parser.add_argument("--columns", type=int, default=3)
    parser.add_argument("--rows", type=int, default=2)
    args = parser.parse_args()
    try:
        if not 1 <= args.columns <= 4 or not 1 <= args.rows <= 3:
            raise ValueError("Columns must be 1..4 and rows 1..3")
        skill = args.skill_root.resolve()
        schema_path = args.schema_dir
        if schema_path is None:
            for relative in ("catalogs/controls/authoritative", "catalogs/controls/native",
                             "catalogs/platform/widget-schemas", "catalogs/widget-schemas"):
                candidate = skill / relative
                if candidate.exists():
                    schema_path = candidate
                    break
        index, specs, missing, notices = load_specs(skill, schema_path)
        if missing:
            print(json.dumps({"ok": False, "missingCatalogDefaults": missing,
                              "outputCreated": False}, ensure_ascii=False, indent=2))
            return 2
        report = write_fixture(skill, args.output.resolve(), specs, index, notices,
                               args.columns, args.rows)
        print(json.dumps({"ok": True, "project": str(args.output.resolve() / "project.tnp"),
                          "items": report["itemCount"], "pages": report["pageCount"],
                          "nativeVerification": "not-run"}, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    sys.exit(main())
