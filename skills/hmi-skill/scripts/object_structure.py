"""Compile exact object structure requests into guarded native file entries."""

from copy import deepcopy
import re

import file_round
import hmi_tasks as io
from page_builder import Builder
from project_index import _bytes
from project_integrity import _object, _rows
from project_security import _text
from widget_round import check_removals, check_transfer_lua, edit_widgets, resolve_text
import workflow_checks
import workflow_plan


STRUCTURE_OPS = frozenset(("createPage", "addWidget", "copyWidgets", "removeWidget"))
_COMMON = {"id", "op", "target"}
_SHAPES = {
    "createPage": (set(), {"folder", "page", "widgets"}),
    "addWidget": ({"widgets"}, set()),
    "copyWidgets": ({"sources", "dx", "dy"}, set()),
    "removeWidget": (set(), set()),
}
_PAGE_FIELDS = {"displayName", "pageWidth", "pageHeight", "backgroundColor"}
_COPY_CHECK_FIELDS = ("widgetId", "widgetType", "x", "y", "width", "height", "group_id")
_MAX_CHANGES = 256
_EOL = re.compile(r"\r\n|\r|\n")


def _shape(operation):
    if not isinstance(operation, dict) or not isinstance(operation.get("op"), str):
        raise io.TaskError("invalid_operation", "Expected an explicit structure operation")
    kind = operation["op"]
    required, optional = _SHAPES.get(kind, (set(), set()))
    after = operation.get("dependsOn", [])
    if (kind not in STRUCTURE_OPS or not (_COMMON | required) <= operation.keys()
            or operation.keys() - (_COMMON | required | optional | {"dependsOn", "lua"})
            or not workflow_plan._valid_id(operation["id"])
            or not isinstance(after, list) or not all(workflow_plan._valid_id(i) for i in after)
            or len(set(after)) != len(after) or operation["id"] in after):
        raise io.TaskError("invalid_operation", "Invalid fields or dependencies for a structure operation")


def _file(path, digest, changes):
    return dict(path=path, expectedSha256=digest, changes=changes)


def _candidate(row):
    return dict(row["target"], name=row["name"], path=row["path"], pathComponents=list(row["base"]))


def _context(intent, candidates, hashes):
    return dict(intent=intent, status="matched", candidates=candidates, sourceHashes=hashes,
                references=[], questions=[], steps=[])


def _select(catalog, target, kind):
    row = catalog.resolve(target)
    if row["target"]["kind"] != kind:
        raise io.TaskError("invalid_operation_target", "The selector must address a " + kind)
    return row


def _additions(widgets, *, allow_empty=False):
    if not isinstance(widgets, list) or len(widgets) > _MAX_CHANGES or (not widgets and not allow_empty):
        raise io.TaskError("invalid_operation", "widgets must be a bounded array of native widget deltas")
    changes = []
    for item in widgets:
        if not isinstance(item, dict):
            raise io.TaskError("invalid_operation", "Expected a native widget delta")
        widget = deepcopy(item)
        change = dict(op="addWidget", widget=widget)
        if "tempRef" in widget:
            change["tempRef"] = widget.pop("tempRef")
        changes.append(change)
    return changes


def _lua_edits(operation):
    if "lua" not in operation:
        return []
    edits = operation["lua"]
    if not isinstance(edits, list) or not 1 <= len(edits) <= _MAX_CHANGES:
        raise io.TaskError("invalid_operation", "lua must contain bounded native Lua text edits")
    fields = {"appendText": {"op", "newText"}, "replaceText": {"op", "oldText", "newText"}}
    for edit in edits:
        if not isinstance(edit, dict) or not isinstance(edit.get("op"), str) or edit.keys() != fields.get(edit["op"]):
            raise io.TaskError("invalid_operation", "Lua edits require appendText or replaceText and their exact fields")
        if any(not isinstance(edit[key], str) or "\0" in edit[key] for key in edit.keys() - {"op"}):
            raise io.TaskError("invalid_operation", "Lua edit values must be plain text")
    return deepcopy(edits)


