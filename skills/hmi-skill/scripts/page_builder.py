"""Build native TUI pages from small deltas and the packaged real control defaults.

The spec is only command input, not a new page format. Output is editable .tui.
Create refuses overwrite; update preserves unknown fields and stable IDs, and
requires the SHA256 of the page the caller actually inspected.
"""
import argparse
import base64
import copy
import hashlib
import json
import math
import os
import stat
import time
from pathlib import Path
import sys
import tempfile

SKILL = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True  # Consumer queries must not create library cache files.
sys.path.insert(0, str(SKILL / "scripts"))  # Only packaged code, including Python -I clean-room use.
from picture_lookup import Lookup
from control_animations import check_delta


def parse_json(text):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key: " + key)
            result[key] = value
        return result
    return json.loads(text, object_pairs_hook=unique,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Non-finite JSON number")))


def read(path):
    return parse_json(path.read_text(encoding="utf-8-sig"))


def page_target(path):
    path = path.absolute()
    for ancestor in (path, *path.parents):
        if ancestor.exists() and (ancestor.lstat().st_file_attributes if os.name == "nt" else 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0):
            raise ValueError("Page path must not traverse a reparse point")
        if ancestor.is_symlink():
            raise ValueError("Page path must not traverse a symlink")
    target = path.resolve()
    if target.suffix.casefold() != ".tui" or target.is_relative_to(SKILL):
        raise ValueError("Target must be a .tui outside the skill library")
    return target


def list_page(target, types=(), text="", limit=40):
    """Discover actual native IDs without emitting full props or loading catalogs."""
    if not 1 <= limit <= 100:
        raise ValueError("List limit must be 1..100")
    raw = target.read_bytes()
    page = parse_json(raw.decode("utf-8-sig"))
    widgets = page.get("widgets")
    if not isinstance(widgets, list):
        raise ValueError("Native page widgets must be an array")
    results, seen = [], set()
    for widget in widgets:
        wid = widget.get("widgetId") if isinstance(widget, dict) else None
        if not isinstance(wid, str) or not wid or wid.casefold() in seen:
            raise ValueError("Page has missing or duplicate widget IDs")
        seen.add(wid.casefold())
        props = widget.get("props", {})
        if not isinstance(props, dict):
            raise ValueError("Widget props must remain an object")
        label = props.get("text", "")
        label = label if isinstance(label, str) else ""
        display = widget.get("displayName", "")
        display = display if isinstance(display, str) else ""
        if types and widget.get("widgetType") not in types:
            continue
        if text.casefold() not in (wid + "\n" + display + "\n" + label).casefold():
            continue
        results.append({"id": wid, "type": widget.get("widgetType"),
                        "displayName": display[:160], "textPreview": label[:160],
                        "textTruncated": len(label) > 160,
                        "geometry": {key: widget.get(key) for key in ("x", "y", "width", "height")}})
    return {"success": True, "page": str(target), "sha256": hashlib.sha256(raw).hexdigest(),
            "matchedCount": len(results), "truncated": len(results) > limit,
            "widgets": results[:limit], "executionPerformed": False,
            "instruction": "These IDs come from widgetId/widgetType, not builder id/type. Inspect only needed full property values, then combine same-page updates with this hash; no write was performed."}


def inspect_page(target, ids, properties=()):
    """Read selected native values and their byte hash, not the full page."""
    if not ids:
        raise ValueError("Inspect requires --ids with actual widget IDs; use list --page <page.tui> if you only need the page hash or ID summary")
    if len(ids) > 100 or len(properties) > 40:
        raise ValueError("Inspect needs 1..100 widget IDs and at most 40 property keys")
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate requested widget ID")
    raw = target.read_bytes()
    page = parse_json(raw.decode("utf-8-sig"))
    widgets = page.get("widgets")
    if not isinstance(widgets, list):
        raise ValueError("Native page widgets must be an array")
    by_id, folded = {}, set()
    for widget in widgets:
        wid = widget.get("widgetId") if isinstance(widget, dict) else None
        if not isinstance(wid, str) or not wid or wid.casefold() in folded:
            raise ValueError("Page has missing or duplicate widget IDs")
        by_id[wid] = widget
        folded.add(wid.casefold())
    missing = [wid for wid in ids if wid not in by_id]
    if missing:
        if any("," in wid and all(part in by_id for part in wid.split(",")) for wid in missing):
            raise ValueError("No inspected widget with ID " + ", ".join(missing)
                             + "; --ids takes separate arguments, not CSV, for example --ids title status. "
                             "Literal IDs containing commas are not split; no file was written")
        raise ValueError("No inspected widget with ID " + ", ".join(missing))
    results, argument_hints = [], []
    for wid in ids:
        widget = by_id[wid]
        props = widget.get("props", {})
        if not isinstance(props, dict):
            raise ValueError("Widget props must remain an object")
        for key in dict.fromkeys(properties):
            if key not in props and "," in key and all(part in props for part in key.split(",")):
                argument_hints.append({"widgetId": wid, "requestedLiteralKey": key,
                                       "hint": "--properties takes separate arguments, not CSV. Use --properties "
                                               + " ".join(key.split(","))
                                               + ". No key was split or value inferred; re-inspect to read the actual fields."})
        results.append({"id": wid, "type": widget.get("widgetType"),
                        "geometry": {key: widget.get(key) for key in ("x", "y", "z", "width", "height")},
                        "properties": [{"key": key, "exists": key in props,
                                        **({"value": props[key]} if key in props else {})}
                                       for key in dict.fromkeys(properties)]})
    result = {"success": True, "page": str(target), "ui_code": page.get("ui_code"),
            "sha256": hashlib.sha256(raw).hexdigest(), "widgets": results,
            "instruction": "Use this sha256 for one update containing all requested changes. Update spec: changes:[{id:existing widgetId,props:{literal key:new typed value}}]. widgets adds controls; properties is read-only output, not a write key. Property keys are literal; omitted properties are not absent. Pass multiple --ids/--properties as separate space-delimited arguments, not CSV."}
    if argument_hints:
        result["argumentHints"] = argument_hints
    return result


def merge(original, changes):
    return merge_owned(copy.deepcopy(original), changes)


def merge_owned(result, changes):
    """Merge into a private copy only. Never mutate defaults, input deltas or an inspected page."""
    for key, value in changes.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            merge_owned(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


class Builder:
    def __init__(self):
        self.entries = {item["requestedType"]: item for item in read(SKILL / "catalogs/controls/authoritative-index.json")["controls"]}
        self.forbidden = read(SKILL / "catalogs/controls/generation-policy.json")["forbiddenWidgetTypes"]
        self.pictures = None
        self.defaults = {}

    def widget(self, item):
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"].strip():
            raise ValueError("Each new widget requires a non-empty id and exact type")
        allowed = {"id", "type", "displayName", "x", "y", "z", "width", "height", "group_id",
                   "visible", "enabled", "locked", "readOnly", "props", "picture"}
        if set(item) - allowed:
            raise ValueError("Unknown widget input keys: " + ", ".join(sorted(set(item) - allowed)) + "; use props for native properties")
        name = item.get("type")
        if name in self.forbidden:
            raise ValueError("Forbidden legacy control " + name + "; use pipe")
        if name not in self.entries:
            raise ValueError("Unknown exact control type: " + str(name))
        if name not in self.defaults:
            self.defaults[name] = read(SKILL / "catalogs/controls" / self.entries[name]["defaults"])
        defaults = self.defaults[name]
        size = defaults.get("defaultSize", {})
        state = {"widgetId": item["id"], "widgetType": defaults["widgetType"],
                 "displayName": item.get("displayName", item["id"]),
                 "x": item.get("x", 0), "y": item.get("y", 0), "z": item.get("z", 0),
                 "width": item.get("width", size.get("width", 120)),
                 "height": item.get("height", size.get("height", 48)),
                 "group_id": item.get("group_id", 0),
                 "visible": True, "enabled": True, "locked": False, "readOnly": False,
                 "props": copy.deepcopy(defaults["defaultProperties"])}
        if item.get("picture"):
            self.pictures = self.pictures or Lookup()
            picture = self.pictures.show(item["picture"])
            if picture["group"].startswith("icon_library.material."):
                raise ValueError("Material pictures are excluded from new generation")
            if name not in ("picture", "container"):
                raise ValueError("picture preset requires picture or container widget")
            if name == "container" and picture["group"] != "component.container":
                raise ValueError("A liquid container requires its registered component.container preset")
            merge_owned(state["props"], picture["preset"])
        merge_owned(state, {key: item[key] for key in ("visible", "enabled", "locked", "readOnly") if key in item})
        props = item.get("props", {})
        if not isinstance(props, dict):
            raise ValueError("props delta must be an object")
        merge_owned(state["props"], props)
        check_delta(state["widgetType"], props, state["props"])
        return state

    def apply(self, spec, original=None):
        if not isinstance(spec, dict) or not isinstance(spec.get("page", {}), dict):
            raise ValueError("spec/page must be objects")
        if set(spec) - {"page", "widgets", "changes", "lifecycleScripts"}:
            misplaced = sorted(set(spec) & {"ui_code", "displayName", "pageWidth", "pageHeight", "backgroundColor"})
            if misplaced:
                raise ValueError("Move page metadata under spec.page: " + ", ".join(misplaced)
                                 + '; example: {"page":{"ui_code":"home","pageWidth":800,"pageHeight":480},"widgets":[...]}. '
                                 + "Keep widgets/changes/lifecycleScripts at the spec root; no files changed")
            raise ValueError("spec accepts only page/widgets/changes/lifecycleScripts; do not silently substitute controls or layout")
        if "lifecycleScripts" in spec.get("page", {}):
            raise ValueError("lifecycleScripts belongs at the spec root, beside page, not inside page; the helper encodes it into native page.lifecycle fields")
        forbidden_page = {"widgets", "bindings"} & spec.get("page", {}).keys()
        if forbidden_page:
            raise ValueError("Do not replace widgets/bindings through page delta; use widgets/changes or native file editing")
        page = merge(original or read(SKILL / "assets/starter/pages/home.tui"), spec.get("page", {}))
        scripts = spec.get("lifecycleScripts", {})
        fields = {"init": "initScriptBase64", "close": "closeScriptBase64", "userTimer": "userTimerScriptBase64"}
        if not isinstance(scripts, dict) or set(scripts) - fields.keys():
            raise ValueError("lifecycleScripts accepts only init/close/userTimer text")
        if scripts:
            lifecycle = page.setdefault("lifecycle", {})
            if not isinstance(lifecycle, dict):
                raise ValueError("Native lifecycle must remain an object")
            explicit = spec.get("page", {}).get("lifecycle", {})
            for name, source in scripts.items():
                if not isinstance(source, str):
                    raise ValueError("Lifecycle source must be plain UTF-8 text")
                field = fields[name]
                if isinstance(explicit, dict) and field in explicit:
                    raise ValueError("Do not supply both plain and encoded lifecycle source: " + name)
                lifecycle[field] = base64.b64encode(source.encode("utf-8")).decode("ascii")
        if original is None:
            page["widgets"] = []
        if not isinstance(page.get("widgets"), list):
            raise ValueError("Native page widgets must be an array")
        # Existing controls have stable exact IDs. Build one local index for batch edits.
        changes = spec.get("changes", [])
        index = {widget["widgetId"]:widget for widget in page["widgets"]} if changes else {}
        for change in changes:
            if original is None:
                raise ValueError("changes is only supported for update")
            if not isinstance(change, dict) or "id" not in change:
                raise ValueError("Each change needs a stable id")
            widget = index.get(change["id"])
            if widget is None:
                raise ValueError("No inspected widget with ID " + str(change["id"]))
            allowed = {"id", "props", "x", "y", "z", "width", "height", "group_id", "visible", "enabled", "locked", "readOnly", "displayName"}
            if set(change) - allowed:
                raise ValueError("Unsupported update keys; changing IDs/types requires explicit native editing")
            merge_owned(widget, {key: value for key, value in change.items() if key != "id"})
            if "props" in change:
                check_delta(widget.get("widgetType"), change["props"], widget["props"])
        for item in spec.get("widgets", []):
            if original is not None and isinstance(item, dict) and isinstance(item.get("id"), str):
                existing = next((widget for widget in page["widgets"]
                                 if str(widget.get("widgetId", "")).casefold() == item["id"].casefold()), None)
                if existing is not None:
                    raise ValueError("widgets adds controls; existing ID " + existing["widgetId"]
                                     + " must use changes:[{id:existing widgetId,props:{literal key:new typed value}}]. No file was replaced")
            page["widgets"].append(self.widget(item))
        ids = set()
        for widget in page["widgets"]:
            if not isinstance(widget.get("props"), dict):
                raise ValueError("Widget props must remain an object")
            if not isinstance(widget["widgetId"], str) or widget["widgetId"].casefold() in ids:
                raise ValueError("Duplicate widget ID: " + widget["widgetId"])
            ids.add(widget["widgetId"].casefold())
            if "group_id" in widget and (type(widget["group_id"]) is not int or widget["group_id"] < 0):
                raise ValueError("group_id must be a nonnegative integer")
            if widget.get("widgetType") in self.forbidden or widget.get("props", {}).get("bcg.commandKey") in self.forbidden:
                raise ValueError("Forbidden legacy pipe control")
            for key in ("x", "y", "z", "width", "height"):
                if not number(widget.get(key)) or (key in ("width", "height") and widget[key] <= 0):
                    raise ValueError("Invalid widget geometry: " + widget["widgetId"] + "/" + key)
            for key in ("visible", "enabled", "locked", "readOnly"):
                if key in widget and type(widget[key]) is not bool:
                    raise ValueError("Boolean widget field must not be a string: " + key)
        for key in ("pageWidth", "pageHeight"):
            if not number(page.get(key)) or page[key] <= 0:
                raise ValueError("Invalid page dimension: " + key)
        if not isinstance(page.get("ui_code"), str) or not page["ui_code"].strip():
            raise ValueError("Native page requires ui_code")
        return page


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("create", "update", "inspect", "list"))
    parser.add_argument("--spec", help="small JSON delta file, or - for UTF-8 stdin")
    parser.add_argument("--page", type=Path, required=True)
    parser.add_argument("--compose", action="store_true", help="New page only: expand metrics and routes from saved project points")
    parser.add_argument("--expected-sha256")
    parser.add_argument("--ids", nargs="+", help="exact widget IDs for inspect")
    parser.add_argument("--properties", nargs="*", default=[], help="literal props keys for inspect; no defaults/catalogs loaded")
    parser.add_argument("--types", nargs="+", default=[], help="exact native types for list")
    parser.add_argument("--find-text", default="", help="case-insensitive ID/name/text substring for list")
    parser.add_argument("--limit", type=int, default=40, help="list result limit, 1..100")
    from response_budget import add_budget_args, render
    add_budget_args(parser)
    args = parser.parse_args()
    if args.mode in ("create", "update") and args.cursor is not None:
        raise ValueError("Only inspect/list can be continued; never replay a page write")
    started = time.perf_counter()
    target = page_target(args.page)
    if args.compose and args.mode != "create":
        raise ValueError("--compose is for fresh pages only")
    if args.mode in ("inspect", "list"):
        if args.spec or args.expected_sha256:
            raise ValueError("Inspect does not accept a write spec or expected hash")
        if args.mode == "list":
            if args.ids or args.properties:
                raise ValueError("List uses --types/--find-text, not IDs/full property values")
            result = list_page(target, args.types, args.find_text, args.limit)
        else:
            if args.types or args.find_text or args.limit != 40:
                raise ValueError("Type/text/limit filters are only for list")
            result = inspect_page(target, args.ids, args.properties)
        # Exclude variable timing from content-bound read cursors.
        print(render(result, args.max_bytes, args.cursor))
        return
    if not args.spec or args.ids or args.properties or args.types or args.find_text or args.limit != 40:
        raise ValueError("Create/update require --spec; IDs/properties filters are only for inspect")
    previous = None
    if args.mode == "create":
        if target.exists():
            raise ValueError("Create refuses an existing page; inspect it and use update")
    else:
        if not args.expected_sha256:
            raise ValueError("Update requires --expected-sha256 from a fresh inspect/list result; no file changed")
        before = hashlib.sha256(target.read_bytes()).hexdigest()
        if before.casefold() != args.expected_sha256.casefold():
            raise ValueError("Page hash mismatch; re-read the actual page before update")
        previous = read(target)
    spec = parse_json(sys.stdin.read()) if args.spec == "-" else read(Path(args.spec))
    if not isinstance(spec, dict):
        raise ValueError("spec must be an object")
    if isinstance(spec.get("page"), dict) and "uiCode" in spec["page"] and "ui_code" not in spec["page"]:
        raise ValueError("Use page.ui_code (snake_case), not page.uiCode; it must equal the .tui file basename: " + target.stem)
    if args.mode == "create" and isinstance(spec.get("page"), dict) and {"width", "height"} & spec["page"].keys():
        raise ValueError("New page dimensions use page.pageWidth/page.pageHeight, not page.width/page.height; widget width/height remain valid")
    if isinstance(spec.get("changes"), list):
        changed_ids = [item.get("id") for item in spec["changes"] if isinstance(item, dict)]
        if len(changed_ids) != len(set(changed_ids)):
            raise ValueError("Merge multiple changes to the same widget into one change object")
    snapshot = None
    design = spec.get("design") if args.compose else None
    if args.compose:
        from page_compose import expand
        spec, snapshot = expand(spec, target.parent.parent)
        if snapshot and target.parent != snapshot.inventory[2]:
            raise ValueError("Create in the project pages directory")
    review = {}
    if design:
        from auto_design import script_contract
        review = script_contract(design)
    page = Builder().apply(spec, previous)
    if target.stem != page["ui_code"]:
        raise ValueError("Page file basename must match ui_code")
    text = json.dumps(page, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    target.parent.mkdir(parents=True, exist_ok=True)
    # Re-check immediately before replacing to avoid clobbering a designer save.
    if previous is not None and hashlib.sha256(target.read_bytes()).hexdigest() != before:
        raise ValueError("Page changed during generation; no file replaced")
    handle, temporary = tempfile.mkstemp(prefix=".hmi-page-", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        if args.mode == "create":
            if snapshot:
                snapshot.verify(snapshot.hashes)
            # Exclusive create closes the race with another author of this page.
            with target.open("x", encoding="utf-8") as stream:
                stream.write(text)
        else:
            if hashlib.sha256(target.read_bytes()).hexdigest() != before:
                raise ValueError("Page changed before atomic save; no file replaced")
            os.replace(temporary, target)
    finally:
        Path(temporary).unlink(missing_ok=True)
    paired_lua = target.with_suffix(".lua")
    paired_lua_created = False
    if args.mode == "create":
        try:
            with paired_lua.open("x", encoding="utf-8") as stream:
                stream.write("-- UTF-8: paired page Lua; define page functions here.\n")
            paired_lua_created = True
        except FileExistsError:
            pass  # A pre-existing page script belongs to the user; never replace it.
    print(json.dumps({"success": True, "page": str(target), "widgets": len(page["widgets"]),
                      "pairedLua": str(paired_lua), "pairedLuaCreated": paired_lua_created,
                      "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                      "changesApplied": len(spec.get("changes", [])),
                      **({"scriptContract": review} if review else {}),
                      "elapsedMs": round((time.perf_counter() - started) * 1000, 3),
                      "next": "Run hmi.py check for the full project, export this page and read its PNG. Builder success is not semantic, visual or runtime verification."}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
        print(json.dumps({"success": False, "error": str(error)}, ensure_ascii=False))
        sys.exit(1)
