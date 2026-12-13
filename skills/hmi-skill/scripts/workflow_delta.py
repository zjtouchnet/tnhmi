"""Compare static engineering relationships in two offline project snapshots."""

from collections import Counter, defaultdict
from copy import deepcopy
import hashlib
import json

from object_catalog import _CatalogSources
from project_facts import _token
from project_focus import _address, _identity
from project_integrity import _device, _page_reads, _source_layout
from project_references import point_access
import sequence_cache


SAMPLE_LIMIT = 12
_SLOT_FIELDS = {
    "bindings": "propertyName",
    "chartBindings": "id",
    "gridBindings": "id",
    "events": "id",
    "steps": "id",
    "thenSteps": "id",
    "elseSteps": "id",
    "mappings": "fieldId",
    "arguments": "targetControlId",
}
_MODULES = {"widget": "page", "point": "device", "role": "security", "permission": "security"}
_EDGE_REVIEWS = {"ambiguousReference", "unresolvedReference", "candidateReference"}


def _bytes(value):
    return json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode("ascii")


def _digest(value):
    return hashlib.sha256(_bytes(value)).hexdigest()


def _ref_key(ref):
    kind = ref["kind"]
    if kind == "address":
        address = _address(ref)
        return kind, address[0], "", _digest(address)
    raw_id = ref.get("id")
    identifier = _token(raw_id)
    owner = _token(ref.get("pageId")) if kind == "widget" else _token(ref.get("deviceId"))
    # The graph allows printable security IDs as well as ordinary engineering IDs.
    return kind, owner, identifier, _digest(raw_id) if raw_id and not identifier else ""


def _ref_sample(key):
    kind, owner, identifier, digest = key
    sample = dict(kind=kind)
    if identifier:
        sample["id"] = identifier
    if owner:
        sample["pageId" if kind == "widget" else "deviceId"] = owner
    if digest:
        sample["addressFingerprint" if kind == "address" else "idFingerprint"] = digest
    return sample


def _slot(document, parts):
    stable = []
    previous = ""
    current = document
    for part in parts:
        if isinstance(part, str):
            stable.append(("field", part))
            current = current.get(part) if isinstance(current, dict) else None
            previous = part
        else:
            current = current[part] if isinstance(current, list) and 0 <= part < len(current) else None
            field = _SLOT_FIELDS.get(previous)
            if field and isinstance(current, dict):
                identity = current.get(field)
                if type(identity) in (str, int) and str(identity).strip():
                    stable.append(("id", str(identity).strip()))
    # An unnamed list contributes a multiset. Its ordinals and Lua line numbers
    # locate a finding for editing but do not identify a semantic relationship.
    return tuple(stable)


def _module(kind, path, slot, widget_type=""):
    if path.lower().endswith(".lua") or (slot and slot[0] == ("field", "lifecycle")):
        return "script"
    if kind == "widget" and widget_type in ("chart", "grid"):
        return widget_type
    return _MODULES.get(kind, kind)


def _object_state(node, document):
    kind = node["kind"]
    if kind == "point":
        return (_digest(_address(node)), point_access(document) or "", _source_layout(document) or ())
    if kind == "device":
        return (document.get("enabled") is not False, _token(document.get("driverId")),
                _token(document.get("interfaceId")))
    if kind == "widget":
        return (node["widgetType"].casefold(),)
    return ()


def _view(sources):
    return sequence_cache.memo("workflow_delta_view", sources.key, lambda: _build_view(sources), limit=4)


def _build_view(sources):
    graph = sources.graph()
    documents = sources.documents
    objects, refs, writes, reviews = Counter(), Counter(), Counter(), Counter()
    state_by_identity = defaultdict(list)
    scripts = set()
    widget_types = {}
    for node in graph.nodes:
        path, kind = node["path"], node["kind"]
        key = _ref_key(node)
        document = documents[path]
        for part in node["pathComponents"][:-1]:
            document = document[part]
        state = _object_state(node, document)
        widget_type = node.get("widgetType", "").casefold()
        if widget_type:
            widget_types[(path, key)] = widget_type
        if kind == "point":
            state_by_identity[_identity(node)].append(_digest(state))
        elif kind == "device":
            state_by_identity[("device", "", _device(node["id"]))].append(_digest(state))
        if kind == "script":
            scripts.add(path)
        objects[(path, key, _module(kind, path, (), widget_type), _digest(state) if state else "")] += 1

    for path in documents:
        if path.lower().endswith(".lua") and path not in scripts:
            objects[(path, ("script", "", "", ""), "script", "")] += 1

    # Build once per source and reuse for both generated and explicit reads.
    page_reads = {}
    state_by_identity = {key: tuple(sorted(states)) for key, states in state_by_identity.items()}
    for edge in graph.edges:
        path, relation = edge["path"], edge["relation"]
        parts = tuple(edge.get("pathComponents", ()))
        source, target = (_ref_key(edge[role]) for role in ("source", "target"))
        slot = _slot(documents[path], parts)
        module = _module(source[0], path, slot, widget_types.get((path, source), ""))
        layout = ()
        if (relation == "read" and module != "script" and source[0] == "widget"
                and parts[:1] in (("widgets",), ("bindings",))):
            if path not in page_reads:
                page_reads[path] = {tuple(row["pathComponents"]): row for row in _page_reads(documents[path])}
            read = page_reads[path].get(parts)
            if read:
                slot += (("property", read["propertyName"] or ""),)
                layout = _source_layout(read["node"] or {}) or ()
        review = edge.get("resolution", "candidate") if edge.get("review") else ""
        via_address = _digest(_address(edge["viaAddress"])) if "viaAddress" in edge else ""
        reference = (module, path, relation, source, target, slot, review, via_address, layout)
        refs[reference] += 1
        if review:
            reviews[(review + "Reference", module, path, slot, (source, target, relation, via_address))] += 1
        if relation == "write":
            depends_on = ()
            if target[0] in ("point", "address"):
                device = ("device", "", _device(target[1]))
                depends_on = (state_by_identity.get(_identity(edge["target"]), ()),
                              state_by_identity.get(device, ()))
            writes[(reference, depends_on)] += 1

    for row in graph.reviews:
        code, path = row["code"], row["path"]
        if code not in _EDGE_REVIEWS:
            slot = _slot(documents[path], row.get("pathComponents", ()))
            module = _module("template" if code == "unmatchedTemplate" else "script", path, slot)
            reviews[(code, module, path, slot, ())] += row["count"]
    return objects, refs, writes, reviews


