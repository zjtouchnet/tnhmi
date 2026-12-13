"""Validate and arrange serial rounds of native object operations without project I/O."""

from copy import deepcopy
import re

import hmi_tasks as io
from json_delta import _is_scalar
from object_catalog import _KINDS, _SCOPES
from object_device import _FIELDS as _DEVICE_FIELDS
from object_structure import STRUCTURE_OPS, _lua_edits, _shape
from project_changes import _mapping
from widget_round import resolve_text
from workflow_checks import MAX_CHECKS
import workflow_plan


_MAX_STEPS = 16
_MAX_ROUND = 64
_MAX_OPERATIONS = 256
_TEMP_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_EXCLUSIVE = {"device", "relink", "template"}
_SHAPES = {
    "bindRead": ({"target", "point"}, set()),
    "points.relink": ({"target", "replacement"}, set()),
    "template.sync": ({"target"}, {"sources", "labels", "instances", "edits", "overrides"}),
}


def _fail(code, message, step=None, task=None):
    details = {}
    if workflow_plan._valid_id(step):
        details["stepId"] = step
    if workflow_plan._valid_id(task):
        details["taskId"] = task
    raise io.TaskError(code, message, **details)


def _dependencies(row, step, task=None):
    values = row.get("dependsOn", [])
    if (not isinstance(values, list) or len(values) >= _MAX_ROUND
            or any(not workflow_plan._valid_id(value) for value in values)
            or len(set(values)) != len(values) or (task or step) in values):
        _fail("invalid_sequence_dependencies", "Use distinct prerequisite IDs other than the current ID", step, task)
    return values


def _target(target, expect=None):
    kind = target.get("kind") if isinstance(target, dict) else None
    if not isinstance(kind, str) or kind not in _KINDS or (expect and kind != expect):
        raise io.TaskError("invalid_target", "Use a supported object kind and exact ID")
    expected = {"kind", "id"}
    if kind in _SCOPES:
        expected.add(_SCOPES[kind][0])
    if target.keys() != expected or any(not isinstance(value, str) or not value.strip()
                                        or "{{cid:" in value for value in target.values()):
        raise io.TaskError("invalid_target", "Use literal IDs and the exact required owner fields")


def _scalar(fields):
    if (not isinstance(fields, dict) or not 1 <= len(fields) <= MAX_CHECKS
            or any(not isinstance(name, str) or not name or not _is_scalar(value) for name, value in fields.items())):
        raise io.TaskError("invalid_operation", "Expected a bounded nonempty set of scalar properties")


def _binding_target(target, *, shorthand):
    if isinstance(target, dict) and {"fromStep", "tempRef"} & target.keys():
        if (shorthand or target.keys() != {"kind", "pageId", "fromStep", "tempRef"}
                or not workflow_plan._valid_id(target["fromStep"])
                or not isinstance(target["tempRef"], str) or not _TEMP_NAME.fullmatch(target["tempRef"])):
            raise io.TaskError("invalid_temporary_reference", "Use an explicit earlier step, page and temporary widget name")
        _target(dict(kind=target["kind"], pageId=target["pageId"], id=target["tempRef"]), "widget")
    else:
        _target(target, "widget")


def _operation(row, step, *, shorthand):
    if not isinstance(row, dict) or not workflow_plan._valid_id(row.get("id")):
        _fail("invalid_sequence_operation", "Each operation needs a valid task ID", step)
    task = row["id"]
    _dependencies(row, step, task)
    try:
        if "op" not in row:
            if not {"id", "target", "set"} <= row.keys() <= {"id", "target", "set", "dependsOn"}:
                raise io.TaskError("invalid_operation", "Use id, target and set with optional dependencies")
            _target(row["target"])
            _scalar(row["set"])
            return "scalar"
        op = row["op"]
        if not isinstance(op, str):
            raise io.TaskError("invalid_operation", "Expected a supported operation name")
        if op in _DEVICE_FIELDS:
            if row.keys() - (_DEVICE_FIELDS[op] | {"id", "op", "dependsOn"}):
                raise io.TaskError("invalid_operation", "Unexpected field in device or point operation")
            return "device"
        if op in STRUCTURE_OPS:
            _shape(row)
            _target(row["target"], "widget" if op == "removeWidget" else "page")
            if op == "copyWidgets":
                sources = row["sources"]
                if not isinstance(sources, list) or not sources or any(
                    not isinstance(source, dict) or source.keys() != {"target", "tempRef"} for source in sources
                ):
                    raise io.TaskError("invalid_operation", "Use exact copy source selectors and temporary names")
                for source in sources:
                    _target(source["target"], "widget")
                if len({source["target"]["pageId"] for source in sources}) != 1:
                    raise io.TaskError("invalid_operation", "Use copy sources from a single page")
            return "structure"
        if op not in _SHAPES:
            raise io.TaskError("invalid_operation", "Expected a supported operation name")
        required, optional = _SHAPES[op]
        required = required | {"id", "op"}
        after = {"dependsOn"} if shorthand or op != "template.sync" else set()
        if not required <= row.keys() <= required | optional | after:
            raise io.TaskError("invalid_operation", "Use only the operation's supported fields")
        if op == "bindRead":
            _binding_target(row["target"], shorthand=shorthand)
            _target(row["point"], "point")
            return "binding"
        if op == "points.relink":
            _target(row["target"], "point")
            _target(row["replacement"], "point")
            return "relink"
        _target(row["target"], "page")
        edits = row.get("edits", [])
        if not isinstance(edits, list) or len(edits) > _MAX_ROUND:
            raise io.TaskError("invalid_operation", "Use a bounded list of shared scalar edits")
        for edit in edits:
            if not isinstance(edit, dict) or edit.keys() != {"target", "set"}:
                raise io.TaskError("invalid_operation", "Use a scoped target and set for shared edits")
            _target(edit["target"])
            _scalar(edit["set"])
        return "template"
    except io.TaskError as error:
        _fail(error.code, str(error), step, task)


