"""Resolve an object workflow's shared-page plan from a pinned snapshot."""

from copy import deepcopy
import re

from file_round import _valid_page_id
import hmi_tasks as io
from json_delta import _typed_equal
from project_references import _key
import template_sync
from workflow_checks import _keys
from workflow_plan import _valid_id


def _point_map(value):
    if not isinstance(value, dict) or any(
        not isinstance(name, str) or not name or name != name.strip() or "." in name
        or name == "displayName" or not (type(point_id) is int or (
            isinstance(point_id, str) and point_id and point_id == point_id.strip()))
        for name, point_id in value.items()
    ):
        raise io.TaskError("invalid_operation", "Use literal purposes and string or integer point IDs")
    return value


def _label_map(value):
    if not isinstance(value, dict) or any(
        not isinstance(cid, str) or not cid or cid != cid.strip() or not isinstance(pattern, str)
        for cid, pattern in value.items()
    ):
        raise io.TaskError("invalid_operation", "Use a text pattern for each exact label ID")
    return value


def _restore(value):
    if (not isinstance(value, list) or any(
        not isinstance(path, list) or not path or path[0] not in ("page", "lua")
        or any(not isinstance(key, str) for key in path) for path in value
    ) or len({tuple(path) for path in value}) != len(value)):
        raise io.TaskError("invalid_operation", "Use distinct restore paths containing literal keys")
    return value


def _inventory(snapshot):
    directory = snapshot.inventory[2]
    store = snapshot.root / ".tn-ai/templates"
    pages, scripts, records = {}, set(), {}
    for path, document in snapshot.documents.items():
        key, suffix = _key(path.stem), path.suffix.lower()
        if suffix == ".tui" and path.is_relative_to(directory):
            if key in pages:
                raise io.TaskError("invalid_operation_target", "Ambiguous native page IDs")
            pages[key] = path
        elif suffix == ".lua" and path.parent == directory:
            scripts.add(key)
        elif suffix == ".json" and path.parent == store:
            if (key in records or not isinstance(document, dict) or not isinstance(document.get("pageId"), str)
                    or path.name != document["pageId"].casefold() + ".json"):
                raise io.TaskError("invalid_template_mapping", "Invalid template metadata in snapshot")
            records[key] = (path, document)
    return pages, scripts, records


def _instance(spec, snapshot, inventory, plan, used_ids):
    if not _keys(spec, {"pageId"}, {"displayName", "create", "adopt", "points", "restore"}):
        raise io.TaskError("invalid_operation", "Use native instance fields with an exact pageId")
    page_id = spec["pageId"]
    if (not _valid_page_id(page_id) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", page_id)
            or _key(page_id) in used_ids):
        raise io.TaskError("invalid_operation_target", "Invalid or repeated instance ID or template source")
    key = _key(page_id)
    used_ids.add(key)
    if (any(type(spec[flag]) is not bool for flag in ("create", "adopt") if flag in spec)
            or (spec.get("create") and spec.get("adopt"))):
        raise io.TaskError("invalid_operation", "Use consistent boolean instance flags")

    pages, scripts, records = inventory
    existing = pages.get(key)
    registered = records.get(key)
    state = {}
    if registered:
        _, state = registered
        if (state["pageId"] != page_id or state.get("projectId") != plan["projectId"]
                or state.get("template") != plan["template"]):
            raise io.TaskError("invalid_template_mapping", "Instance belongs to another template or project")
        if not {"displayName", "points"} <= spec.keys() | state.keys():
            raise io.TaskError("invalid_template_mapping", "Incomplete saved instance metadata")
    if existing:
        if existing.stem != page_id or snapshot.documents[existing].get("ui_code") != page_id:
            raise io.TaskError("invalid_operation_target", "Use the exact native page ID and filename")
        if not registered and spec.get("adopt") is not True:
            raise io.TaskError("invalid_operation_target", "Existing page requires explicit adopt")
    elif registered or key in scripts or spec.get("create") is not True:
        raise io.TaskError("invalid_operation_target", "New instance requires create and an unused page and paired Lua")

    display = spec.get("displayName", state.get("displayName", page_id))
    if not isinstance(display, str) or not display.strip() or "\0" in display:
        raise io.TaskError("invalid_operation", "Use a nonempty instance displayName")
    result = dict(spec, displayName=display, points=_point_map(spec.get("points", state.get("points", {}))))
    if "restore" in result and _restore(result["restore"]) and not existing:
        raise io.TaskError("invalid_operation_target", "Restore requires an existing instance page")
    return result


