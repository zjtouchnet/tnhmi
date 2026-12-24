"""Compile explicit object updates into guarded workflow task fragments."""

from copy import deepcopy

import hmi_tasks as io
from json_delta import _is_scalar, _typed_equal, _validated_changes
import object_fields
import workflow_checks
import workflow_plan


def _compile_task(snapshot, catalog, operation, *, allow_satisfied=False):
    if not {"id", "target", "set"} <= operation.keys() <= {"id", "target", "set", "dependsOn"}:
        raise io.TaskError("invalid_operation", "Expected id, target and set with optional dependsOn")
    fields = operation["set"]
    if not isinstance(fields, dict) or not 1 <= len(fields) <= workflow_checks.MAX_CHECKS:
        raise io.TaskError("invalid_operation", "Expected a bounded nonempty set object")

    match = catalog.resolve(operation["target"])
    target, relative_path, base = match["target"], match["path"], match["base"]
    path = snapshot.root / relative_path
    document = snapshot.documents.get(path)
    obj = workflow_checks._lookup(document, base)
    if not isinstance(obj, dict) or path not in snapshot.hashes:
        raise io.TaskError("invalid_operation_target", "Expected an object from a captured native JSON source")

    kind = target["kind"]
    changes, checks = [], []
    for field, new in fields.items():
        if not isinstance(field, str):
            raise io.TaskError("unknown_field", "Expected a supported object field")
        parts = object_fields.validate(kind, obj, field, new, allow_unchanged=True)
        old = workflow_checks._lookup(obj, parts)
        if not _is_scalar(old) or not _is_scalar(new):
            raise io.TaskError("invalid_field_value", "Expected existing and replacement JSON scalars")
        full_path = base + parts
        if not _typed_equal(old, new):
            changes.append(dict(op="replace", pathComponents=full_path, oldValue=old, newValue=new))
        if kind == "widget":
            checks.append(dict(kind="widget", pageId=target["pageId"], widgetId=target["id"],
                               pathComponents=parts, equals=new))
        else:
            checks.append(dict(kind="json", path=relative_path, pathComponents=full_path, equals=new))

    if not changes and not allow_satisfied:
        raise io.TaskError("unchanged_operation", "The object already has all requested values")
    try:
        if changes:
            _validated_changes(document, changes)
        workflow_checks.validate([dict(id=operation["id"], checks=checks)])
    except ValueError:
        raise io.TaskError("invalid_operation", "The replacements or acceptance checks are invalid") from None

    digest = snapshot.hashes[path]
    candidate = dict(target, name=match["name"], path=relative_path, pathComponents=list(base))
    context = dict(intent="modify", status="matched", candidates=[candidate], references=[],
                   questions=[], steps=[], sourceHashes={relative_path: digest})
    return dict(id=operation["id"], request="更新已定位对象的属性", dependsOn=list(operation.get("dependsOn", [])),
                files=[dict(path=relative_path, expectedSha256=digest, changes=changes)], context=context,
                checks=checks, acceptance=deepcopy(checks))


def _generated(group, result, dependencies):
    context = result.get("context") or dict(intent="modify", status="matched", candidates=[], references=[],
                                            questions=[], steps=[], sourceHashes={
        f["path"]: f["expectedSha256"] for f in result["files"] if f["expectedSha256"]})
    context["operationIds"] = [row["id"] for row in group]
    if result.get("tempRefMap"):
        context["tempRefMap"] = result["tempRefMap"]
    return dict(id=group[0]["id"], request="应用工程对象操作", dependsOn=dependencies, context=context,
                files=result["files"], checks=result["checks"], acceptance=deepcopy(result["checks"]))


def _compile_groups(snapshot, catalog, operations, waves):
    from object_device import DEVICE_OPS, compile_devices
    from object_structure import STRUCTURE_OPS, compile_group
    from object_binding import compile_binding

    # Native groups share a single CID allocation or device plan. Collapse
    # intra-group edges only after ordering every operation by the original DAG.
    by_id = {row["id"]: row for row in operations}
    groups, owners = {}, {}
    for wave in waves:
        for name in wave:
            row = by_id[name]
            op = row.get("op")
            if "op" in row and not isinstance(op, str):
                raise io.TaskError("invalid_operation", "Expected an operation name", taskId=name)
            key = ("single", name)
            if op in DEVICE_OPS:
                key = ("device", "")
            elif op in STRUCTURE_OPS:
                target = row.get("target")
                page = "pageId" if op == "removeWidget" else "id"
                if not isinstance(target, dict) or not isinstance(target.get(page), str):
                    raise io.TaskError("invalid_operation_target", "Expected a page scope", taskId=name)
                key = ("structure", target[page].casefold())
            group = groups.setdefault(key, [])
            group.append(row)
            owners[name] = group[0]["id"]
    if ("device", "") in groups and len(groups) != 1:
        raise io.TaskError("mixed_device_round", "Save devices first and refresh the project before binding")
    tasks = []
    counts = {} if sum(op.get("op") == "bindRead" for op in operations) > 1 else None
    for (kind, _), group in groups.items():
        row = group[0]
        dependencies = list(dict.fromkeys(owners[d] for item in group for d in item.get("dependsOn", [])
                                         if owners[d] != row["id"]))
        try:
            if kind == "device":
                result = compile_devices(snapshot, catalog, group)
            elif kind == "structure":
                result = compile_group(snapshot, catalog, group)
            elif row.get("op") == "bindRead":
                result = compile_binding(snapshot, catalog, row, counts=counts)
            else:
                tasks.append(_compile_task(snapshot, catalog, dict(row, dependsOn=dependencies)))
                continue
            tasks.append(_generated(group, result, dependencies))
        except io.TaskError as error:
            task_id = error.details.get("taskId", row["id"])
            raise io.TaskError(error.code, str(error), taskId=task_id,
                               operationIndex=list(by_id).index(task_id)) from None
    try:
        workflow_plan.levels(tasks)
    except ValueError:
        raise io.TaskError("group_dependency_cycle", "Split interleaved page edits into separate rounds") from None
    return tasks


def compile_tasks(snapshot, catalog, operations) -> list[dict]:
    """Resolve targets on the snapshot and derive baseline edits and independent assertions."""
    try:
        waves = workflow_plan.levels(operations)
    except ValueError:
        raise io.TaskError("invalid_operations", "Invalid object operations or dependencies") from None

    if any(row.get("op") == "points.relink" for row in operations):
        if not all(row.get("op") == "points.relink" for row in operations):
            raise io.TaskError("mixed_relink", "Keep project-wide relinking in its own workflow")
        from object_relink import compile_relink
        tasks = compile_relink(snapshot, catalog, operations)
    elif any(row.get("op") == "template.sync" for row in operations):
        if len(operations) != 1:
            raise io.TaskError("mixed_template_round", "Submit one shared page and its instances together")
        from template_round import prepare
        tasks = [prepare(snapshot, catalog, operations[0])]
    elif any("op" in row for row in operations):
        tasks = _compile_groups(snapshot, catalog, operations, waves)
    else:
        tasks = []
        for index, operation in enumerate(operations):
            try:
                tasks.append(_compile_task(snapshot, catalog, operation))
            except io.TaskError as error:
                raise io.TaskError(error.code, str(error), operationIndex=index, taskId=operation["id"]) from None
    try:
        workflow_checks.validate(tasks)
    except ValueError:
        raise io.TaskError("invalid_operations", "Too many object operation acceptance checks") from None
    return tasks
