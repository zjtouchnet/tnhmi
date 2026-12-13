"""Describe saved native template relationships in a pinned project snapshot."""
from collections import defaultdict
import re

import hmi_tasks as io
from page_history import _digest
from project_facts import _token
from project_integrity import _object, _rows
from project_references import _key


_SHA256 = re.compile(r"[a-f0-9]{64}")
_INSTANCE_ID = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_INSTANCE_SAMPLE = 8
_OVERRIDE_SAMPLE = 32


def _sha256(value):
    return isinstance(value, str) and bool(_SHA256.fullmatch(value))


def _page(documents, directory, page_id, role, warnings):
    candidates = [path for path, doc in documents.items()
                  if path.is_relative_to(directory) and path.suffix.lower() == ".tui"
                  and _key(page_id) in (_key(path.stem), _key(_object(doc).get("ui_code")))]
    if not candidates:
        warnings.append(role + "_page_missing")
    elif len(candidates) > 1:
        warnings.append(role + "_page_ambiguous")
    elif candidates[0].stem != page_id or _object(documents[candidates[0]]).get("ui_code") != page_id:
        warnings.append(role + "_page_mismatch")
    else:
        return candidates[0]
    return None


def _overrides(value, widget, warnings):
    if not isinstance(value, list) or any(
        not isinstance(path, list) or not path or not all(isinstance(key, str) for key in path)
        or (path[0] != "page" and path != ["lua"]) for path in value
    ) or len({tuple(path) for path in value}) != len(value):
        warnings.append("invalid_saved_overrides")
        return None, []
    prefix = ["page", "widgets", widget]
    matches = [path for path in value if widget is None or path[:len(prefix)] == prefix
               or prefix[:len(path)] == path]
    # Keep literal, complete restore paths. Omit unusually large paths instead
    # of returning shortened keys that would name a different property.
    sample = [list(path) for path in matches if len(path) <= 32 and all(len(key) <= 128 for key in path)]
    return len(matches), sample[:_OVERRIDE_SAMPLE]


def _recorded_widget(record, widget):
    base = record.get("base")
    prefix = ["page", "widgets", widget]
    return isinstance(base, list) and any(
        isinstance(entry, list) and len(entry) == 2 and entry[0] == prefix and _sha256(entry[1])
        for entry in base
    )


def _ambiguous(page_id, widget):
    result = dict(pageId=page_id, status="inconsistent", warnings=["ambiguous_instance_metadata"],
                  changedSinceSync=None, sourceChangedSinceSync=None, savedOverrideCount=None,
                  savedOverridePaths=[], savedOverridePathsTruncated=False)
    if widget is not None:
        result["widgetStatus"] = "review"
    return result


