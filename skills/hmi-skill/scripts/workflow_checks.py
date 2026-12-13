"""Evaluate bounded offline assertions against a captured project view."""

from collections import Counter, defaultdict
import math
from pathlib import Path
import re

import hmi_tasks as io
from project_facts import _token
from project_focus import Graph, _identity
import project_index
from project_integrity import _device
from project_lua_links import _tokens_and_groups
from project_references import _key
import sequence_cache


MAX_CHECKS = 512
MAX_FILES = 4096
MAX_GRAPH_BYTES = 64 * 1024 * 1024
MAX_LUA_BYTES = 1024 * 1024
REF_KINDS = {"project", "page", "widget", "device", "point", "history", "alarm",
             "pid", "recipe", "template", "simulation"}
RELATIONS = {"read", "write", "navigate", "uses", "invokes", "simulates"}
INVALID_PATH_CHAR = re.compile(r'[\x00-\x1f\x7f\\:*?"<>|]')
RESERVED_PATH = re.compile(r"(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]|CONIN\$|CONOUT\$) *(?:\.|$)", re.I)
MISSING = object()


def _keys(row, required, optional=()):
    return (isinstance(row, dict) and set(required) <= row.keys()
            and row.keys() <= set(required).union(optional))


def _identifier(value):
    return isinstance(value, str) and 0 < len(value) <= 128 and _token(value) == value


def _path_parts(name):
    if not isinstance(name, str) or len(name) > 1024 or INVALID_PATH_CHAR.search(name):
        raise ValueError("Invalid project-relative check path")
    parts = name.split("/")
    if any(not part or part.endswith((".", " ")) or RESERVED_PATH.match(part) for part in parts):
        raise ValueError("Invalid project-relative check path")
    return parts


def _components(parts):
    return (isinstance(parts, list) and len(parts) <= 32
            and all((type(part) is str and len(part) <= 1024)
                    or (type(part) is int and 0 <= part <= io.MAX_BYTES) for part in parts))


def _expected_size(value, budget=32768, depth=0):
    kind = type(value)
    if budget < 1 or depth > 32:
        raise ValueError("Acceptance value exceeds the size or depth limit")
    if kind is dict:
        if len(value) > budget:
            raise ValueError("Acceptance value exceeds the size limit")
        for key, child in value.items():
            if type(key) is not str:
                raise ValueError("Expected JSON object keys")
            budget = _expected_size(key, budget - 1, depth + 1)
            budget = _expected_size(child, budget, depth + 1)
        return budget
    if kind is list:
        for child in value:
            budget = _expected_size(child, budget - 1, depth + 1)
        return budget
    if kind is str and len(value) < budget:
        return budget - len(value) - 1
    if (value is None or kind is bool or (kind is int and value.bit_length() <= 4096)
            or (kind is float and math.isfinite(value))):
        return budget - 1
    raise ValueError("Invalid or oversized JSON acceptance value")


def _ref(ref):
    if not _keys(ref, ("kind", "id"), ("pageId", "deviceId")) or not _identifier(ref["id"]):
        return False
    kind = ref["kind"]
    if not isinstance(kind, str) or kind not in REF_KINDS:
        return False
    return (("pageId" not in ref or (kind == "widget" and _identifier(ref["pageId"])))
            and ("deviceId" not in ref or (kind == "point" and _identifier(ref["deviceId"]))))


def _validate_check(check):
    kind = check.get("kind") if isinstance(check, dict) else None
    if kind == "json":
        if (not _keys(check, ("kind", "path", "pathComponents", "equals"))
                or not _components(check["pathComponents"])):
            raise ValueError("Invalid JSON acceptance check")
        filename = _path_parts(check["path"])[-1]
        if Path(filename).suffix.lower() not in (".tnp", ".tui", ".json"):
            raise ValueError("JSON acceptance requires a native JSON source")
    elif kind == "widget":
        if (not _keys(check, ("kind", "pageId", "widgetId"), ("pathComponents", "equals", "present"))
                or type(check.get("present", True)) is not bool
                or (check.get("present") is False and "equals" in check)
                or not _identifier(check["pageId"]) or not _identifier(check["widgetId"])
                or ("pathComponents" in check and "equals" not in check)
                or not _components(check.get("pathComponents", []))):
            raise ValueError("Invalid widget acceptance check")
    elif kind == "link":
        if (not _keys(check, ("kind", "source", "target", "relation"))
                or not _ref(check["source"]) or not _ref(check["target"])
                or not isinstance(check["relation"], str) or check["relation"] not in RELATIONS):
            raise ValueError("Invalid link acceptance check")
    elif kind == "lua":
        if (not _keys(check, ("kind", "path", "contains"), ("present",))
                or not isinstance(check["contains"], str) or not 0 < len(check["contains"]) <= 4096
                or "\0" in check["contains"] or type(check.get("present", True)) is not bool):
            raise ValueError("Invalid Lua acceptance check")
        if Path(_path_parts(check["path"])[-1]).suffix.lower() != ".lua":
            raise ValueError("Lua acceptance requires a Lua source")
    else:
        raise ValueError("Unknown acceptance check type")
    if "equals" in check:
        _expected_size(check["equals"])


