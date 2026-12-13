"""Select ready workers and identify affected tasks from a workflow failure."""

from copy import deepcopy

import workflow_plan


_CONTEXT_FIELDS = ("intent", "status", "steps", "questions", "suggestedMapping")
_ENTITY_FIELDS = ("kind", "id", "pageId", "deviceId")
_CANDIDATE_FIELDS = (*_ENTITY_FIELDS, "name", "path", "pathComponents")
_REFERENCE_FIELDS = ("path", "pathComponents", "relation", "line", "review", "resolution")


def _fields(data, keys):
    return {key: deepcopy(data[key]) for key in keys if key in data}


def _context(data):
    result = _fields(data, _CONTEXT_FIELDS)
    candidates = [_fields(item, _CANDIDATE_FIELDS) for item in data.get("candidates", [])]
    references = [
        dict(_fields(item, _REFERENCE_FIELDS),
             **{role: _fields(item[role], _ENTITY_FIELDS) for role in ("source", "target") if role in item})
        for item in data.get("references", [])
    ]
    if "candidates" in data:
        result["candidates"] = candidates
    if "references" in data:
        result["references"] = references
    if "sourceHashes" in data:
        paths = {item["path"] for item in candidates + references if "path" in item}
        result["sourceHashes"] = _fields(data["sourceHashes"], sorted(paths))
    return result


def _ordered(tasks):
    layers = workflow_plan.levels(tasks)
    by_id = {task["id"]: task for task in tasks}
    return [by_id[name] for layer in layers for name in layer]


def batches(tasks, pending, unresolved, *, limit=8):
    """Return a bounded batch and the remaining ready, blocked and unresolved work."""
    if type(limit) is not int or limit < 1:
        raise ValueError("Use a positive workflow batch limit")

    pending, unresolved = set(pending), set(unresolved)
    complete, ready, waiting, questions = set(), [], [], []
    for task in _ordered(tasks):
        name = task["id"]
        unblocked = complete.issuperset(task.get("dependsOn", []))
        if name in unresolved:
            questions.append(dict(id=name, questions=deepcopy(task["context"].get("questions", []))))
        elif name in pending:
            if unblocked:
                ready.append(task)
            else:
                waiting.append(name)
        elif unblocked:
            complete.add(name)

    dispatch = [
        dict(_fields(task, ("id", "request", "acceptance")), dependsOn=list(task.get("dependsOn", [])),
             resultFile=task["id"] + ".task.json", context=_context(task["context"]))
        for task in ready[:limit]
    ]
    return dict(dispatch=dispatch, remaining=len(ready) - len(dispatch), waiting=waiting, questions=questions)


def repair_tasks(tasks, failure):
    """Return the identified failures and all downstream tasks in dependency order."""
    if (not isinstance(failure, dict) or failure.get("success") is True
            or failure.get("truncated") or failure.get("failuresTruncated")):
        return []
    rows = failure.get("failures", [])
    ids = failure.get("taskIds", [])
    if not isinstance(rows, list) or not isinstance(ids, list):
        return []
    if "failed" in failure and (type(failure["failed"]) is not int or failure["failed"] != len(rows)):
        return []

    identified = [*ids, *(row.get("taskId") if isinstance(row, dict) else None for row in rows)]
    if "taskId" in failure:
        identified.append(failure["taskId"])
    if not identified or any(not isinstance(name, str) for name in identified):
        return []

    ordered = _ordered(tasks)
    affected = set(identified)
    if affected.difference(task["id"] for task in ordered):
        return []

    retry = []
    for task in ordered:
        name = task["id"]
        if name in affected or affected.intersection(task.get("dependsOn", [])):
            affected.add(name)
            retry.append(name)
    return retry