def _lua_preview(path, original, changes, names):
    if not changes:
        return original, []
    structural = any(edit["op"] == "appendText" or not edit["newText"].strip()
                     or "{{cid:" in edit["newText"] for edit in changes)
    replacements = [edit for edit in changes if edit["op"] == "replaceText"]
    staged = (file_round._script_edit(original, replacements, names) if structural
              else file_round._lua_patch(original, replacements, False, None)[0])
    before = original.decode("utf-8-sig")
    newline = _EOL.search(before)
    eol = newline[0] if newline else "\n"
    rendered = []
    for change in changes:
        if change["op"] == "appendText":
            size = len(staged)
            staged = file_round._append_lua(staged, change, names)
            new, old = staged[size:].decode("utf-8"), ""
        else:
            new = _EOL.sub(lambda _: eol, resolve_text(change["newText"], names))
            old = _EOL.sub(lambda _: eol, change["oldText"])
        rendered.append((new, old))
    if staged == original:
        raise io.TaskError("unchanged_operation", "The paired Lua would remain identical")
    file_round._check_handlers(original, staged)
    after = staged.decode("utf-8-sig")
    checks = []
    for new, old in rendered:
        group = [dict(kind="lua", path=path, contains=new[i:i+4096]) for i in range(0, len(new), 4096)]
        if old and len(old) <= 4096 and old not in after:
            group.append(dict(kind="lua", path=path, contains=old, present=False))
        checks.append(group)
    return staged, checks


def _widget_check(page, cid, **condition):
    return dict(kind="widget", pageId=page, widgetId=cid, **condition)


def _new_page(snapshot, catalog, operation):
    target = operation["target"]
    if (not isinstance(target, dict) or target.keys() != {"kind", "id"} or target["kind"] != "page"
            or not workflow_checks._identifier(target["id"]) or not file_round._valid_page_id(target["id"])):
        raise io.TaskError("invalid_operation_target", "Use a valid new page ID as the exact page selector")
    page_id = target["id"]
    if any(row["target"]["kind"] == "page" and row["target"]["id"].casefold() == page_id.casefold()
           for row in catalog.rows):
        raise io.TaskError("occupied_page", "The page ID is already used")
    pages = snapshot.inventory[2]
    folder = pages.joinpath(*workflow_checks._path_parts(operation["folder"])) if "folder" in operation else pages
    page_path = io.regular(folder / (page_id + ".tui"), exists=False)
    lua_path = io.regular(page_path.with_suffix(".lua"), exists=False)
    file_round._check_page_folder(snapshot.root, page_path)
    if page_path.exists() or lua_path.exists() or any(
        path.parent == folder and path.stem.casefold() == page_id.casefold()
        and path.suffix.lower() in (".tui", ".lua") for path in snapshot.hashes
    ):
        raise io.TaskError("occupied_page", "The destination page or its paired Lua is already used")
    path, script = (p.relative_to(snapshot.root).as_posix() for p in (page_path, lua_path))
    workflow_checks._path_parts(path)
    workflow_checks._path_parts(script)

    fields = operation.get("page", {})
    if (not isinstance(fields, dict) or fields.keys() - _PAGE_FIELDS
            or any(not isinstance(fields[k], str) or not fields[k].strip() or "\0" in fields[k]
                   for k in fields.keys() & {"displayName", "backgroundColor"})):
        raise io.TaskError("invalid_operation", "Invalid native page metadata")
    base = Builder().apply(dict(page=dict({"displayName": page_id, **fields}, ui_code=page_id)))
    controls = _additions(operation.get("widgets", []), allow_empty=True)
    staged, details = edit_widgets(_bytes(base), controls, b"")
    page = io.strict_json(staged)
    names = details["tempRefMap"]
    lua = operation.get("lua", "-- Paired page Lua\n")
    if not isinstance(lua, str):
        raise io.TaskError("invalid_operation", "A new page's paired Lua must be plain text")
    script_changes = [dict(op="appendText", newText=resolve_text(lua, names))]
    _, lua_checks = _lua_preview(script, b"", script_changes, {})
    files = [_file(path, None, [dict(op="createPage", page=page)]), _file(script, None, script_changes)]
    file_round._created_pages(files)
    checked_fields = ("ui_code", "displayName", "pageWidth", "pageHeight", "backgroundColor")
    checks = [dict(kind="json", path=path, pathComponents=[key], equals=page[key]) for key in checked_fields]
    checks.extend(_widget_check(page_id, widget["widgetId"], equals=widget) for widget in page["widgets"])
    checks.extend(lua_checks[0])
    candidate = dict(target, name=page["displayName"], path=path, pathComponents=[])
    return dict(files=files, checks=checks, checksById={operation["id"]: checks}, tempRefMap=names,
                context=_context("create", [candidate], {}))


