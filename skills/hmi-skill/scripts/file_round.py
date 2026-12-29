"""Guarded, reversible edits to native HMI sources. No interpreter or MCP."""
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import json
import os
import re
import subprocess

import hmi_tasks as io
from json_delta import _edit_lua, _typed_equal, _validated_changes
from page_history import _children, _digest, _inverse, _undo_page
from project_references import _calls, WIDGET_CALLBACKS
from widget_round import WIDGET_EDITS, edit_widgets, check_removals, check_transfer_lua, resolve_text


def _identity(document, paths):
    """A later reorder must never redirect an inverse patch to an adjacent object."""
    anchors = [{key:document[key] for key in ("ui_code", "deviceId", "projectId") if key in document}]
    for path in paths:
        node = document
        for index,part in enumerate(path[:-1]):
            node = node[part]
            # Scalar page edits must keep the same binding boundaries as
            # structure undo. An old address must never follow a new segment.
            if "ui_code" in document and isinstance(node,dict) and not _children(path[:index+1],node):
                anchors.append(_digest(node))
            if isinstance(part, int):
                identity = {key: node[key] for key in (
                    "widgetId", "pointId", "eventId", "recipeId", "groupId", "controlId", "id"
                ) if isinstance(node, dict) and key in node}
                if not identity:
                    return None
                anchors.append(identity)
        if isinstance(path[-1], int):
            return None
    return io.sha(json.dumps(anchors, sort_keys=True).encode())


def _value_start(text, path, *, member=False, start_only=False):
    """Locate a validated JSON scalar without reformatting the rest of the document."""
    decoder = json.JSONDecoder()
    def skip(i):
        while text[i].isspace():
            i += 1
        return i
    pos = skip(0)
    for part in path:
        is_object = text[pos] == "{"
        pos = skip(pos + 1)
        index = 0
        while True:
            if is_object:
                key_start = pos
                key, end = decoder.raw_decode(text, pos)
                pos = skip(skip(end) + 1)
            else:
                key = index
            if key == part:
                break
            _, end = decoder.raw_decode(text, pos)
            pos = skip(skip(end) + 1)
            index += 1
    if start_only:
        return pos
    end = decoder.raw_decode(text, pos)[1]
    if member:
        if index:
            return len(text[:key_start].rstrip()) - 1, end  # include preceding comma
        if text[skip(end)] == ",":
            end = skip(end) + 1
        return key_start, end
    return pos, end


def _valid_page_id(code):
    return (isinstance(code, str) and bool(code) and code == code.strip() and not code.endswith(".")
            and not any(ord(ch)<32 or ch in r'<>:"/\|?*' for ch in code)
            and not re.match(r'^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)', code, re.I))


def _home_pages(directory, ids, staged, absent=()):
    """Resolve the old and new startup pages by native ID, including subfolders."""
    wanted = {}
    for code in ids:
        if not _valid_page_id(code):
            raise ValueError("Expected a page ID for homePageId")
        wanted[code.casefold()] = code
    found = {}
    # A new target may exist only in this round. On undo its original
    # definition must remain visible until the home reference is restored.
    for path in (set(directory.rglob("*")) | set(staged)).difference(absent):
        if not path.is_relative_to(directory):
            continue
        if path.suffix.lower() != ".tui" or path.stem.casefold() not in wanted:
            continue
        code = wanted[path.stem.casefold()]
        if code in found or path.stem != code:
            raise ValueError("Ambiguous or mismatched homePageId: " + code)
        found[code] = io.regular(path, exists=path not in staged)
    if len(found) != len(wanted) or len(found) != 2:
        raise ValueError("Both homePageId values must resolve to distinct existing pages")
    return found


def _created_pages(files):
    """New pages use native TUI JSON. Never adopt an existing Lua module."""
    if any(not isinstance(e,dict) or not isinstance(e.get("path"),str)
           or not isinstance(e.get("changes"),list) for e in files):
        raise ValueError("Each file needs a relative path and a list of changes")
    for i, entry in enumerate(files):
        for j, change in enumerate(entry["changes"]):
            if isinstance(change, dict) and "path" in change and "changes" in change:
                raise ValueError(f"files[{i}].changes[{j}] is a nested file entry. "
                                 "Put each file directly in files[] alongside the other files. "
                                 "changes[] contains only operations for that file.")
    entries = {e["path"]:e for e in files}
    created = {}
    for name, entry in entries.items():
        changes = entry["changes"]
        if not any(isinstance(c,dict) and c.get("op")=="createPage" for c in changes):
            continue
        page = changes[0].get("page") if isinstance(changes[0],dict) else None
        if (entry["expectedSha256"] is not None or not name.endswith(".tui")
                or len(changes)!=1 or set(changes[0])!={"op","page"} or not isinstance(page,dict)):
            raise ValueError("createPage needs one native page and a null expectedSha256")
        code = Path(name).stem
        if not _valid_page_id(code) or page.get("ui_code")!=code:
            raise ValueError("createPage ui_code must be a valid page ID matching the filename")
        if not all(k in page for k in ("pageWidth","pageHeight","widgets")):
            raise ValueError("Provide native pageWidth, pageHeight and widgets for createPage")
        lua = name[:-4]+".lua"
        if lua in entries:
            script = entries[lua]
            if (script["expectedSha256"] is not None or not script["changes"] or
                    not all(isinstance(c,dict) and c.get("op")=="appendText" for c in script["changes"])):
                raise ValueError("A new page requires a new paired Lua file using appendText")
        created[name] = page
    return created