def _apply_overrides(value, instances, pages):
    if not isinstance(value, list) or len(value) > len(instances):
        raise io.TaskError("invalid_operation", "Use one optional restore entry per selected instance")
    by_id = {spec["pageId"]: spec for spec in instances}
    for row in value:
        if not _keys(row, {"pageId", "restore"}) or not isinstance(row["pageId"], str):
            raise io.TaskError("invalid_operation", "Expected a pageId and restore paths")
        spec = by_id.get(row["pageId"])
        if not spec or _key(row["pageId"]) not in pages:
            raise io.TaskError("invalid_operation_target", "Restore must target an existing selected instance")
        if "restore" in spec:
            raise io.TaskError("invalid_operation", "Specify each instance's restore paths only once")
        spec["restore"] = _restore(row["restore"])


def _shared_field(operation, records, field):
    if field in operation:
        return operation[field]
    if not records:
        return {}
    state = records[0][1]
    if field not in state or any(field not in other or not _typed_equal(other[field], state[field])
                                 for _, other in records):
        raise io.TaskError("invalid_template_mapping", "Instances have different mappings. Supply explicit sources or labels")
    return state[field]


def build_plan(snapshot, catalog, operation) -> dict:
    """Build a complete native plan without reading any files after capture."""
    if (not _keys(operation, {"id", "op", "target"}, {"sources", "labels", "instances", "edits", "overrides"})
            or operation["op"] != "template.sync" or not _valid_id(operation["id"])):
        raise io.TaskError("invalid_operation", "Expected a template.sync operation and native plan fields")
    target = operation["target"]
    if not isinstance(target, dict) or target.get("kind") != "page":
        raise io.TaskError("invalid_operation_target", "Template source must be one exact page target")
    match = catalog.resolve(target)
    name = match["target"]["id"]
    inventory = _inventory(snapshot)
    pages, _, records = inventory
    master = pages.get(_key(name))
    if not master or master.stem != name or master != snapshot.root / match["path"] or _key(name) in records:
        raise io.TaskError("invalid_operation_target", "Template source must be a native page that is not an instance")

    project_id = snapshot.documents[snapshot.manifest].get("projectId")
    project_key = snapshot.entry["projectKey"]
    if not isinstance(project_id, str) or not project_id.strip():
        raise io.TaskError("invalid_manifest", "Template sync requires a project ID")
    family = sorted((path, state) for path, state in records.values()
                    if state.get("projectId") == project_id and _key(state.get("template")) == _key(name))
    if any(state.get("template") != name for _, state in family):
        raise io.TaskError("invalid_template_mapping", "Saved metadata does not use the exact template page ID")
    if "instances" in operation:
        sources = _point_map(_shared_field(operation, family, "sources"))
        labels = _label_map(_shared_field(operation, family, "labels"))
        submitted = operation["instances"]
    else:
        try:
            saved = template_sync._plan_from_states(family, name, project_id, project_key)
        except ValueError as error:
            raise io.TaskError("invalid_template_mapping", str(error)) from None
        except KeyError:
            raise io.TaskError("invalid_template_mapping", "Incomplete saved instance metadata") from None
        sources, labels = _point_map(saved["sources"]), _label_map(saved["labels"])
        if (("sources" in operation and not _typed_equal(_point_map(operation["sources"]), sources))
                or ("labels" in operation and not _typed_equal(_label_map(operation["labels"]), labels))):
            raise io.TaskError("invalid_template_mapping", "Changing saved mappings requires an explicit instance plan")
        submitted = saved["instances"]
    if not isinstance(submitted, list) or not 1 <= len(submitted) <= 64:
        raise io.TaskError("invalid_operation", "Specify 1..64 instances")

    plan = dict(projectId=project_id, projectKey=project_key, template=name, sources=sources, labels=labels)
    used_ids = {_key(name)}
    used_ids.update(_key(state.get("template")) for _, state in records.values()
                    if state.get("projectId") == project_id)
    plan["instances"] = [_instance(spec, snapshot, inventory, plan, used_ids) for spec in submitted]
    _apply_overrides(operation.get("overrides", []), plan["instances"], pages)
    return deepcopy(plan)