def _instance(snapshot, record_path, record, page_id, page_dir, project_id, widget):
    warnings = []
    result = dict(pageId=page_id, metadataPath=record_path.relative_to(snapshot.root).as_posix(),
                  changedSinceSync=None, sourceChangedSinceSync=None, savedOverridePaths=[],
                  savedOverrideCount=None, savedOverridePathsTruncated=False, warnings=warnings)
    if widget is not None:
        result["widgetStatus"] = "review"
    if not project_id or record.get("projectId") != project_id:
        warnings.append("project_mismatch")
    if (not _INSTANCE_ID.fullmatch(page_id) or record.get("pageId") != page_id
            or record_path.name != page_id.casefold() + ".json"):
        warnings.append("instance_metadata_mismatch")
    source_id = record.get("template")
    if not isinstance(source_id, str) or not source_id or _key(source_id) == _key(page_id):
        warnings.append("invalid_template_reference")
    if warnings:
        result["status"] = "inconsistent"
        return result

    documents, hashes = snapshot.documents, snapshot.hashes
    source = _page(documents, page_dir, source_id, "template", warnings)
    if source or (_token(source_id) == source_id and "/" not in source_id):
        result["templatePageId"] = source_id
    if source:
        if (_sha256(record.get("version")) and isinstance(record.get("sources"), dict)
                and isinstance(record.get("labels"), dict)):
            version = _digest([hashes[source], hashes.get(source.with_suffix(".lua"), io.sha(b"")),
                               record["sources"], record["labels"]])
            result["sourceChangedSinceSync"] = version != record["version"]
        else:
            warnings.append("invalid_source_version")

    local = _page(documents, page_dir, page_id, "instance", warnings)
    last = _object(record.get("snapshot"))
    if local:
        current_lua = hashes.get(local.with_suffix(".lua"))
        if current_lua is None:
            warnings.append("instance_lua_missing")
        if not last:
            warnings.append("missing_sync_snapshot")
        elif (last.get("pagePath") != local.relative_to(page_dir).as_posix()
              or not all(_sha256(last.get(name + "Sha256")) for name in ("page", "lua"))):
            warnings.append("sync_snapshot_mismatch")
        else:
            current = (("page", hashes[local]), ("lua", current_lua))
            result["changedSinceSync"] = [name for name, digest in current if last[name + "Sha256"] != digest]

    count, paths = _overrides(record.get("overrides"), widget, warnings)
    result.update(savedOverridePaths=paths, savedOverrideCount=count,
                  savedOverridePathsTruncated=count is not None and count > len(paths))
    if warnings:
        result["status"] = "unknown" if warnings == ["missing_sync_snapshot"] else "inconsistent"
    elif result["changedSinceSync"] or result["sourceChangedSinceSync"]:
        result["status"] = "changed"
    else:
        result["status"] = "synchronized"
    if widget is not None and result["status"] == "synchronized":
        if count:
            result["widgetStatus"] = "savedOverrides"
        else:
            if not any(row.get("widgetId") == widget for _, row in _rows(documents[source], "widgets")):
                warnings.append("widget_missing_from_template")
            elif not _recorded_widget(record, widget):
                warnings.append("widget_missing_from_baseline")
            if warnings:
                result["status"] = "inconsistent"
            else:
                result["widgetStatus"] = "inherited"
    return result


def describe_inheritance(snapshot, target):
    """Return the exact page/widget/metadata relationship using only pinned files."""
    kind = target["kind"]
    if kind not in ("page", "widget", "template"):
        return None
    page_id = target["pageId"] if kind == "widget" else target["id"]
    widget = target["id"] if kind == "widget" else None
    root, _, page_dir, _ = snapshot.inventory
    project_id = snapshot.documents[snapshot.manifest].get("projectId")
    store = root / ".tn-ai/templates"
    records = [(path, _object(doc)) for path, doc in snapshot.documents.items()
               if path.parent == store and path.suffix.lower() == ".json"]
    by_instance = defaultdict(list)
    for path, record in records:
        for name in {_key(path.stem), _key(record.get("pageId"))}:
            by_instance[name].append((path, record))

    result = {}
    direct = by_instance[_key(page_id)]
    if len(direct) > 1:
        result["instance"] = _ambiguous(page_id, widget)
    elif direct:
        path, record = direct[0]
        result["instance"] = _instance(snapshot, path, record, page_id, page_dir, project_id, widget)

    if kind != "template":
        members = [(path, record) for path, record in records
                   if _key(record.get("template")) == _key(page_id) and record.get("projectId") == project_id]
        if members:
            warnings = []
            _page(snapshot.documents, page_dir, page_id, "template", warnings)
            valid = [(path, record) for path, record in members if record.get("template") == page_id
                     and isinstance(record.get("pageId"), str) and _INSTANCE_ID.fullmatch(record["pageId"])
                     and path.name == record["pageId"].casefold() + ".json"
                     and _key(record["pageId"]) != _key(page_id)]
            if len(valid) != len(members):
                warnings.append("template_metadata_mismatch")
            if valid and any(record.get(field) != valid[0][1].get(field)
                             for _, record in valid for field in ("sources", "labels")):
                warnings.append("template_mappings_differ")
            sample = []
            for path, record in valid[:_INSTANCE_SAMPLE]:
                member_id = record["pageId"]
                item = (_instance(snapshot, path, record, member_id, page_dir, project_id, None)
                        if len(by_instance[_key(member_id)]) == 1 else _ambiguous(member_id, None))
                sample.append({key: item[key] for key in ("pageId", "status", "changedSinceSync",
                                                         "sourceChangedSinceSync", "savedOverrideCount", "warnings")})
            result["template"] = dict(pageId=page_id, instanceCount=len(valid), instances=sample,
                                      warnings=warnings)

    if not result:
        return None
    result["scope"] = "templateAndInstance" if len(result) == 2 else next(iter(result))
    return result
