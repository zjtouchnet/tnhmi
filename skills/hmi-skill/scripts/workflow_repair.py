"""Resolve proven widget index drift against a pinned workflow baseline."""

from collections import Counter, defaultdict
from copy import deepcopy

from json_delta import DeltaError, _is_scalar, _paths_overlap, _typed_equal, _validate_path_components
from project_facts import _token
from project_references import _key
from workflow_checks import _kind, _lookup, validate
from workflow_merge import REPLACE_KEYS


def _anchors(task):
    checks = task.get("acceptance")
    if not checks:
        return ()
    try:
        validate([dict(id=task.get("id"), checks=checks)])
    except ValueError:
        return ()
    return tuple(check for check in checks if check["kind"] == "widget" and check.get("pathComponents"))


def _replacement(change):
    if (not isinstance(change, dict) or change.keys() != REPLACE_KEYS or change["op"] != "replace"
            or not all(_is_scalar(change[key]) for key in ("oldValue", "newValue"))):
        return None
    try:
        path = _validate_path_components(change["pathComponents"])
    except DeltaError:
        return None
    if path[0] == "widgets" and (len(path) < 3 or path[2] == "widgetType"):
        return None
    return path


def _target(page_id, widgets, identities, change, path, anchors):
    if (len(path) < 3 or path[0] != "widgets" or type(path[1]) is not int
            or (len(path) > 3 and path[2] != "props") or path[2:] == ("props",)
            or _typed_equal(change["oldValue"], change["newValue"])):
        return None
    widget_ids = {_key(check["widgetId"]) for check in anchors if _key(check["pageId"]) == page_id
                  and tuple(check["pathComponents"]) == path[2:]
                  and _typed_equal(check["equals"], change["newValue"])}
    if len(widget_ids) != 1:
        return None
    indices = identities.get(next(iter(widget_ids)), ())
    if len(indices) != 1:
        return None
    index = indices[0]
    widget = widgets[index]
    if (_token(widget.get("widgetType"))
            and _typed_equal(_lookup(widget, path[2:]), change["oldValue"])):
        return ("widgets", index, *path[2:]), _token(widget["widgetId"])
    return None


def repair(snapshot, tasks):
    """Return copied tasks and value-free index corrections without reading or writing files."""
    corrected = deepcopy(tasks)
    by_file = defaultdict(list)
    for task_index, task in enumerate(corrected):
        for file_index, entry in enumerate(task.get("files", ())):
            if isinstance(entry, dict) and isinstance(entry.get("path"), str):
                by_file[entry["path"].casefold()].append((task_index, file_index, entry))
    anchors = [_anchors(task) for task in corrected]
    if not any(anchors):
        return corrected, []

    pages = {path.relative_to(snapshot.root).as_posix(): (path, document)
             for path, document in snapshot.documents.items()
             if _kind(snapshot, path) == "page" and type(document) is dict}
    page_counts = Counter(_key(_token(doc.get("ui_code"))) for _, doc in pages.values())
    fixes = []
    for entries in by_file.values():
        name = entries[0][2]["path"]
        if name not in pages:
            continue
        source, document = pages[name]
        baseline = snapshot.hashes[source]
        if any(entry["path"] != name or entry.get("expectedSha256") != baseline
               or not isinstance(entry.get("changes"), list) for _, _, entry in entries):
            continue
        changes = [(task_index, file_index, change_index, change, _replacement(change))
                   for task_index, file_index, entry in entries
                   for change_index, change in enumerate(entry["changes"])]
        if any(path is None for _, _, _, _, path in changes):
            continue
        widgets = document.get("widgets")
        page_id = _key(_token(document.get("ui_code")))
        if (not page_id or page_counts[page_id] != 1 or type(widgets) is not list
                or any(type(widget) is not dict for widget in widgets)):
            continue
        identities = defaultdict(list)
        for index, widget in enumerate(widgets):
            identities[_key(_token(widget.get("widgetId")))].append(index)

        targets = [_target(page_id, widgets, identities, change, path, anchors[task_index])
                   for task_index, _, _, change, path in changes]
        for position, target in enumerate(targets):
            if target is None:
                continue
            destination, widget_id = target
            task_index, file_index, change_index, change, source_path = changes[position]
            if destination == source_path or any(
                other != position and (_paths_overlap(destination, other_path)
                                       or (targets[other] is not None
                                           and _paths_overlap(destination, targets[other][0])))
                for other, (*_, other_path) in enumerate(changes)
            ):
                continue
            task = corrected[task_index]
            task["files"][file_index]["changes"][change_index] = dict(change, pathComponents=list(destination))
            fixes.append(((task_index, file_index, change_index),
                          dict(taskId=task["id"], path=name, fromIndex=source_path[1],
                               toIndex=destination[1], widgetId=widget_id)))
    return corrected, [fix for _, fix in sorted(fixes)]