def _serial_steps(steps):
    pending = {}
    for row in steps:
        if not isinstance(row, dict) or not {"id", "operations"} <= row.keys() <= {"id", "operations", "dependsOn"}:
            _fail("invalid_sequence_step", "Use id and operations with optional step dependencies",
                  row.get("id") if isinstance(row, dict) else None)
        step = row["id"]
        if not workflow_plan._valid_id(step) or step in pending:
            _fail("invalid_sequence_step_id", "Use distinct valid step IDs", step)
        pending[step] = set(_dependencies(row, step))
    for step, dependencies in pending.items():
        if dependencies - pending.keys():
            _fail("invalid_sequence_dependencies", "A step prerequisite is missing", step)

    by_id = {row["id"]: row for row in steps}
    done = set()
    while pending:
        step = next((key for key, after in pending.items() if after <= done), None)
        if step is None:
            _fail("invalid_sequence_dependencies", "The step prerequisites contain a cycle", next(iter(pending)))
        yield by_id[step]
        del pending[step]
        done.add(step)


def _page_scope(row):
    target = row.get("target", {})
    if target.get("kind") == "widget":
        return target["pageId"].casefold()
    if target.get("kind") == "page":
        return target["id"].casefold()
    return None


def _same_round(rows, families, row, family):
    for earlier in rows:
        prior = families[earlier["id"]]
        if family != prior and (family in _EXCLUSIVE or prior in _EXCLUSIVE):
            return False
        if family == prior == "template":
            return False
        page, prior_page = _page_scope(row), _page_scope(earlier)
        if page is None or prior_page is None:
            continue
        if family == prior == "structure":
            if page == prior_page and "createPage" in (row["op"], earlier["op"]):
                return False
        elif page == prior_page and family != prior:
            return False
        for copy, source_page in ((row, prior_page), (earlier, page)):
            if copy.get("op") == "copyWidgets" and _page_scope(copy) != source_page and any(
                source["target"]["pageId"].casefold() == source_page for source in copy["sources"]
            ):
                return False
    return True


def _temp_names(row):
    op = row["op"]
    if op == "copyWidgets":
        return [item["tempRef"] for item in row["sources"]]
    widgets = row.get("widgets", [])
    if not isinstance(widgets, list) or any(not isinstance(item, dict) for item in widgets):
        raise io.TaskError("invalid_operation", "Use a list of native widget objects")
    return [item["tempRef"] for item in widgets if "tempRef" in item]


def _temps(step, structural):
    names = {}
    for row in structural:
        group = names.setdefault(_page_scope(row), {})
        try:
            for name in _temp_names(row):
                if not isinstance(name, str) or not _TEMP_NAME.fullmatch(name) or name in group:
                    raise io.TaskError("invalid_temporary_reference", "Temporary widget names must be unique on the page in this step")
                group[name] = name
        except io.TaskError as error:
            _fail(error.code, str(error), step, row["id"])
    for row in structural:
        try:
            if row["op"] == "createPage":
                lua = row.get("lua", "")
                if not isinstance(lua, str):
                    raise io.TaskError("invalid_operation", "New page Lua must be plain text")
                texts = [lua]
            else:
                texts = [edit["newText"] for edit in _lua_edits(row)]
            for value in texts:
                resolve_text(value, names[_page_scope(row)])
        except io.TaskError as error:
            _fail(error.code, str(error), step, row["id"])
        except ValueError:
            _fail("invalid_temporary_reference", "Lua temporary references must resolve on the same page and step", step, row["id"])


def _native_groups(rows, families, waves, step):
    by_id = {row["id"]: row for row in rows}
    groups, owners = {}, {}
    for layer in waves:
        for task in layer:
            family = families[task]
            key = (family, _page_scope(by_id[task])) if family == "structure" else (
                (family, None) if family == "device" else (family, task))
            group = groups.setdefault(key, [])
            group.append(task)
            owners[task] = group[0]
    tasks = [dict(id=group[0], dependsOn=list(dict.fromkeys(
        owners[dependency] for task in group for dependency in by_id[task].get("dependsOn", [])
        if owners[dependency] != group[0]
    ))) for group in groups.values()]
    try:
        workflow_plan.levels(tasks)
    except ValueError:
        _fail("sequence_group_dependency_cycle", "Separate interleaved page groups or revise their prerequisites", step)


