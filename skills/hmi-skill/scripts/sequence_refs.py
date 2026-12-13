"""Resolve a generated control only within its producing step and page."""
import hmi_tasks as io


def _widget(target, prior):
    if (set(target) != {"kind", "pageId", "fromStep", "tempRef"} or target["kind"] != "widget"
            or not all(isinstance(v, str) and v.strip() for v in target.values())):
        raise io.TaskError("invalid_sequence_ref", "Specify the producing step, page and temporary widget name")
    source = prior.get(target["fromStep"])
    if source is None:
        raise io.TaskError("unknown_sequence_step", "Use an earlier step")
    page, name = target["pageId"], target["tempRef"]
    producers = {op["id"] for op in source["operations"]
                 if op.get("op") in ("addWidget", "copyWidgets", "createPage")
                 and op.get("target") == {"kind": "page", "id": page}}
    matches = [task["tempRefMap"][name] for task in source["tasks"]
               if producers.intersection(task.get("operationIds", ())) and name in task.get("tempRefMap", {})]
    if len(matches) != 1 or not isinstance(matches[0], str) or not matches[0]:
        raise io.TaskError("unresolved_sequence_ref", "Check page ownership and generated widget identity")
    return dict(kind="widget", pageId=page, id=matches[0])


def resolve(operations, prior):
    """Do not substitute arbitrary strings, script bodies or user-entered text."""
    resolved = []
    for op in operations:
        target = op.get("target")
        if isinstance(target, dict) and "fromStep" in target:
            if op.get("op") != "bindRead":
                raise io.TaskError("unsupported_sequence_ref", "Use generated targets only for read bindings")
            op = dict(op, target=_widget(target, prior))
        resolved.append(op)
    return resolved