def _existing_request(snapshot, catalog, operation):
    kind = operation["op"]
    row = _select(catalog, operation["target"], "widget" if kind == "removeWidget" else "page")
    target, path = row["target"], row["path"]
    candidates = [_candidate(row)]
    if kind == "addWidget":
        edits = _additions(operation["widgets"])
    elif kind == "removeWidget":
        security = _object(snapshot.documents[snapshot.manifest].get("security"))
        if any(row.get("targetKind") == "control"
               and _text(row, "pageId").casefold() == target["pageId"].casefold()
               and _text(row, "controlId").casefold() == target["id"].casefold()
               for _, row in _rows(security, "permissions")):
            raise io.TaskError("structure_reference_conflict",
                               "A project security permission still targets this widget")
        edits = [dict(op=kind, widgetId=target["id"])]
    else:
        sources = operation["sources"]
        if not isinstance(sources, list) or not 1 <= len(sources) <= _MAX_CHANGES:
            raise io.TaskError("invalid_operation", "sources must be a bounded array of exact widget selectors")
        refs, source_paths = {}, set()
        for source in sources:
            if not isinstance(source, dict) or source.keys() != {"target", "tempRef"}:
                raise io.TaskError("invalid_operation", "Each copy source needs a widget target and tempRef")
            match = _select(catalog, source["target"], "widget")
            cid = match["target"]["id"]
            if cid in refs:
                raise io.TaskError("invalid_operation", "Copy source widgets must be distinct")
            refs[cid] = source["tempRef"]
            source_paths.add(match["path"])
            candidates.append(_candidate(match))
        if len(source_paths) != 1:
            raise io.TaskError("invalid_operation", "Copy one combination from a single source page")
        source_path = source_paths.pop()
        change = dict(op=kind, sources=refs, dx=operation["dx"], dy=operation["dy"])
        if source_path != path:
            change.update(sourcePath=source_path, expectedSourceSha256=snapshot.hashes[snapshot.root / source_path])
        edits = [change]
    return path, candidates, edits, _lua_edits(operation)