def _page_set(manifest, targets):
    if any(p.suffix.lower() == ".tui" and (old is None) != (new is None)
           for p, old, new, _ in targets):
        from template_sync import page_set_snapshot
        snapshot = page_set_snapshot(manifest)
        # Windows Path equality hides case-only renames. Check the spelling
        # recorded in the plan before removing either half of a created page.
        for path, _, new, row in targets:
            if new is None and path.suffix.lower() in (".tui", ".lua") and row["path"] not in snapshot:
                raise ValueError("Page path changed since creation: " + row["path"])
        return snapshot
    return None


def _json_patch(raw, edits, undo, previous, *, manifest=False, relink=False):
    document = io.strict_json(raw)
    if not isinstance(edits, list) or not edits or len(edits) > 256:
        raise ValueError("Use 1..256 scalar replacements per file")
    changes = []
    remove_order = False
    for e in edits:
        if manifest and e.get("op") == "add" and e.get("pathComponents") == ["settings", "pageOrder"]:
            if undo:
                settings = document.get("settings")
                if not isinstance(settings, dict) or not _typed_equal(settings.get("pageOrder"), e["newValue"]):
                    raise ValueError("The added page order changed")
                # Validate the original add against the document without this
                # member. Other changes must still pass normal inverse checks.
                del settings["pageOrder"]
                remove_order = True
            changes.append(e)
        elif e.get("op") == "replace":
            changes.append(dict(e, oldValue=e["newValue"], newValue=e["oldValue"]) if undo else e)
        else:
            raise ValueError("Reversible rounds require JSON replace, pageOrder add or Lua replaceText")
    validated = _validated_changes(document, changes, allow_page_references=manifest, relink=relink)
    paths = [e["pathComponents"] for e in validated]
    anchor = _identity(document, paths) if undo else None
    if undo and previous["after"] != io.sha(raw) and (anchor is None or anchor != previous["identity"]):
        raise ValueError("Object identity or binding changed, or array position is ambiguous")
    text = raw.decode("utf-8-sig")
    spans = []
    for change in validated:
        path = change["pathComponents"]
        value = change["newValue"]
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
        if change["op"] == "add":
            if remove_order:
                spans.append((*_value_start(text, path, member=True), ""))
                continue
            start, _ = _value_start(text, ("settings",))
            start += 1
            end = start
            encoded = '"pageOrder": ' + encoded + ("," if document["settings"] else "")
        else:
            start, end = _value_start(text, path)
        spans.append((start, end, encoded))
        node = document
        for part in path[:-1]:
            node = node[part]
        node[path[-1]] = value
    for start, end, value in sorted(spans, reverse=True):
        text = text[:start] + value + text[end:]
    result = text.encode("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8")
    if not _typed_equal(document, io.strict_json(result)):
        raise ValueError("Edited JSON did not match requested values")
    return result, anchor if undo else _identity(document, paths)


def _lua_patch(raw, edits, undo, previous):
    if undo and io.sha(raw) != previous["after"]:
        raise ValueError("Lua changed since the round, review the script before undo")
    if not isinstance(edits, list) or not edits or len(edits) > 256:
        raise ValueError("Use 1..256 Lua replacements per file")
    inverse = [dict(e, oldText=e["newText"], newText=e["oldText"]) for e in edits]
    result = _edit_lua(raw, inverse if undo else edits)
    if not undo and _edit_lua(result, inverse) != raw:
        raise ValueError("Lua edits are not uniquely reversible, include more surrounding lines")
    return result, None


def check_lua(sources):
    """Compile distinct chunks separately in one Lua 5.1 host. Never execute them."""
    if not sources:
        return "empty"
    try:
        exe = io.lua_executable(None)
    except io.TaskError as error:
        if error.code == "lua_host_missing":
            return "unavailable"
        raise
    # NUL separates text chunks. Reject bytecode and Windows text-mode EOF.
    payload, labels = bytearray(), []
    for source, label in sources.items():
        raw = source if isinstance(source, bytes) else source.encode("utf8")
        raw = raw.removeprefix(b"\xef\xbb\xbf")
        if raw.startswith(b"\x1b") or b"\0" in raw or b"\x1a" in raw:
            raise ValueError("Expected Lua source text in " + label)
        # Bound additional buffers when pages have unrelated large modules.
        if labels and len(payload)+len(raw)+1 > 256*1024:
            _compile_chunks(exe, payload, labels)
            payload, labels = bytearray(), []
        # The packaged host rejects zero-byte loadstring inputs. Leave the file untouched.
        payload.extend(raw or b"\n")
        payload.append(0)
        labels.append(label)
    _compile_chunks(exe, payload, labels)
    return "passed"


