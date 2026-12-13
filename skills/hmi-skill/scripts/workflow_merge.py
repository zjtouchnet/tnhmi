"""Combine ordered workflow task fragments into one guarded native file round."""

from copy import deepcopy
from pathlib import PurePosixPath
import re

from json_delta import DeltaError, _is_scalar, _paths_overlap, _typed_equal, _validate_path_components
from widget_round import WIDGET_EDITS


MAX_FILES = 32
MAX_CHANGES = 256
JSON_EDITS = {"replace", "add", "createPage", "bindRead", "devicePlan", *WIDGET_EDITS}
LUA_EDITS = {"replaceText", "appendText"}
FILE_KEYS = {"path", "expectedSha256", "changes"}
REPLACE_KEYS = {"op", "pathComponents", "oldValue", "newValue"}
RESERVED_NAME = re.compile(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]", re.I)


class Conflict(ValueError):
    """A plan conflict with identifiers and no original or replacement values."""

    def __init__(self, code: str, task_ids: list[str], path: str, message: str):
        super().__init__(message)
        self.code = code
        self.task_ids = list(task_ids)
        self.path = path


def _path(name, task_id, spellings):
    parts = name.split("/") if isinstance(name, str) else []
    if not parts or any(
        part in ("", ".", "..") or part.endswith((" ", "."))
        or RESERVED_NAME.fullmatch(part.split(".", 1)[0].rstrip(" "))
        or any(ord(ch) < 32 or ch in '<>:"\\|?*' for ch in part)
        for part in parts
    ):
        raise Conflict("invalid_path", [task_id], "", "Use a canonical project-relative path.")
    suffix = PurePosixPath(name).suffix.lower()
    if suffix not in {".tnp", ".tui", ".lua", ".json"} or (suffix == ".tnp" and len(parts) != 1):
        raise Conflict("invalid_path", [task_id], name, "Use a native project file path.")
    for index in range(1, len(parts) + 1):
        prefix = "/".join(parts[:index])
        is_file = index == len(parts)
        exact, owner, was_file = spellings.setdefault(prefix.casefold(), (prefix, task_id, is_file))
        if exact != prefix or was_file != is_file:
            raise Conflict("path_alias", list(dict.fromkeys((owner, task_id))), name,
                           "Paths must use consistent casing and file and directory names.")
    return name.casefold(), suffix


def _replacement_path(change, name, task_ids):
    try:
        if set(change) != REPLACE_KEYS:
            raise DeltaError("Invalid replacement shape")
        if name.lower().endswith(".tnp"):
            if change["pathComponents"] == ["homePageId"]:
                return ("homePageId",)
            if isinstance(change["pathComponents"], list) and change["pathComponents"][:1] in (
                ["paths"], ["schemaVersion"]
            ):
                raise DeltaError("Invalid manifest replacement")
        return _validate_path_components(change["pathComponents"])
    except DeltaError:
        raise Conflict("unsafe_combination", task_ids, name,
                       "This JSON replacement cannot be combined across tasks.") from None


def _combine(entry, incoming, owners, task_id):
    name = entry["path"]
    before = entry["changes"]
    if all(c["op"] == "bindRead" for c in before + incoming):
        if len(before) + len(incoming) > MAX_CHANGES:
            raise Conflict("change_limit", [*owners, task_id], name, "Too many bindings")
        before.extend(incoming)
        return
    if _typed_equal(before, incoming):
        return
    task_ids = [*owners, task_id]
    if (entry["expectedSha256"] is None or name.lower().endswith(".lua")
            or any(change["op"] != "replace" for change in before + incoming)):
        raise Conflict("unsafe_combination", task_ids, name,
                       "Put different Lua or structural changes to the same file in one task.")
    paths = [_replacement_path(change, name, task_ids) for change in before]
    additions = []
    incoming_paths = []
    for change in incoming:
        path = _replacement_path(change, name, task_ids)
        if any(_paths_overlap(path, prior) for prior in incoming_paths):
            raise Conflict("overlapping_changes", [task_id], name,
                           "A task contains replacements at overlapping JSON paths.")
        incoming_paths.append(path)
        for earlier, earlier_path in zip(before, paths):
            if _paths_overlap(path, earlier_path):
                if _typed_equal(change, earlier):
                    break
                conflicting = [owner for owner, changes in owners.items()
                               if any(_typed_equal(prior, earlier) for prior in changes)]
                raise Conflict("overlapping_changes", [*conflicting, task_id], name,
                               "Tasks propose different replacements at overlapping JSON paths.")
        else:
            additions.append(change)
    if not all(_is_scalar(change[key]) for change in before + incoming for key in ("oldValue", "newValue")):
        raise Conflict("unsafe_combination", task_ids, name,
                       "Only scalar JSON replacements can be combined across tasks.")
    if len(before) + len(additions) > MAX_CHANGES:
        raise Conflict("change_limit", task_ids, name, "Use at most 256 changes per native file.")
    before.extend(additions)


def _has_complete_task(left, right, entries, submissions, *, required_left=None):
    return any(
        task_id in submissions[right]
        and _typed_equal(submissions[right][task_id], entries[right]["changes"])
        and (_typed_equal(changes, entries[left]["changes"]) if required_left is None else
             all(any(_typed_equal(required, change) for change in changes) for required in required_left))
        for task_id, changes in submissions[left].items()
    )


def _affects_page_behavior(change):
    if change["op"] != "replace":
        return True
    path = change.get("pathComponents")
    return (isinstance(path, list) and (path[:1] in (["bindings"], ["events"])
            or (path[:1] == ["widgets"] and path[2:4] == ["props", "interactions"])))