def _existing_group(snapshot, catalog, operations):
    requests = []
    for operation in operations:
        try:
            requests.append(_existing_request(snapshot, catalog, operation))
        except io.TaskError as error:
            error.details.setdefault("taskId", operation["id"])
            raise
    paths = {path for path, *_ in requests}
    if len(paths) != 1:
        raise io.TaskError("invalid_operation", "Group structure operations by target page")
    path = paths.pop()
    page_path = snapshot.root / path
    lua_path = page_path.with_suffix(".lua")
    script = lua_path.relative_to(snapshot.root).as_posix()
    page = snapshot.documents[page_path]
    lua = snapshot.documents.get(lua_path, b"")
    controls = [edit for _, _, edits, _ in requests for edit in edits]
    script_edits = [edit for _, _, _, edits in requests for edit in edits]
    if max(len(controls), len(script_edits)) > _MAX_CHANGES:
        raise io.TaskError("invalid_operation", "Use at most 256 changes for each native file")
    widget_checks = sum(len(edit["sources"]) * len(_COPY_CHECK_FIELDS) if edit["op"] == "copyWidgets" else 1
                        for edit in controls)
    if widget_checks > workflow_checks.MAX_CHECKS:
        raise io.TaskError("invalid_operation", "The structural group exceeds the acceptance check limit")

    def load_source(name, sha):
        path = snapshot.root / name
        if snapshot.hashes[path] != sha:
            raise ValueError("Copy source baseline mismatch")
        return snapshot.documents[path]

    staged, details = edit_widgets(_bytes(page), controls, lua, load_source=load_source)
    names = details["tempRefMap"]
    if lua_path not in snapshot.documents and any(edit["op"] != "appendText" for edit in script_edits):
        raise io.TaskError("invalid_operation", "Creating paired Lua requires appendText")
    script_staged, script_checks = _lua_preview(script, lua, script_edits, names)
    _check_references(snapshot, staged, script_staged, details)

    files = [_file(path, snapshot.hashes[page_path], controls)]
    if script_edits:
        files.append(_file(script, snapshot.hashes.get(lua_path), script_edits))
    cids = iter(details["addedWidgetIds"])
    lua_checks = iter(script_checks)
    widgets = {widget["widgetId"]: widget for widget in io.strict_json(staged)["widgets"]}
    checks_by_id, candidates, hashes = {}, [], {}
    for operation, (_, selected, edits, lua_edits) in zip(operations, requests):
        checks = []
        for edit in edits:
            if edit["op"] == "removeWidget":
                checks.append(_widget_check(page["ui_code"], edit["widgetId"], present=False))
            elif edit["op"] == "addWidget":
                cid = next(cids)
                checks.append(_widget_check(page["ui_code"], cid, equals=widgets[cid]))
            else:
                # Copied event IDs are regenerated during each native run. Check
                # stable structure without including private source properties.
                for _ in edit["sources"]:
                    cid = next(cids)
                    checks.extend(_widget_check(page["ui_code"], cid, pathComponents=[key], equals=widgets[cid][key])
                                  for key in _COPY_CHECK_FIELDS)
        for _ in lua_edits:
            checks.extend(next(lua_checks))
        checks_by_id[operation["id"]] = checks
        for row in selected:
            if row not in candidates:
                candidates.append(row)
            for native in (snapshot.root / row["path"], (snapshot.root / row["path"]).with_suffix(".lua")):
                if native in snapshot.hashes:
                    hashes[native.relative_to(snapshot.root).as_posix()] = snapshot.hashes[native]
    return dict(files=files, checks=[check for checks in checks_by_id.values() for check in checks],
                checksById=checks_by_id, tempRefMap=names, context=_context("modify", candidates, hashes))


def _check_references(snapshot, staged, lua, details):
    try:
        check_removals(staged, lua, details["removedWidgetIds"])
        for transfer in details.get("crossPageCopies", []):
            source = (snapshot.root / transfer["sourcePath"]).with_suffix(".lua")
            review = check_transfer_lua(source.name, snapshot.documents.get(source, b""), lua,
                                        transfer["widgetIdMap"])
            if review:
                ids = {w["widgetId"] for w in io.strict_json(staged)["widgets"]}
                if any("actualControlId" in row and row["actualControlId"] not in ids for row in review):
                    raise ValueError("Unknown Lua widget ID")
    except ValueError:
        raise io.TaskError("structure_reference_conflict",
                           "Review retained widget references and paired Lua before editing") from None


def compile_group(snapshot, catalog, operations):
    """Prepare one new page or a sequence of native structural edits to one existing page."""
    if not isinstance(operations, list) or not 1 <= len(operations) <= _MAX_CHANGES:
        raise io.TaskError("invalid_operation", "Expected a bounded list of structure operations")
    for operation in operations:
        try:
            _shape(operation)
        except io.TaskError as error:
            if isinstance(operation, dict) and workflow_plan._valid_id(operation.get("id")):
                error.details.setdefault("taskId", operation["id"])
            raise
    if len({op["id"] for op in operations}) != len(operations):
        raise io.TaskError("invalid_operation", "Group operation IDs must be distinct")
    try:
        if any(op["op"] == "createPage" for op in operations):
            if len(operations) != 1:
                raise io.TaskError("invalid_operation", "Put new page widgets and Lua in the createPage operation")
            result = _new_page(snapshot, catalog, operations[0])
        else:
            result = _existing_group(snapshot, catalog, operations)
        workflow_checks.validate([dict(id=key, checks=checks) for key, checks in result["checksById"].items()])
    except io.TaskError:
        raise
    except (ValueError, TypeError, KeyError, AttributeError, OSError, OverflowError, RecursionError):
        raise io.TaskError("invalid_structure", "Native page, widget, Lua or acceptance validation failed") from None
    return result


def compile_structure(snapshot, catalog, operation):
    """Resolve one exact structure request on the captured revision."""
    return compile_group(snapshot, catalog, [operation])
