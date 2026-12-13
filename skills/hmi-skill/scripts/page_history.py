"""Native page history shared by template synchronization and direct editing."""
import json

import hmi_tasks as io
from json_delta import _serialize
from project_references import _key


_MISSING = object()


def _digest(value):
    if value is _MISSING:
        return None
    return io.sha(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode())


def _by_id(items, field="widgetId"):
    result = {}
    seen = set()
    for item in items:
        name = item.get(field)
        if not isinstance(name, str) or not name.strip() or name != name.strip() or _key(name) in seen:
            raise ValueError("Missing or duplicate " + field)
        seen.add(_key(name))
        result[name] = item
    return result


def _expand(page, script):
    doc = dict(page)
    doc["widgets"] = _by_id(doc.get("widgets", []))
    for key, widget in doc["widgets"].items():
        props = widget.get("props", {})
        for field in ("chartBindings", "gridBindings"):
            if field in props:
                if not isinstance(props[field], list):
                    raise ValueError("Expected an array for " + field)
                props = dict(props)
                props[field] = _by_id(props[field], "id")
                doc["widgets"][key] = dict(widget, props=props)
    return {"page": doc, "lua": script}


def _collapse(page):
    page["widgets"] = list(page["widgets"].values())
    for widget in page["widgets"]:
        props = widget.get("props", {})
        for field in ("chartBindings", "gridBindings"):
            if field in props:
                props[field] = list(props[field].values())
    return page


def _children(path, value):
    # Address, layout and source bits belong to one binding. Never mix a local
    # device with an inherited address. Positional lists are also indivisible.
    if len(path) >= 3 and path[-3] in ("chartBindings", "gridBindings") and path[-1] == "binding":
        return False
    return (isinstance(value, dict) and "sourceType" not in value
            and not {"deviceId", "segment", "address"}.issubset(value)
            and (not path or path[-1] not in ("readDevice", "writeDevice", "deviceVariable")))


def _fingerprints(doc):
    rows = {}
    def visit(value, path):
        rows[path] = _digest(value)
        if _children(path, value):
            for key, child in value.items():
                visit(child, path+(key,))
    visit(doc, ())
    return rows


def _inverse(targets, project_key, project_id):
    # Only affected source files go into the private local undo plan. The
    # ordinary receipt contains digests, never the contents of pages or Lua.
    rows = []
    for path, old, new, entry in targets:
        row = dict(path=entry["path"], after=io.sha(new),
                   original=old.decode("utf-8") if old is not None else None)
        if old is not None and path.suffix.lower() == ".tui":
            after = _expand(io.strict_json(new), "")["page"]
            row["snapshot"] = [[list(k),v] for k,v in _fingerprints(after).items()]
        rows.append(row)
    return json.dumps(dict(project=project_key, projectId=project_id, files=rows), ensure_ascii=False, allow_nan=False).encode()


def _undo_page(original, current, snapshot):
    """Reverse only this round's edits. A binding or event array is indivisible."""
    after = {tuple(path):digest for path,digest in snapshot}
    prior = _expand(io.strict_json(original), "")["page"]
    live = _expand(io.strict_json(current), "")["page"]
    if prior.get("ui_code") != live.get("ui_code"):
        raise ValueError("Page identity changed since the round")
    children = {}
    for path in after:
        if path:
            children.setdefault(path[:-1], []).append(path[-1])

    def ordered_keys(path, old, now):
        # Keep current sibling order. Restore removed entries next to their
        # original neighbours, including a run of consecutive deletions.
        pending, before = [], {}
        for key in old:
            if key in now:
                if pending:
                    before[key], pending = pending, []
            else:
                pending.append(key)
        for key in now:
            yield from before.get(key, ())
            yield key
        yield from pending
        for key in children.get(path, ()):
            if key not in now and key not in old:
                yield key

    def revert(path, old, now):
        expected = after.get(path)
        if _digest(old) == expected:
            return now
        # Sorted hashes cannot distinguish a manual reorder of keyed arrays.
        # Resolve containers first so that a reorder alone also survives undo.
        if (_children(path, old) and _children(path, now)
                and (path in children or expected == _digest({}))):
            result = {}
            for key in ordered_keys(path, old, now):
                child = revert(path+(key,), old.get(key, _MISSING), now.get(key, _MISSING))
                if child is not _MISSING:
                    result[key] = child
            return result
        if _digest(now) == expected:
            return old
        raise ValueError("Subsequent edit conflicts at " + "/".join(path))
    result = revert((), prior, live)
    # A whole group can disappear during a move and its number can be
    # reassigned before undo. Only a surviving original member joins the
    # restored controls and a later manual addition to the same group.
    restored, manual, retained = set(), set(), set()
    for cid,widget in result["widgets"].items():
        group = widget.get("group_id",0)
        if not group:
            continue
        if live["widgets"].get(cid,{}).get("group_id") != group:
            restored.add(group)
        elif prior["widgets"].get(cid,{}).get("group_id") != group:
            manual.add(group)
        else:
            retained.add(group)
    conflicts = (restored & manual) - retained
    if conflicts:
        raise ValueError(f"Undo would merge restored widgets into independent group_id {min(conflicts)}")
    result = _collapse(result)
    return _serialize(result, current.decode("utf-8-sig"), current.startswith(b"\xef\xbb\xbf"))