def _compile_chunks(exe, payload, labels):
    script = ("local n=0;for src in io.read('*a'):gmatch('([^%z]*)%z') do "
              "n=n+1;local f,e=loadstring(src,'@page.lua');"
              "if not f then io.write(n,':',e:match('page.lua:(%d+):') or '?');os.exit(1) end "
              "end;io.write(n)")
    run = subprocess.run([str(exe), "-e", script], input=payload,
                         capture_output=True, timeout=20,
                         creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    count, _, line = run.stdout.decode("ascii", "replace").partition(":")
    if run.returncode and line and count.isdigit() and 1 <= int(count) <= len(labels):
        raise ValueError(f"Lua syntax check failed at {labels[int(count)-1]}:{line[:12]}")
    if run.returncode or run.stdout != str(len(labels)).encode():
        raise ValueError("Incomplete Lua syntax check")


def _check_lua(file, data):
    return check_lua({data.decode("utf-8"): file})


def _append_lua(raw, change, names):
    if set(change) != {"op","newText"} or not isinstance(change["newText"],str):
        raise ValueError("appendText needs newText")
    text = raw.decode("utf-8-sig")
    eols = set(re.findall(r"\r\n|\r|\n",text))
    addition = resolve_text(change["newText"], names)
    if len(eols)>1 or "\x00" in text+addition or not addition.strip():
        raise ValueError("Expected UTF-8 Lua with consistent line endings and a nonempty addition")
    eol = next(iter(eols),"\n")
    addition = re.sub(r"\r\n|\r|\n",eol,addition)
    if addition.strip() in text:
        raise ValueError("This Lua fragment already exists")
    if text and not text.endswith(eol):
        addition = eol+addition
    return raw+addition.encode("utf-8")


def _script_edit(raw, changes, names):
    # Resolve only replacement text. Match all anchors on the original bytes
    # before adding new code so an inserted body can never become an anchor.
    replacements = [dict(e, newText=resolve_text(e["newText"], names))
                    for e in changes if e.get("op") != "appendText"]
    data = _edit_lua(raw, replacements) if replacements else raw
    for change in changes:
        if change.get("op") == "appendText":
            data = _append_lua(data, change, names)
    return data


def _check_handlers(old, new):
    def names(raw):
        return Counter(values[0] for _,kind,values in _calls(raw.decode("utf-8-sig"))
                       if kind == "function" and values[0].startswith(WIDGET_CALLBACKS))
    prior = names(old)
    for name,count in names(new).items():
        if count > max(1,prior[name]):
            raise ValueError("Duplicate Lua widget callback: " + name)


def _check_page_folder(root, page):
    folder = page.parent
    # Windows accepts mixed-case aliases on creation. A later exact-path
    # receipt must still match the spelling returned by a directory scan.
    if (not folder.is_dir() or folder.resolve(strict=True).relative_to(root).parts != folder.relative_to(root).parts):
        raise ValueError("Choose an existing page folder with its exact spelling")


def _move_page(entry, root, manifest, pages, devices, read, undo, original, snapshots):
    """Expand a same-ID relocation into one guarded rename of the native pair."""
    change = entry["changes"][0]
    if set(change) != {"op", "targetPath", "expectedLuaSha256", "expectedManifestSha256"}:
        raise ValueError("movePage needs targetPath, expectedLuaSha256 (null if absent) and expectedManifestSha256")
    directory = root / pages

    def page_path(name):
        path = io.target_path(root, manifest, pages, devices, name, exists=False)
        if (not path.is_relative_to(directory) or path.relative_to(root).as_posix() != name
                or path.suffix != ".tui" or not _valid_page_id(path.stem)):
            raise ValueError("Use a canonical .tui path in an existing page directory")
        _check_page_folder(root, path)
        return path

    source, target = page_path(entry["path"]), page_path(change["targetPath"])
    if source.name != target.name or entry["path"].casefold() == change["targetPath"].casefold():
        raise ValueError("Move to another folder without changing the page name or ID")
    current, destination = (target, source) if undo else (source, target)
    targets, evidence = [], []
    for suffix, expected in ((".tui", entry["expectedSha256"]), (".lua", change["expectedLuaSha256"])):
        src, dst = current.with_suffix(suffix), destination.with_suffix(suffix)
        raw = read(src)
        if read(dst) is not None:
            raise ValueError("Move destination occupied: " + dst.name)
        if suffix == ".lua" and raw is None and expected is None:
            continue
        if raw is None or len(raw) > io.MAX_BYTES or io.sha(raw) != expected:
            raise ValueError("Missing or changed move source: " + src.name)
        if suffix == ".tui" and io.strict_json(raw).get("ui_code") != source.stem:
            raise ValueError("Mismatched page ID for movePage")
        for path, old, new in ((dst, None, raw), (src, raw, None)):
            name = path.relative_to(root).as_posix()
            before, after = (expected, None) if new is None else (None, expected)
            if undo:
                row = original.get(name, {})
                if row.get("movedPage") != source.stem or (row.get("after"), row.get("before")) != (before, after):
                    raise ValueError("Mismatched move receipt: " + name)
            targets.append((path, old, new, dict(path=name, expectedSha256=before)))
            item = dict(path=name, before=before, after=after, identity=None, changes=1, movedPage=source.stem)
            if suffix == ".lua" and new is not None:
                item["luaSyntax"] = _check_lua(name, new)
            evidence.append(item)

    # Reuse the regular array edit and its private snapshot for pageOrder.
    # An omitted page stays omitted. Don't insert a new order or change homePageId.
    files = []
    if not undo or manifest.name in original:
        raw = snapshots[manifest.name]["original"].encode("utf-8") if undo else read(manifest)
        if not raw or io.sha(raw) != change["expectedManifestSha256"]:
            raise ValueError("Check expectedManifestSha256 before moving a page")
        order = io.strict_json(raw).get("settings", {}).get("pageOrder", [])
        if not isinstance(order, list) or not all(isinstance(s, str) for s in order):
            raise ValueError("Invalid settings.pageOrder")
        old_name, new_name = (p.relative_to(directory).as_posix() for p in (source, target))
        updated = [new_name if s.replace("\\", "/").casefold() == old_name.casefold() else s for s in order]
        if updated != order:
            patch = dict(op="replace", pathComponents=["settings", "pageOrder"], oldValue=order, newValue=updated)
            files.append(dict(path=manifest.name, expectedSha256=change["expectedManifestSha256"], changes=[patch]))
    else:
        # There was no ordering edit to reverse. A later manual reference
        # still depends on this location even though the page ID survives.
        order = io.strict_json(read(manifest)).get("settings", {}).get("pageOrder", [])
        key = target.relative_to(directory).as_posix().casefold()
        if not isinstance(order, list) or any(isinstance(s, str) and s.replace("\\", "/").casefold() == key
                                              for s in order):
            raise ValueError("Review dependent settings.pageOrder before moving the page back")
    if undo and set(original) != {e["path"] for e in evidence + files}:
        raise ValueError("Incomplete move receipt")
    return targets, evidence, files


def _shared_script_files(plan, pages):
    """Expand one pinned replacement in memory, never arbitrary per-file edits."""
    scoped = "sharedLuaFunction" in plan
    key = "sharedLuaFunction" if scoped else "sharedLuaPrefix"
    edit, files = plan[key], plan["files"]
    if scoped:
        if not isinstance(edit, dict) or set(edit) != {"name", "change"}:
            raise ValueError("Invalid shared function plan")
        edit = edit["change"]
    if (set(plan) != {"projectKey", "projectId", "revision", "files", key}
            or not isinstance(plan["revision"], str) or not re.fullmatch(r"[0-9a-f]{64}", plan["revision"])
            or not isinstance(edit, dict) or set(edit) != {"op", "oldText", "newText"}
            or edit["op"] != "replaceText" or edit["oldText"] == edit["newText"]
            or any(not isinstance(text, str) or not text.strip() or (not scoped and not text.endswith("\n"))
                   or "\r" in text or "{{cid:" in text for text in (edit["oldText"], edit["newText"]))
            or (not scoped and len(files) <= 32)):
        raise ValueError("Invalid shared Lua plan")
    if scoped:
        from lua_function import validate
        validate(plan[key]["name"], edit["oldText"], edit["newText"])
    result = []
    for item in files:
        if (not isinstance(item, dict) or set(item) != {"path", "expectedSha256"}
                or not isinstance(item["path"], str) or Path(item["path"]).parent != Path(pages)
                or not item["path"].endswith(".lua") or not isinstance(item["expectedSha256"], str)
                or not re.fullmatch(r"[0-9a-f]{64}", item["expectedSha256"])):
            raise ValueError("Expected pinned page scripts only in a shared Lua plan")
        result.append(dict(item, changes=[edit]))
    return result


def edit_round(args, validate, *, batch=None, preview_only=False, preview_bytes=None,
               verify_external=None, verify_saved=None):
    root, manifest, pages, devices = io.source_root(args.project)
    manifest_bytes = manifest.read_bytes()
    project = io.strict_json(manifest_bytes)
    if preview_bytes is not None:
        if not preview_only or batch is not None or type(preview_bytes) is not bytes or args.changes_file is not None:
            raise ValueError("An in-memory plan is only valid for an isolated preview")
        plan_path, plan_bytes = None, preview_bytes
    else:
        plan_path = io.regular(args.changes_file)
        plan_bytes = plan_path.read_bytes()
    receipt = io.regular(args.receipt, exists=False)
    if receipt.is_relative_to(root) or (plan_path is not None and plan_path.is_relative_to(root)):
        raise ValueError("Keep the change plan and receipt outside the source project")
    if len(plan_bytes) > io.MAX_BYTES:
        raise ValueError("Change plan exceeds 8 MiB")
    plan = io.strict_json(plan_bytes)
    files = plan.get("files")
    if (not project.get("projectId") or plan.get("projectId") != project["projectId"]
            or project.get("schemaVersion") != 1):
        raise ValueError("Wrong project or unsupported schema")
    relink = "pointRelink" in plan
    shared = "sharedLuaPrefix" in plan or "sharedLuaFunction" in plan
    maximum = 256 if relink or shared else 32
    if not isinstance(files, list) or not 1 <= len(files) <= maximum:
        raise ValueError(f"Use 1..{maximum} files per round")
    if shared:
        if batch is not None:
            raise ValueError("Apply shared Lua plans as a standalone round")
        files = _shared_script_files(plan, pages)
    if relink and any(change.get("op") not in ("replace", "replaceText")
                      for item in files for change in item["changes"]):
        raise ValueError("Point relinking accepts only generated scalar or Lua replacements")
    created = _created_pages(files)
    move = any(isinstance(c, dict) and c.get("op") == "movePage" for e in files for c in e["changes"])
    if move and (len(files) != 1 or len(files[0]["changes"]) != 1):
        raise ValueError("Use one movePage per batch: files must contain only the source .tui "
                         "with one movePage change. The paired Lua and manifest are updated automatically. "
                         "Inspect the new paths after the move, then edit in a separate batch "
                         "using the same --request-dir.")
    undo = args.command == "undo"
    if "workflow" in plan and not undo and verify_saved is None:
        raise ValueError("Use workflow apply for a merged workflow plan")
    # Recompute native edits from the pinned project, never from an opaque replacement.
    kinds = {c.get("op") for e in files for c in e["changes"] if isinstance(c, dict)}
    device_plan = "devicePlan" in kinds
    if device_plan or "bindRead" in kinds:
        if batch is not None or "workflow" not in plan or (device_plan and kinds != {"devicePlan"}):
            raise ValueError("Keep device changes in a dedicated workflow")
        if not undo:
            from project_changes import Snapshot
            semantic_snapshot = Snapshot(manifest)
            if semantic_snapshot.revision != plan.get("revision"):
                raise ValueError("Refresh object operations on the current project")
            if device_plan:
                from object_device import verify_device_plan
                rendered = verify_device_plan(semantic_snapshot, files)
                if set(rendered) != {entry["path"] for entry in files}:
                    raise ValueError("Device plan files changed")
            else:
                from object_binding import render_bindings
                from object_catalog import Catalog
                catalog = Catalog(semantic_snapshot)
    binding = io.project_key(manifest)
    if plan.get("projectKey") != binding:
        raise ValueError("Wrong project location. Inspect the selected manifest again")
    plan_hash = io.sha(plan_bytes)
    original = {}
    if undo:
        record = io.read_json(receipt)
        if record.get("request") and batch is None:
            raise ValueError("Undo this grouped request using --request-dir")
        if (record.get("kind") != "hmi-file-apply" or record.get("project") != binding
                or record.get("planHash") != plan_hash or not record.get("success")):
            raise ValueError("Receipt does not match this project and change plan")
        original = {item["path"]: item for item in record["files"]}
        if len(original) != len(record["files"]) or (not move and len(original) != len(files)):
            raise ValueError("Incomplete receipt")
    output = receipt.with_name(receipt.name + ".undone.json") if undo else receipt
    io.output_path(output, root)
    inverse_file = receipt.with_name(receipt.name + ".undo.json")
    snapshots = {}
    if undo and record.get("undoSha256"):
        raw = io.regular(inverse_file).read_bytes()
        if io.sha(raw) != record["undoSha256"]:
            raise ValueError("The private undo data changed")
        inverse = io.strict_json(raw)
        if inverse["project"] != binding or inverse["projectId"] != project["projectId"]:
            raise ValueError("Wrong project in undo data")
        snapshots = {item["path"]:item for item in inverse["files"]}
    targets, evidence, conflicts, seen = [], [], [], set()
    structural, widgets, dependencies = [], {}, {}
    home_change = None
    page_order = None
    def dependency(path):
        if path not in dependencies:
            file = io.regular(path,exists=False)
            dependencies[path] = batch.read(file) if batch is not None else (file.read_bytes() if file.exists() else None)
        return dependencies[path]

    def copy_source(destination, name, expected):
        source = io.target_path(root, manifest, pages, devices, name)
        if (source == destination or source.suffix.lower() != ".tui"
                or source.relative_to(root).as_posix() != name):
            raise ValueError("sourcePath must be a different canonical project TUI page")
        raw = dependency(source)
        if raw is None or len(raw)>io.MAX_BYTES or io.sha(raw) != expected:
            raise ValueError("Check expectedSourceSha256 for cross-page copy: " + name)
        # Use the pre-round source even when the same round removes the group.
        return io.strict_json(raw)
    total = 0
    if move:
        targets, evidence, files = _move_page(files[0], root, manifest, pages, devices, dependency,
                                              undo, original, snapshots)
        total = sum(len(old or b"") + len(new or b"") for _, old, new, _ in targets)
        if total > io.MAX_BYTES * 2:
            raise ValueError("Selected sources exceed the batch size limit")
    selected = {e["path"] for e in files}
    for name in created:
        page = io.target_path(root, manifest, pages, devices, name, exists=False)
        _check_page_folder(root, page)
        script = page.with_suffix(".lua")
        if name[:-4]+".lua" not in selected and dependency(script) is not None:
            raise ValueError("Separate Lua module present. Keep it and choose a free page ID")
    # Resolve page-local names before rendering Lua, regardless of plan order.
    scripts, checked_handlers = {}, set()
    shared_sources = {}
    order = reversed(files) if undo else sorted(files,key=lambda e:e["path"].lower().endswith(".lua"))
    for entry in order:
        name = entry["path"]
        changes = entry["changes"]
        if not isinstance(changes,list) or not 1 <= len(changes) <= 256 or not all(isinstance(e,dict) for e in changes):
            raise ValueError("Expected 1..256 change objects")
        script_edit = name.lower().endswith(".lua") and any(
            e.get("op") == "appendText" or (isinstance(e.get("newText"),str)
                and (not e["newText"].strip() or "{{cid:" in e["newText"])) for e in changes)
        create = (script_edit and not undo and entry["expectedSha256"] is None
                  and all(e.get("op") == "appendText" for e in changes))
        new_page = name in created
        bind = any(c.get("op") == "bindRead" for c in changes)
        if bind and (not name.lower().endswith(".tui") or any(c.get("op") != "bindRead" for c in changes)):
            raise ValueError("Keep read bindings in a separate page edit")
        create_device = device_plan and not undo and entry["expectedSha256"] is None
        path = io.target_path(root, manifest, pages, devices, name,
                              exists=not (create or new_page or create_device or batch is not None))
        if device_plan and (not path.is_relative_to(root / devices) or path.suffix.lower() != ".json"):
            raise ValueError("Device edits require a native device file")
        if path in seen or path.relative_to(root).as_posix() != name:
            raise ValueError("Duplicate or noncanonical project file: " + name)
        seen.add(path)
        previous = original.get(name)
        if undo and (previous is None or previous["before"] != entry["expectedSha256"]):
            raise ValueError("Mismatched file receipt")
        old = batch.read(path) if batch is not None else (path.read_bytes() if path.exists() else None)
        if undo and old is None:
            conflicts.append(dict(path=name,reason="missing_file"))
            continue
        before = io.sha(old) if old is not None else None
        if not undo and before != entry["expectedSha256"]:
            conflicts.append(dict(path=name, reason="stale_source"))
            continue
        is_lua = path.suffix.lower() == ".lua"
        controls = [e for e in changes if e.get("op") in WIDGET_EDITS]
        if controls and path.suffix.lower()!=".tui":
            raise ValueError("Widget edits require a native TUI page")
        if is_lua and name[:-4]+".tui" not in created:
            if dependency(path.with_suffix(".tui")) is None:
                raise ValueError("Missing paired page for " + name)
        details = {}
        if path == manifest and any(e.get("pathComponents", [])[:1] in (["paths"], ["schemaVersion"])
                                    for e in entry["changes"]):
            raise ValueError("Project paths and schema are outside a scalar editing round")
        try:
            identity = None
            order_paths = [e["pathComponents"] for e in changes
                           if path == manifest and e.get("pathComponents", [])[:2] == ["settings", "pageOrder"]]
            replace_order = ["settings", "pageOrder"] in order_paths
            if new_page:
                details["createdPage"] = created[name]["ui_code"]
            # Restore original array formatting on exact undo. Keep unrelated later
            # manifest edits by applying the guarded inverse patch otherwise.
            if undo and (controls or script_edit or new_page or device_plan or bind or (replace_order and before == previous["after"])):
                if new_page and previous.get("createdPage") != details["createdPage"]:
                    raise ValueError("Missing page creation receipt")
                snap = snapshots[name]
                new = snap["original"].encode("utf-8") if snap["original"] is not None else None
                if (snap["after"] != previous["after"] or
                        (io.sha(new) if new is not None else None) != previous["before"]):
                    raise ValueError("Undo snapshot does not match the receipt")
                if before != previous["after"]:
                    if device_plan or bind:
                        raise ValueError("Device or binding changed since the round")
                    if new_page:
                        raise ValueError("Created page changed since the round")
                    if is_lua or new is None:
                        raise ValueError("Lua changed since the round")
                    new = _undo_page(new,old,snap["snapshot"])
                if controls:
                    details = dict(addedWidgetIds=previous["removedWidgetIds"],
                                   removedWidgetIds=previous["addedWidgetIds"])
            elif device_plan or bind:
                new = rendered[name] if device_plan else render_bindings(semantic_snapshot, catalog, name, changes, old)
                if len(new) > io.MAX_BYTES or not isinstance(io.strict_json(new), dict):
                    raise ValueError("Invalid generated native document")
            elif new_page:
                new = (json.dumps(created[name],ensure_ascii=False,allow_nan=False,indent=2)+"\n").encode("utf-8")
            elif controls:
                scalars = [e for e in changes if e.get("op") not in WIDGET_EDITS]
                base = _json_patch(old,scalars,False,None)[0] if scalars else old
                if scalars:
                    before_page,after_page = io.strict_json(old),io.strict_json(base)
                    if before_page.get("ui_code") != after_page.get("ui_code"):
                        raise ValueError("Do not change page identity during widget editing")
                    for left,right in zip(before_page["widgets"],after_page["widgets"]):
                        if left["widgetId"]!=right["widgetId"] or (left!=right and any(
                                e.get("widgetId")==left["widgetId"] for e in controls)):
                            raise ValueError("Do not rename or edit a removed control in a structure round")
                new,details = edit_widgets(base,controls,dependency(path.with_suffix(".lua")) or b"",
                                           load_source=lambda name,sha:copy_source(path,name,sha))
            elif script_edit:
                names = widgets.get(path.with_suffix(".tui"),{}).get("tempRefMap",{})
                new = _script_edit(old or b"",changes,names)
            elif is_lua:
                if shared:
                    # Retain one copy per byte-identical module within this round only.
                    old = shared_sources.setdefault(old, old)
                    prefix = changes[0]["newText" if undo else "oldText"]
                    text = old.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
                    if "sharedLuaFunction" in plan:
                        from lua_function import locate
                        if locate(text, plan["sharedLuaFunction"]["name"])[0] != prefix:
                            raise ValueError("Shared Lua function changed")
                    elif not text.startswith(prefix):
                        raise ValueError("Shared Lua prefix changed")
                new, identity = _lua_patch(old,changes,undo,previous)
                if shared:
                    new = shared_sources.setdefault(new, new)
            else:
                new, identity = _json_patch(old,changes,undo,previous,manifest=path == manifest, relink=relink)
            if path == manifest and any(e["pathComponents"] == ["homePageId"] for e in changes):
                home_change = io.strict_json(old)["homePageId"], io.strict_json(new)["homePageId"]
            if order_paths:
                page_order = io.strict_json(new)["settings"].get("pageOrder")
            if controls:
                widgets[path] = details
            if is_lua and not undo and (old, new) not in checked_handlers:
                _check_handlers(old or b"", new)
                checked_handlers.add((old, new))
        except (ValueError, KeyError, TypeError) as error:
            conflicts.append(dict(path=name, reason=str(error)))
            continue
        if new == old:
            raise ValueError("No-op change: " + name)
        total += len(old or b"") + len(new or b"")
        if total > io.MAX_BYTES * 2:
            raise ValueError("Selected sources exceed the batch size limit")
        targets.append((path, old, new, dict(path=name, expectedSha256=before)))
        if (controls or script_edit or new_page or replace_order or device_plan or bind) and not undo:
            structural.append(targets[-1])
        item = dict(path=name, before=before, after=io.sha(new) if new is not None else None, identity=identity,
                    changes=len(changes), **details)
        if is_lua and new is not None:
            scripts.setdefault(new, name)
        evidence.append(item)
    if conflicts:
        return dict(success=False, written=False, conflicts=conflicts)

    if scripts:
        # Compile once per distinct module, without sharing Lua globals across pages.
        status = check_lua(scripts)
        for item in evidence:
            if item["path"].lower().endswith(".lua") and item["after"] is not None:
                item["luaSyntax"] = status
    staged = {p:new for p,_,new,_ in targets}
    pinned = None if undo else plan.get("revision")
    if relink:
        from project_changes import verify_relink
        pinned = verify_relink(manifest, plan, {**batch.staged, **staged} if batch is not None else staged, undo)
        if batch is not None:
            batch.relink_revision = pinned
    if page_order is not None:
        from hmi import page_order_targets, staged_page_paths
        pending = {**batch.staged, **staged} if batch is not None else staged
        try:
            paths = staged_page_paths(root / pages, pending)
            for page in page_order_targets(page_order, root / pages, paths):
                if page not in pending and dependency(page) is None:
                    raise ValueError("Missing settings.pageOrder target")
        except ValueError as error:
            return dict(success=False, written=False, conflicts=[dict(path=manifest.name, reason=str(error))])
    home_pages = {}
    if home_change:
        home = home_change[1]
        name = manifest.name
        try:
            # Earlier batches can refer to a path restored only in the virtual
            # undo view. Ignore its old location, which still exists on disk.
            visible, absent = set(staged), set()
            if batch is not None:
                for path, value in batch.staged.items():
                    if path.suffix.lower() == ".tui" and path not in staged:
                        (absent if value is None else visible).add(path)
            home_pages = _home_pages(root / pages, home_change, visible, absent)
            for code, page in home_pages.items():
                raw = staged[page] if code == home and page in staged else dependency(page)
                if raw is None or len(raw) > io.MAX_BYTES:
                    raise ValueError("Missing or oversized startup page: " + code)
                data = io.strict_json(raw)
                if not isinstance(data, dict) or data.get("ui_code") != code:
                    raise ValueError("Mismatched startup page identity: " + code)
            paths = {code:page.relative_to(root).as_posix() for code,page in home_pages.items()}
            if undo and paths != original[name].get("homePagePaths"):
                raise ValueError("Startup page location changed since the round")
            row = next(item for item in evidence if item["path"] == name)
            page = home_pages[home]
            row.update(homePageId=home, homePagePaths=paths,
                       homePageSha256=io.sha(staged[page] if page in staged else dependency(page)))
        except ValueError as error:
            return dict(success=False, written=False, conflicts=[dict(path=name, reason=str(error))])
    for (path,_,_,_),item in zip(targets,evidence):
        if path.suffix.lower()==".lua" and path.with_suffix(".tui") not in staged:
            page = dependency(path.with_suffix(".tui"))
            if page is None:
                raise ValueError("Missing paired page for "+path.name)
            item["pairedPageSha256"] = io.sha(page)
    for page,details in widgets.items():
        script = page.with_suffix(".lua")
        lua = staged[script] if script in staged else dependency(script)
        check_removals(staged[page],lua or b"",details["removedWidgetIds"])
        for transfer in details.get("crossPageCopies",[]):
            source = (root / transfer["sourcePath"]).with_suffix(".lua")
            review = check_transfer_lua(source.name,dependency(source) or b"",lua or b"",transfer["widgetIdMap"])
            if review:
                ids = {w["widgetId"] for w in io.strict_json(staged[page])["widgets"]}
                for change in review:
                    if "actualControlId" in change and change["actualControlId"] not in ids:
                        raise ValueError(f"Unknown control {change['actualControlId']} in {script.name}:{change['line']}")
                transfer["luaReview"] = review

    def verify_inputs():
        if verify_external is not None:
            verify_external()
        if getattr(args,"journal",None):
            args.journal.verify()
        if io.regular(manifest).read_bytes() != manifest_bytes or (
                plan_path is not None and io.regular(plan_path).read_bytes() != plan_bytes):
            raise ValueError("Manifest or plan changed during preparation")
        if page_set is not None and _page_set(manifest, targets) != page_set:
            raise ValueError("Page set changed during preparation")
        if home_pages and _home_pages(root / pages, home_pages, staged) != home_pages:
            raise ValueError("Startup page location changed during preparation")
        for path,data in dependencies.items():
            file = io.regular(path,exists=False)
            if (file.read_bytes() if file.exists() else None) != data:
                raise ValueError("Paired source changed during preparation: "+file.name)

    def preflight():
        nonlocal page_set
        from project_monitoring import copy_history_warnings
        page_set = _page_set(manifest, targets)
        if undo and created:
            from template_sync import validate_restoration
            report = validate_restoration(manifest, staged, validate)
        else:
            report = validate(manifest, staged=staged)
        copy_history_warnings(result, report)
        if not undo and "changeImpact" in report:
            result["changeImpact"] = report["changeImpact"]
        # Validation can traverse many pages. Recheck the inputs afterwards.
        verify_inputs()
        if not report["success"]:
            raise ValueError("Offline validation failed: " + " | ".join(report["errors"][:5]))

    result = dict(success=True, kind="hmi-file-" + args.command, project=binding, planHash=plan_hash,
                  utc=datetime.now(timezone.utc).isoformat(), files=evidence, automaticReplay=False)
    if batch is not None:
        if home_pages:
            batch.home_pages.append((home_pages, visible, absent))
        if move:
            batch.relocated.add(evidence[0]["movedPage"])
        return batch.capture(targets,result)
    if getattr(args,"journal",None):
        result["request"] = args.journal.tag()
    backup = None
    if structural:
        backup = _inverse(structural,binding,project["projectId"])
        result["undoSha256"] = io.sha(backup)
    # Recheck read-only dependencies and page membership after staging.
    page_set = None
    if preview_only:
        preflight()
        return dict(result, written=False)
    return io.commit_files(root, targets, output, round_result=result, preflight=preflight, undo_data=backup,
                           verify_inputs=verify_inputs, manifest_path=manifest, expected_revision=pinned,
                           verify_saved=verify_saved)