def _path_sample(path):
    return {"path": path} if len(path) <= 256 and path.isprintable() else {"pathFingerprint": _digest(path)}


def _reference_sample(key):
    module, path, relation, source, target, slot, review, via_address, layout = key
    result = dict(module=module, relation=relation, source=_ref_sample(source), target=_ref_sample(target),
                  slotFingerprint=_digest(slot), **_path_sample(path))
    if review:
        result["review"] = review
    if via_address:
        result["addressFingerprint"] = via_address
    if layout:
        result["layoutFingerprint"] = _digest(layout)
    return result


def _write_sample(key):
    reference, depends_on = key
    return dict(_reference_sample(reference), targetStateFingerprint=_digest(depends_on))


def _review_sample(key):
    code, module, path, slot, edge = key
    result = dict(code=code, module=module, slotFingerprint=_digest(slot), **_path_sample(path))
    if edge:
        source, target, relation, _ = edge
        result.update(source=_ref_sample(source), target=_ref_sample(target), relation=relation)
    return result


def _changes(before, after):
    for change, delta in (("removed", before - after), ("added", after - before)):
        for key, count in sorted(delta.items()):
            yield change, key, count


def _object_changes(before, after):
    changed = {}
    for change, (path, key, module, state), count in _changes(before, after):
        changed.setdefault((path, key), {"added": [], "removed": []})[change].append((module, state, count))
    for (path, key), variants in sorted(changed.items()):
        removed, added = variants["removed"], variants["added"]
        counts = {name: sum(count for _, _, count in rows) for name, rows in variants.items()}
        common = min(counts.values())
        groups = sorted({module for module, _, _ in removed + added})
        if common:
            yield "modified", (path, key, tuple(groups), removed, added), common
        for change, count in counts.items():
            if count > common:
                yield change, (path, key, tuple(groups), removed, added), count - common


def _report(name, changes, group, sample, fingerprint):
    counts = Counter()
    groups = defaultdict(Counter)
    samples, omitted = [], 0
    for change, key, count in changes:
        fingerprint.update(_bytes((name, change, key, count)) + b"\n")
        counts[change] += count
        groups[group(key)][change] += count
        if len(samples) < SAMPLE_LIMIT:
            samples.append(dict(sample(key), change=change, count=count))
        else:
            omitted += 1
    totals = dict(added=counts["added"], removed=counts["removed"])
    if name == "objects":
        totals["modified"] = counts["modified"]
    return dict(totals, byCategory={key: dict(groups[key]) for key in sorted(groups)},
                samples=samples, omitted=omitted)


def compare(before_snapshot, after_snapshot):
    """Return bounded evidence and hash every detected change, including omitted rows.

    Inputs can be saved snapshots or staged overlays. This analysis uses declarations
    and statically detected references, without running project code.
    """
    if before_snapshot is after_snapshot:
        empty = (Counter(), Counter(), Counter(), Counter())
        return _compare(empty, empty)
    before, after = _CatalogSources(before_snapshot), _CatalogSources(after_snapshot)
    if not sequence_cache.active():
        return _compare(_view(before), _view(after))
    result = sequence_cache.memo("workflow_delta_report", (before.key, after.key),
                                 lambda: _compare(_view(before), _view(after)), limit=8)
    # Callers attach the report to mutable result dictionaries.
    return deepcopy(result)


def _compare(before, after):
    if before is after:
        before = after = (Counter(), Counter(), Counter(), Counter())
    fingerprint = hashlib.sha256(b"hmi-workflow-delta-1\n")
    modules = set()

    def object_sample(key):
        return dict(target=_ref_sample(key[1]), modules=list(key[2]), **_path_sample(key[0]))

    def object_group(key):
        modules.update(key[2])
        return key[1][0]

    def review_group(key):
        modules.add(key[1])
        return key[0]

    objects = _report("objects", _object_changes(before[0], after[0]), object_group, object_sample, fingerprint)
    references = _report("references", _changes(before[1], after[1]), lambda row: row[0], _reference_sample, fingerprint)
    write_impact = _report("writeImpact", _changes(before[2], after[2]), lambda row: row[0][0], _write_sample, fingerprint)
    reviews = _report("reviews", _changes(before[3], after[3]), review_group, _review_sample, fingerprint)
    modules.update(references["byCategory"], write_impact["byCategory"])
    return dict(schemaVersion=1, changed=bool(modules), fingerprint=fingerprint.hexdigest(), modules=sorted(modules),
                crossModule=len(modules) > 1, objects=objects, references=references, writeImpact=write_impact,
                reviews=reviews)