def _relinks(rows, steps):
    mapping = {}
    for row in rows:
        task = row["id"]
        source, replacement = row["target"]["id"], row["replacement"]["id"]
        if source in mapping:
            _fail("invalid_point_mapping", "A source point can have only one replacement", steps[task], task)
        mapping[source] = replacement
        try:
            _mapping(mapping)
        except ValueError as error:
            _fail("invalid_point_mapping", str(error), steps[task], task)


def _check_round(step_id, rows, families):
    previous = []
    for row in rows:
        task = row["id"]
        if any(dependency not in families for dependency in row.get("dependsOn", [])):
            _fail("invalid_sequence_dependencies", "Operation prerequisites must be in this step", step_id, task)
        if not _same_round(previous, families, row, families[task]):
            _fail("incompatible_sequence_operations", "Put incompatible object operations in separate steps", step_id, task)
        previous.append(row)
    try:
        waves = workflow_plan.levels(rows)
    except ValueError:
        _fail("invalid_sequence_dependencies", "The operation prerequisites contain a cycle", step_id)
    _native_groups(rows, families, waves, step_id)
    _temps(step_id, [row for row in rows if families[row["id"]] == "structure"])


def _auto_steps(rows):
    steps, families, placed = [], {}, {}
    last_family = None
    for row in rows:
        step = steps[-1] if steps else None
        step_id = step["id"] if step else "step-01"
        family = _operation(row, step_id, shorthand=True)
        task = row["id"]
        if task in families:
            _fail("duplicate_sequence_operation", "Use unique operation IDs across the sequence", step_id, task)
        if (step is None or family != last_family or len(step["operations"]) == _MAX_ROUND
                or not _same_round(step["operations"], families, row, family)):
            step_id = f"step-{len(steps) + 1:02}"
            if len(steps) == _MAX_STEPS:
                _fail("sequence_step_limit", "Use at most 16 steps", step_id, task)
            step = dict(id=step_id, operations=[])
            steps.append(step)
        step["operations"].append(row)
        families[task], placed[task] = family, step_id
        last_family = family

    relinks = []
    for step in steps:
        step_id = step["id"]
        for row in step["operations"]:
            task = row["id"]
            after = row.get("dependsOn", [])
            if any(dep not in placed or placed[dep] > step_id for dep in after):
                _fail("invalid_sequence_dependencies", "A prerequisite is missing or belongs to a later step", step_id, task)
            local = [dep for dep in after if placed[dep] == step_id]
            if local:
                row["dependsOn"] = local
            else:
                row.pop("dependsOn", None)
            if families[task] == "relink":
                relinks.append(row)
    if len({placed[row["id"]] for row in relinks}) > 1:
        _relinks(relinks, placed)
    return steps


def parse(data) -> list[dict]:
    """Return a detached, ordered list of step IDs and native operation lists."""
    if not isinstance(data, dict) or data.keys() not in ({"revision", "steps"}, {"revision", "operations"}):
        _fail("invalid_sequence", "Use revision and exactly one of steps or operations")
    if not isinstance(data["revision"], str) or not data["revision"].strip():
        _fail("invalid_sequence_revision", "A nonempty project revision is required")
    if "operations" in data:
        rows = data["operations"]
        if not isinstance(rows, list) or not 1 <= len(rows) <= _MAX_OPERATIONS:
            _fail("sequence_operation_limit", "Use 1 to 256 operations")
        steps = _auto_steps(deepcopy(rows))
    else:
        steps = data["steps"]
        if not isinstance(steps, list) or not 1 <= len(steps) <= _MAX_STEPS:
            _fail("sequence_step_limit", "Use 1 to 16 steps")
    seen, result, completed = set(), [], set()
    total = 0
    for step in _serial_steps(steps):
        step_id, rows = step["id"], step["operations"]
        if not isinstance(rows, list) or not 1 <= len(rows) <= _MAX_ROUND:
            _fail("sequence_operation_limit", "Each step needs 1 to 64 operations", step_id)
        total += len(rows)
        if total > _MAX_OPERATIONS:
            _fail("sequence_operation_limit", "Use at most 256 operations in the sequence", step_id)
        families = {}
        for row in rows:
            family = _operation(row, step_id, shorthand=False)
            task = row["id"]
            if task in seen:
                _fail("duplicate_sequence_operation", "Use unique operation IDs across the sequence", step_id, task)
            seen.add(task)
            families[task] = family
            target = row.get("target", {})
            if family == "binding" and "fromStep" in target and target["fromStep"] not in completed:
                _fail("invalid_temporary_reference", "A widget reference must name an earlier step", step_id, task)
        _check_round(step_id, rows, families)
        completed.add(step_id)
        result.append(dict(id=step_id, operations=deepcopy(rows)))
    return result
