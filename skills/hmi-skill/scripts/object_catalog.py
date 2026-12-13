"""Read-only native engineering objects from one pinned project snapshot."""

from collections import Counter, defaultdict
from pathlib import PurePosixPath

import hmi_tasks as io
import project_index
from project_changes import Snapshot
from project_facts import _short, _token
from project_focus import Graph
from project_integrity import _object, _rows
from project_references import _key
import sequence_cache
from workflow_checks import _kind, _source_facts, _source_key


_SCOPES = {"widget": ("pageId", "page"), "point": ("deviceId", "device")}
_KINDS = frozenset(("project", "page", "widget", "device", "point", "alarm", "history",
                    "pid", "recipe", "template", "simulation", "script", "role", "permission"))


def _security_id(value):
    if isinstance(value, str) and len(value) <= 128 and value.isprintable():
        return _short(value, 128)
    return ""


def _permission_links(declaration, permission, base, roles, pages):
    # These edges record configuration declarations only.
    role = _security_id(declaration.get("roleId"))
    if role:
        link = dict(source=dict(kind="role", id=role), target=permission, relation="declares",
                    pathComponents=base + ["roleId"])
        if role not in roles:
            link["review"] = True
        yield link

    page = _token(declaration.get("pageId"))
    control = _token(declaration.get("controlId"))
    target_kind = declaration.get("targetKind")
    if page and target_kind == "page":
        yield dict(source=permission, target=dict(kind="page", id=page), relation="targets",
                   pathComponents=base + ["pageId"])
    elif page and control and target_kind == "control":
        link = dict(source=permission, target=dict(kind="widget", id=control, pageId=page),
                    relation="targets", pathComponents=base + ["controlId"])
        if pages[_key(page)] > 1:
            link["review"] = True
        yield link


def _security_facts(manifest, facts, pages):
    security = _object(manifest.get("security"))
    roles = set()
    for kind in ("role", "permission"):
        group, field = kind + "s", kind + "Id"
        for index, declaration in _rows(security, group):
            identifier = _security_id(declaration.get(field))
            if not identifier:
                continue
            ref = dict(kind=kind, id=identifier)
            base = ["security", group, index]
            facts["nodes"].append(dict(ref, name=identifier, pathComponents=base + [field]))
            if kind == "role":
                roles.add(identifier)
            else:
                facts["links"].extend(_permission_links(declaration, ref, base, roles, pages))


def _source_id(document, parts):
    for part in parts:
        document = document[part]
    return str(document)


def _match_key(target):
    kind = target["kind"]
    scope = _SCOPES.get(kind)
    owner = _key(target[scope[0]]) if scope else ""
    return kind, owner, _key(target["id"])


class _CatalogSources:
    def __init__(self, snapshot):
        self.manifest = snapshot.manifest.relative_to(snapshot.root).as_posix()
        self.documents = {}
        self.sources = {}
        for path, document in snapshot.documents.items():
            name = path.relative_to(snapshot.root).as_posix()
            self.documents[name] = document
            kind = _kind(snapshot, path)
            if kind is None:
                raise io.TaskError("invalid_source", "Unsupported source kind in project snapshot")
            raw = document if kind == "lua" else project_index._bytes(document)
            self.sources[_source_key(name, kind, raw)] = raw
        # Order is significant for pairing when more than one source names a page.
        self.key = (self.manifest, tuple(self.sources))

    def graph(self):
        return sequence_cache.memo("catalog_graph", self.key, self._build_graph, limit=4)

    def _build_graph(self):
        files, lua_paths = {}, defaultdict(list)
        for source, raw in self.sources.items():
            name, kind, _ = source
            files[name] = _source_facts(source, raw)
            if kind == "lua":
                lua_paths[PurePosixPath(name).with_suffix("")].append(name)

        pages = Counter()
        for name, facts in files.items():
            if facts["kind"] != "page":
                continue
            for page in (node for node in facts["nodes"] if node["kind"] == "page"):
                identifier = _source_id(self.documents[name], page["pathComponents"])
                pages[_key(identifier)] += 1
                for script in lua_paths.get(PurePosixPath(name).with_suffix(""), ()):
                    nodes = [*files[script]["nodes"], dict(kind="script", id=identifier,
                                                          name=page["name"], pathComponents=[])]
                    files[script] = dict(files[script], nodes=nodes)

        # Security declarations and synthetic script nodes depend on the current
        # project, so copied containers keep them out of the per-source facts.
        manifest = files[self.manifest]
        files[self.manifest] = dict(manifest, nodes=list(manifest["nodes"]), links=list(manifest["links"]))
        _security_facts(self.documents[self.manifest], files[self.manifest], pages)
        return Graph(files)


class Catalog:
    """Expose source locations and resolve exact IDs with explicit owners."""

    def __init__(self, snapshot: Snapshot):
        sources = _CatalogSources(snapshot)
        documents = sources.documents
        self.graph = sources.graph()
        rows = []
        for node in self.graph.nodes:
            kind, path, parts = node["kind"], node["path"], node["pathComponents"]
            if kind not in _KINDS:
                continue
            document = documents[path]
            # Facts identify the ID field. A catalog location identifies its parent object.
            identifier = _source_id(document, parts) if parts else node["id"]
            target = dict(kind=kind, id=identifier)
            if kind == "widget":
                target["pageId"] = _source_id(document, ("ui_code",))
            elif kind == "point":
                target["deviceId"] = _source_id(document, ("deviceId",))
            rows.append(dict(target=target, path=path, base=parts[:-1], name=node["name"]))

        self.rows = sorted(rows, key=lambda row: (_match_key(row["target"]), row["target"]["id"],
                                                  row["path"], row["base"]))
        self._lookup = defaultdict(list)
        for row in self.rows:
            self._lookup[_match_key(row["target"])].append(row)

    def resolve(self, target):
        """Return a row only if its ID and any required owner are explicit and unique."""
        if not isinstance(target, dict) or not isinstance(target.get("kind"), str):
            raise io.TaskError("invalid_target", "Use a supported object kind and exact ID")
        kind = target["kind"]
        scope = _SCOPES.get(kind)
        expected = {"kind", "id", scope[0]} if scope else {"kind", "id"}
        if (kind not in _KINDS or target.keys() != expected
                or any(not isinstance(value, str) or not value.strip() for value in target.values())):
            raise io.TaskError("invalid_target", "Use only kind, ID and the required owner ID")

        matches = self._lookup.get(_match_key(target), ())
        owner_kind = scope[1] if scope else "page" if kind == "script" else None
        owners = self._lookup.get((owner_kind, "", _key(target[scope[0]] if scope else target["id"])), ())
        if len(matches) > 1 or len(owners) > 1:
            raise io.TaskError("ambiguous_target", "Object ID or owner ID is ambiguous in this project")
        if not matches or matches[0]["target"] != target:
            raise io.TaskError("unknown_target", "No object matches the exact target ID and scope")
        return matches[0]