def validate(tasks):
    """Validate all assertions before inspecting their sources."""
    if not isinstance(tasks, list) or len(tasks) > MAX_CHECKS:
        raise ValueError("Invalid acceptance tasks")
    count, seen = 0, set()
    for task in tasks:
        if (not isinstance(task, dict) or not _identifier(task.get("id"))
                or not isinstance(task.get("checks"), list)):
            raise ValueError("Invalid task acceptance declaration")
        identifier = _key(task["id"])
        if identifier in seen:
            raise ValueError("Duplicate acceptance task ID")
        seen.add(identifier)
        count += len(task["checks"])
        if count > MAX_CHECKS:
            raise ValueError("Too many acceptance checks")
        for check in task["checks"]:
            _validate_check(check)


def _kind(snapshot, path):
    root, _, pages, devices = snapshot.inventory
    suffix = path.suffix.lower()
    if path == snapshot.manifest:
        return "manifest"
    if path.is_relative_to(pages) and suffix in (".tui", ".lua"):
        return "page" if suffix == ".tui" else "lua"
    if path == root / "simulation.json":
        return "simulation"
    if suffix == ".json":
        if path.parent == devices:
            return "device"
        if path.parent == root / ".tn-ai/templates":
            return "template"
    return None


def _source_key(name, kind, raw):
    # The caller serialized the live document, including any staged or in-memory edits.
    return name, kind, io.sha(raw) if sequence_cache.active() else None


def _source_facts(source, raw):
    name, kind, _ = source
    return sequence_cache.memo("graph_source_facts", source,
                               lambda: dict(kind=kind, **project_index.extract(name, kind, raw)),
                               limit=MAX_FILES)


def _lookup(value, parts):
    for part in parts:
        if type(part) is int and type(value) is list and part < len(value):
            value = value[part]
        elif type(part) is str and type(value) is dict and part in value:
            value = value[part]
        else:
            return MISSING
    return value


def _equals(left, right):
    if type(left) is not type(right):
        return False
    if type(left) is list:
        return len(left) == len(right) and all(_equals(a, b) for a, b in zip(left, right))
    if type(left) is dict:
        return left.keys() == right.keys() and all(_equals(left[k], right[k]) for k in right)
    return left == right


def _compare(document, check):
    actual = _lookup(document, check.get("pathComponents", []))
    if actual is MISSING:
        return "value_missing"
    return "passed" if _equals(actual, check["equals"]) else "value_mismatch"


