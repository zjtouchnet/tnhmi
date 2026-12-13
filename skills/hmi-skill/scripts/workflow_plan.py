"""Prepare independent work items from one saved-project index."""
from collections import Counter
from pathlib import Path
import re
from types import SimpleNamespace

import hmi_tasks as io
import project_index
from project_focus import Graph, _identity
from project_intent import analyze


_TASK_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
_RESERVED_ID = re.compile(r"workflow|con|prn|aux|nul|(?:com|lpt)[1-9]")
_MAX_TASKS = 64
_MAX_REQUEST = 2048
_MAX_CANDIDATES = 6
_MAX_REFERENCES = 12
_ENTITY_KEYS = ("kind", "id", "pageId", "deviceId")


def _valid_id(value):
    return isinstance(value, str) and _TASK_ID.fullmatch(value) is not None and not _RESERVED_ID.fullmatch(value)


def levels(tasks: list[dict]) -> list[list[str]]:
    """Return dependency layers, keeping original order within each layer."""
    error = "Invalid workflow tasks or dependencies"
    if not isinstance(tasks, list) or not 1 <= len(tasks) <= _MAX_TASKS:
        raise ValueError(error)
    remaining = {}
    for task in tasks:
        if not isinstance(task, dict) or not _valid_id(task.get("id")) or task["id"] in remaining:
            raise ValueError(error)
        dependencies = task.get("dependsOn", [])
        if (not isinstance(dependencies, list) or len(dependencies) >= _MAX_TASKS or
                any(not _valid_id(value) for value in dependencies) or len(set(dependencies)) != len(dependencies)):
            raise ValueError(error)
        remaining[task["id"]] = set(dependencies)
    if any(dependencies - remaining.keys() for dependencies in remaining.values()):
        raise ValueError(error)

    completed, result = set(), []
    while remaining:
        layer = [key for key, dependencies in remaining.items() if dependencies <= completed]
        if not layer:
            raise ValueError(error)
        result.append(layer)
        completed.update(layer)
        for key in layer:
            del remaining[key]
    return result


def _location(item, fields):
    result = {key: item[key] for key in fields if key in item}
    if "pathComponents" in item:
        result["pathComponents"] = list(item["pathComponents"])
    return result


def _context(request, graph, files, point_ids):
    plan = analyze(request, graph.nodes, limit=_MAX_CANDIDATES + 1)
    matches = plan.pop("matches")
    mapping = plan.pop("suggestedMapping", None)
    if plan["status"] == "matched" and any(len(graph.lookup[_identity(node)]) != 1 for node in matches):
        plan["status"] = "ambiguous"
        plan["questions"].append("存在重复标识，请先核对对象所属页面、设备和定义位置。")
    if plan["status"] == "unresolved":
        plan["questions"].append("如需新建对象，请明确其 ID、归属、配置及预期结果。")
    if plan["status"] == "matched" and mapping:
        old, new = next(iter(mapping.items()))
        if old.casefold() != new.casefold() and point_ids[old.casefold()] == point_ids[new.casefold()] == 1:
            plan["suggestedMapping"] = mapping
            plan["steps"].append("使用同一工程版本运行 relink 预检，核对兼容性和引用范围。")
        else:
            plan["status"] = "ambiguous"
            plan["questions"].append("请核对工程内忽略大小写后重复的点位 ID。")

    candidates = [_location(item, (*_ENTITY_KEYS, "name", "path")) for item in matches[:_MAX_CANDIDATES]]
    edges = graph.nearby(matches[:_MAX_CANDIDATES], 1) if plan["status"] == "matched" else []
    references = []
    for edge in edges[:_MAX_REFERENCES]:
        location = _location(edge, ("path", "relation", "line", "review", "resolution"))
        location.update({role: {key: edge[role][key] for key in _ENTITY_KEYS if key in edge[role]}
                         for role in ("source", "target")})
        references.append(location)
    if len(matches) > _MAX_CANDIDATES or len(edges) > _MAX_REFERENCES:
        plan["steps"].append("当前仅显示部分候选或引用，请按工程版本及对象 ID 补查所需范围。")
    plan["steps"].append("核对本任务负责的写入位置，填写 files 和 checks。共用文件时先协调修改范围。")
    paths = {item["path"] for item in candidates + references}
    return dict(plan, candidates=candidates, references=references,
                sourceHashes={path: files[path]["sha256"] for path in sorted(paths)})


def prepare(project: Path, requests: list[dict]) -> dict:
    """Build an editable worklist with bounded read-only context per request."""
    levels(requests)
    for task in requests:
        request = task.get("request")
        if not isinstance(request, str) or not request.strip() or len(request) > _MAX_REQUEST:
            raise ValueError("Use a nonempty workflow request of at most 2048 characters")

    revision, files, _ = project_index.read(SimpleNamespace(command="workflow", project=project, cache_dir=None,
                                                            revision=None))
    graph = Graph(files)
    manifest = next(path for path, facts in files.items() if facts["kind"] == "manifest")
    manifest_path = io.regular(project / manifest if project.is_dir() else project)
    # Use the manifest's exact projectId. The fact extractor normalizes ID text.
    raw = manifest_path.read_bytes()
    if io.sha(raw) != files[manifest]["sha256"]:
        raise ValueError("Project changed during planning. Refresh the saved project.")
    project_id = io.strict_json(raw).get("projectId")
    if not isinstance(project_id, str) or not project_id.strip():
        raise ValueError("Project ID is required for a workflow plan")

    point_ids = Counter(node["id"].casefold() for node in graph.nodes if node["kind"] == "point")
    tasks = [dict(id=task["id"], request=task["request"], dependsOn=list(task.get("dependsOn", [])),
                  files=[], checks=[], context=_context(task["request"], graph, files, point_ids)) for task in requests]
    return dict(schemaVersion=1, projectId=project_id, projectKey=io.project_key(manifest_path),
                revision=revision, tasks=tasks)