def _check_dependencies(entries, submissions, copy_sources, task_order):
    def task_ids(left, right):
        owners = submissions[left].keys() | submissions[right].keys()
        return [task_id for task_id in task_order if task_id in owners]

    for key, page in entries.items():
        if not key.endswith(".tui"):
            continue
        lua_key = key[:-4] + ".lua"
        if lua_key not in entries:
            continue
        script = entries[lua_key]
        if page["path"][:-4] != script["path"][:-4]:
            raise Conflict("path_alias", task_ids(key, lua_key), script["path"],
                           "A page and its paired Lua must use the same path spelling.")
        behavior = [change for change in page["changes"] if _affects_page_behavior(change)]
        placeholders = any(isinstance(change.get("newText"), str) and "{{cid:" in change["newText"]
                           for change in script["changes"])
        if (behavior or placeholders) and not _has_complete_task(key, lua_key, entries, submissions,
                                                                required_left=behavior or None):
            raise Conflict("paired_page_conflict", task_ids(key, lua_key), page["path"],
                           "Keep changes to page structure, actions or bindings and dependent Lua in one task.")

    for destination, source, source_name in copy_sources:
        for dependency in (source, source[:-4] + ".lua"):
            if dependency not in entries:
                continue
            dependency_name = entries[dependency]["path"]
            if dependency_name[:-4] != source_name[:-4]:
                raise Conflict("path_alias", task_ids(destination, dependency), dependency_name,
                               "A copy source and its paired Lua must use the same path spelling.")
            if not _has_complete_task(destination, dependency, entries, submissions):
                raise Conflict("copy_source_conflict", task_ids(destination, dependency), dependency_name,
                               "Keep widget copies and edits to their source page or Lua in the same task.")


def merge(tasks: list[dict]) -> list[dict]:
    """Preserve task and change order, leaving project checks to native apply."""
    if not isinstance(tasks, list):
        raise Conflict("invalid_tasks", [], "", "Expected a list of ordered workflow tasks.")
    entries, submissions, spellings = {}, {}, {}
    task_order, copy_sources = {}, []
    manifest = None
    for task in tasks:
        task_id = task.get("id") if isinstance(task, dict) else None
        if not isinstance(task_id, str) or not task_id.strip():
            raise Conflict("invalid_task", [], "", "Each workflow task needs a nonempty ID.")
        if task_id in task_order:
            raise Conflict("duplicate_task", [task_id], "", "Each workflow task needs a distinct ID.")
        task_order[task_id] = None
        if "pointRelink" in task:
            raise Conflict("unsupported_operation", [task_id], "", "Point relinking requires a separate native plan.")
        if not isinstance(task.get("files"), list):
            raise Conflict("invalid_task", [task_id], "", "Each workflow task needs a files list.")
        for item in task["files"]:
            if not isinstance(item, dict) or set(item) != FILE_KEYS:
                raise Conflict("invalid_file", [task_id], "", "Use native file entries with a path, baseline and changes.")
            name, baseline, changes = item["path"], item["expectedSha256"], item["changes"]
            key, suffix = _path(name, task_id, spellings)
            if suffix == ".tnp":
                if manifest is not None and manifest != key:
                    raise Conflict("multiple_manifests", list(dict.fromkeys((*submissions[manifest], task_id))), name,
                                   "Use a single project manifest in a native file round.")
                manifest = key
            if task_id in submissions.get(key, {}):
                raise Conflict("duplicate_file", [task_id], name, "List each file once per task.")
            if baseline is not None and (not isinstance(baseline, str) or not re.fullmatch(r"[0-9a-f]{64}", baseline)):
                raise Conflict("invalid_baseline", [task_id], name, "Use a lowercase SHA-256 or a null creation baseline.")
            if not isinstance(changes, list) or not changes or not all(isinstance(change, dict) for change in changes):
                raise Conflict("invalid_changes", [task_id], name, "Each file needs a nonempty list of change objects.")
            if len(changes) > MAX_CHANGES:
                raise Conflict("change_limit", [task_id], name, "Use at most 256 changes per native file.")
            allowed = LUA_EDITS if suffix == ".lua" else JSON_EDITS
            for change in changes:
                op = change.get("op")
                if not isinstance(op, str) or op not in allowed or "pointRelink" in change:
                    raise Conflict("unsupported_operation", [task_id], name, "Use operations supported by a regular native file round.")
                if op == "copyWidgets" and "sourcePath" in change:
                    source, source_suffix = _path(change["sourcePath"], task_id, spellings)
                    if source_suffix != ".tui" or source == key:
                        raise Conflict("invalid_path", [task_id], name, "Copy widgets from a different native page.")
                    copy_sources.append((key, source, change["sourcePath"]))
            owners = submissions.setdefault(key, {})
            if key in entries:
                participants = [*owners, task_id]
                if entries[key]["expectedSha256"] != baseline:
                    raise Conflict("baseline_conflict", participants, name, "Tasks used different source baselines.")
                _combine(entries[key], changes, owners, task_id)
            else:
                if len(entries) == MAX_FILES:
                    raise Conflict("file_limit", list(task_order), name, "Use at most 32 files per native round.")
                entries[key] = dict(item, changes=list(changes))
            owners[task_id] = changes
    if not entries:
        raise Conflict("invalid_files", list(task_order), "", "A native file round needs at least one file.")
    _check_dependencies(entries, submissions, copy_sources, task_order)
    return deepcopy(list(entries.values()))