class _View:
    def __init__(self, snapshot, staged):
        self.snapshot = snapshot
        self.documents = dict(snapshot.documents)
        self.invalid = set()
        if len(self.documents) > MAX_FILES:
            raise ValueError("Acceptance project exceeds the source limit")
        if staged is not None:
            self._overlay(staged)
        self.pages = None
        self.links = None
        self.lua_text = {}

    def _overlay(self, staged):
        if not isinstance(staged, dict) or len(staged) > MAX_FILES:
            raise ValueError("Invalid staged acceptance sources")
        total = 0
        for path, raw in staged.items():
            if not isinstance(path, Path) or not path.is_absolute() or not path.is_relative_to(self.snapshot.root):
                raise ValueError("Staged acceptance path is outside the project")
            _path_parts(path.relative_to(self.snapshot.root).as_posix())
            kind = _kind(self.snapshot, path)
            if kind is None or (raw is not None and (not isinstance(raw, bytes) or len(raw) > io.MAX_BYTES)):
                raise ValueError("Invalid staged acceptance source")
            if raw is None:
                self.documents.pop(path, None)
                continue
            total += len(raw)
            if total > MAX_GRAPH_BYTES:
                raise ValueError("Staged acceptance sources exceed the size limit")
            try:
                doc = raw if kind == "lua" else io.strict_json(raw)
                if kind == "manifest":
                    original = self.snapshot.documents[path]
                    if (not isinstance(doc, dict) or doc.get("paths") != original["paths"]
                            or type(doc.get("schemaVersion")) is not int or doc["schemaVersion"] != 1):
                        raise ValueError("Invalid staged manifest layout")
                self.documents[path] = doc
            except (ValueError, RecursionError):
                self.documents.pop(path, None)
                self.invalid.add(path)
        if len(self.documents) + len(self.invalid) > MAX_FILES:
            raise ValueError("Acceptance project exceeds the source limit")

    def file_check(self, check):
        path = self.snapshot.root.joinpath(*_path_parts(check["path"]))
        if path in self.invalid:
            return "source_invalid"
        if path not in self.documents:
            return "source_missing"
        doc = self.documents[path]
        if check["kind"] == "json":
            return _compare(doc, check)
        if path not in self.lua_text:
            self.lua_text[path] = self._read_lua(doc)
        text = self.lua_text[path]
        if text is None:
            return "source_invalid"
        found = check["contains"] in text
        return "passed" if found == check.get("present", True) else "literal_mismatch"

    @staticmethod
    def _read_lua(raw):
        # The static tokenizer rejects malformed lexemes and delimiters. The
        # literal search includes comments and strings.
        try:
            if len(raw) <= MAX_LUA_BYTES:
                text = raw.decode("utf-8-sig")
                if _tokens_and_groups(text) is not None:
                    return text
        except UnicodeDecodeError:
            pass
        return None

    def widget_check(self, check):
        if self.pages is None:
            self.pages = defaultdict(list)
            for path, doc in self.documents.items():
                if _kind(self.snapshot, path) != "page" or type(doc) is not dict:
                    continue
                if _token(doc.get("ui_code")):
                    self.pages[_key(doc["ui_code"])].append(doc)
        if any(_kind(self.snapshot, path) == "page" for path in self.invalid):
            return "source_invalid"
        pages = self.pages.get(_key(check["pageId"]), ())
        if len(pages) != 1:
            return "page_ambiguous" if pages else "page_missing"
        widgets = pages[0].get("widgets")
        if not isinstance(widgets, list) or any(type(widget) is not dict for widget in widgets):
            return "source_invalid"
        matches = [widget for widget in widgets if _key(_token(widget.get("widgetId"))) == _key(check["widgetId"])]
        if check.get("present") is False:
            ids = [_key(_token(widget.get("widgetId"))) for widget in widgets]
            if not all(ids) or len(set(ids)) != len(ids) or any(not _token(w.get("widgetType")) for w in widgets):
                return "source_invalid"
            return "widget_present" if matches else "passed"
        if len(matches) != 1:
            return "widget_ambiguous" if matches else "widget_missing"
        if not _token(matches[0].get("widgetType")):
            return "source_invalid"
        return _compare(matches[0], check) if "equals" in check else "passed"

    def _build_links(self):
        if self.invalid or self.snapshot.manifest not in self.documents:
            return False
        sources, total = {}, 0
        try:
            for path, doc in self.documents.items():
                name = path.relative_to(self.snapshot.root).as_posix()
                kind = _kind(self.snapshot, path)
                if kind is None:
                    return False
                raw = doc if kind == "lua" else project_index._bytes(doc)
                total += len(raw)
                maximum = MAX_LUA_BYTES if kind == "lua" else io.MAX_BYTES
                if len(raw) > maximum or total > MAX_GRAPH_BYTES:
                    return False
                sources[_source_key(name, kind, raw)] = raw
            graph = sequence_cache.memo("acceptance_graph", tuple(sources), lambda: Graph({
                source[0]: _source_facts(source, raw) for source, raw in sources.items()
            }), limit=4)
        except (ValueError, RecursionError):
            return False
        self.nodes = defaultdict(list)
        self.devices = Counter()
        for node in graph.nodes:
            identity = _identity(node)
            self.nodes[identity].append(node)
            if identity[1]:
                self.nodes[(identity[0], "", identity[2])].append(node)
            if identity[0] == "device":
                self.devices[_device(node["id"])] += 1
        self.links = set()
        for edge in graph.edges:
            if edge.get("review"):
                continue
            source, target = (_identity(edge[role]) for role in ("source", "target"))
            if self._unique(source) and self._unique(target):
                self.links.add((source, target, edge["relation"]))
        return True

    def _unique(self, key):
        kind, owner, identifier = key
        if len(self.nodes.get(key, ())) != 1:
            return False
        if kind == "device":
            return self.devices[_device(identifier)] == 1
        if kind == "point":
            return self.devices[owner] == 1 and len(self.nodes.get(("point", "", identifier), ())) == 1
        if kind == "widget":
            return len(self.nodes.get(("page", "", owner), ())) == 1
        return True

    def link_check(self, check):
        if self.links is None and not self._build_links():
            self.links = False
        if self.links is False:
            return "source_invalid"
        endpoints = []
        for role in ("source", "target"):
            candidates = self.nodes.get(_identity(check[role]), ())
            if len(candidates) != 1:
                return "endpoint_ambiguous" if candidates else "endpoint_missing"
            key = _identity(candidates[0])
            if not self._unique(key):
                return "endpoint_ambiguous"
            endpoints.append(key)
        return "passed" if (*endpoints, check["relation"]) in self.links else "link_missing"


def evaluate(snapshot, tasks, staged=None):
    """Read assertions from the same immutable view before and after publication."""
    validate(tasks)
    if not any(task["checks"] for task in tasks):
        return []
    view = _View(snapshot, staged)
    handlers = dict(json=view.file_check, lua=view.file_check,
                    widget=view.widget_check, link=view.link_check)
    results = []
    for task in tasks:
        for index, check in enumerate(task["checks"]):
            kind = check["kind"]
            code = handlers[kind](check)
            results.append(dict(taskId=task["id"], index=index, kind=kind,
                                passed=code == "passed", code=code))
    return results
