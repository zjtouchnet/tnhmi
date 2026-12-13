"""Locate engineering entities without reading or changing project files."""
import re
import unicodedata
from collections import Counter, defaultdict
from typing import NamedTuple


_KINDS = {
    "project": r"工程|项目|\bprojects?\b",
    "page": r"页面|画面|页|\bpages?\b|\bscreens?\b",
    "widget": r"控件|组件|按钮|仪表|\bwidgets?\b|\bcontrols?\b|\bbuttons?\b",
    "point": r"点位|测点|变量|\bpoints?\b|\btags?\b|\bvariables?\b",
    "device": r"设备|\bdevices?\b",
    "alarm": r"报警(?:规则)?|告警|\balarms?\b",
    "history": r"历史(?:组|记录)?|趋势|\bhistory(?: groups?)?\b|\btrends?\b",
    "recipe": r"配方|\brecipes?\b",
    "pid": r"回路|\bpid(?: loops?)?\b",
    "template": r"模板|\btemplates?\b",
    "simulation": r"仿真|模拟|\bsimulations?\b",
}
_KIND_RE = {kind: re.compile(pattern) for kind, pattern in _KINDS.items()}
_SCOPE = {"point": ("device", "deviceId"), "widget": ("page", "pageId")}
_MODIFY = re.compile(r"修改|编辑|更改|调整|改成|改为|改名|改到|新增|添加|删除|替换|切换|"
                     r"重绑|改绑|绑定|迁移|换成|换到|切到|"
                     r"\b(?:edit|modify|change|adjust|set|rename|add|remove|delete|replace|switch|bind|rebind|update)\b")
_POINT_SWITCH = re.compile(r"改绑|重绑|重新绑定|绑定(?:点位)?\s*(?:改[成到为]|切换|换成)|"
                           r"点位(?:切换|替换|迁移)|(?:切换|替换)点位|"
                           r"\b(?:rebind|relink|remap)\b")
_NEGATION = re.compile(r"不要|不得|不应|不能|不必|先不|禁止|别把|别将|无须|无需|避免|"
                        r"\b(?:do not|don't|never|must not|should not|avoid)\b")
_QUERY = re.compile(r"查找|查询|查看|查一下|检查|找出|定位|有哪些|哪个|什么|列出|看一下|看看|查|"
                    r"\b(?:show|find|list|locate|inspect|check|lookup|look up|what|which)\b")
_DIRECTION = (
    re.compile(r"(?:从|由|\bfrom\b)\s*(?P<source>.+?)\s*(?:切换[到为至]|切到|替换[成到为至]|换[成到为]|"
               r"改绑[到为至]|改[成到为至]|\bto\b)\s*(?P<target>.+)$"),
    re.compile(r"(?:用|将用|\buse\b)\s*(?P<target>.+?)\s*(?:替换|代替|\binstead of\b)\s*(?P<source>.+)$"),
    re.compile(r"(?:\b(?:replace|switch|rebind|relink|remap|change)\b\s*)?"
               r"(?P<source>.+?)\s*(?:切换[到为至]|切到|替换[成到为至]|换[成到为]|改绑[到为至]|改[成到为至]|"
               r"\bwith\b|\bto\b|->)\s*(?P<target>.+)$"),
    re.compile(r"(?:从|由)\s*(?P<source>.+?)\s*(?:到|至)\s*(?P<target>.+)$"),
)
_TRIM = " \t\r\n,，。.!?！？:：;'\"`「」『』“”‘’()（）[]【】"
_WORDS = re.compile(r"[a-z0-9_]")
_ID_HINT = re.compile(r"(?:\bid\b|标识|编号)\s*[:=]?\s*$")
_MAX_REQUEST_LENGTH = 4096
_MAX_OCCURRENCES = 100_000


class _Hit(NamedTuple):
    node: int
    start: int
    end: int
    quality: int


class _TooManyMentions(Exception):
    pass


def _normalized(value):
    text = "" if value is None else str(value)
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split()).replace("\\", "/")


def _identifier_char(text, at, direction):
    if not 0 <= at < len(text):
        return False
    return bool(_WORDS.fullmatch(text[at]) or (
        text[at] in ".-/" and 0 <= at + direction < len(text) and _WORDS.fullmatch(text[at + direction])
    ))


def _occurrences(text, alias):
    start = text.find(alias)
    while start >= 0:
        end = start + len(alias)
        if not (_WORDS.fullmatch(alias[0]) and _identifier_char(text, start - 1, -1) or
                _WORDS.fullmatch(alias[-1]) and _identifier_char(text, end, 1)):
            yield start, end
        start = text.find(alias, start + 1)


def _aliases(node):
    yield _normalized(node.get("id")), 4
    yield _normalized(node.get("name")), 3
    yield _normalized(node.get("alias")), 3
    if node["kind"] in ("page", "device"):
        path = _normalized(node.get("path"))
        yield path, 3
        yield path.rsplit("/", 1)[-1], 3
    if node["kind"] == "point":
        address = _normalized(node.get("address"))
        segment = _normalized(node.get("segment"))
        if address and segment:
            yield f"{segment}:{address}", 1
        if address and not address.isdecimal():
            yield address, 1


def _without_hits(text, hits):
    chars = list(text)
    for start, end in {(hit.start, hit.end) for hit in hits}:
        chars[start:end] = " " * (end - start)
    return "".join(chars)


def _residue(text, hits=()):
    remaining = _without_hits(text, hits)
    for pattern in _KIND_RE.values():
        remaining = pattern.sub(" ", remaining)
    remaining = _MODIFY.sub(" ", remaining)
    remaining = _QUERY.sub(" ", remaining)
    remaining = re.sub(r"请问|请|帮我|原点位|目标点位|原来|原有|当前|现有|的|上的|里的|内的|把|将|标识|编号|"
                       r"\b(?:please|from|to|the|a|of|on|in|within|id|for|current|source|target|existing|old|new)\b",
                       " ", remaining)
    return " ".join(remaining.strip(_TRIM).split())


def _kind_hint(text, hit, kind):
    pattern = _KIND_RE.get(kind)
    if pattern is None:
        return False
    before = text[:hit.start].rstrip(_TRIM)
    after = text[hit.end:].lstrip(_TRIM)
    return bool(any(mark.end() == len(before) for mark in pattern.finditer(before)) or pattern.match(after))


def _collect_hits(text, nodes):
    hits = []
    positions = {}
    for index, node in enumerate(nodes):
        for alias, quality in set(_aliases(node)):
            if not alias:
                continue
            if alias not in positions:
                positions[alias] = tuple(_occurrences(text, alias))
            hits.extend(_Hit(index, start, end, quality) for start, end in positions[alias])
            if len(hits) > _MAX_OCCURRENCES:
                raise _TooManyMentions
    return hits


def _parent_hits(text, nodes, hits):
    farthest = [0] * len(text)
    for hit in hits:
        if hit.quality >= 3:
            farthest[hit.start] = max(farthest[hit.start], hit.end)
    for index in range(1, len(farthest)):
        farthest[index] = max(farthest[index], farthest[index - 1])
    return [hit for hit in hits if nodes[hit.node]["kind"] in ("page", "device")
            and farthest[hit.start] <= hit.end and (not hit.start or farthest[hit.start - 1] < hit.end)]


def _nearby_parents(text, parent_spans, start, end):
    """Read a named parent near a child in the same phrase."""
    candidates = []
    for first, last in parent_spans:
        if start < last and first < end:
            continue
        gap = text[last:start] if last <= start else text[end:first]
        if not re.search(r"[;。!?]|\b(?:and|or)\b|以及|或者|和", gap):
            candidates.append((len(gap), (first, last)))
    if not candidates:
        return ()
    nearest = min(distance for distance, _ in candidates)
    return tuple(span for distance, span in candidates if distance == nearest)


def _qualified_parent(text, hit):
    suffix = text[hit.end:].lstrip(_TRIM)
    return bool(re.match(r"(?:页(?:面)?|设备|设备页)?\s*(?:的|上(?:的)?|里(?:的)?|内(?:的)?|/|['’]s|\bwith\b)", suffix)
                and _residue(suffix))


def _locate(text, nodes, kind=None, *, strict=False):
    hits = _collect_hits(text, nodes)
    parents = _parent_hits(text, nodes, hits)
    parent_spans = {"page": {}, "device": {}}
    for parent in parents:
        node = nodes[parent.node]
        span = (parent.start, parent.end)
        ids = parent_spans[node["kind"]].setdefault(span, defaultdict(list))
        ids[node["id"]].append(parent)
    scope_cache = {}

    def scope(node, hit):
        kind, key = _SCOPE.get(node["kind"], (None, None))
        if kind is None or not parent_spans[kind]:
            return 0, ()
        cache_key = (kind, hit.start, hit.end)
        if cache_key not in scope_cache:
            scope_cache[cache_key] = _nearby_parents(text, parent_spans[kind], hit.start, hit.end)
        nearby = scope_cache[cache_key]
        if not nearby:
            return 0, ()
        linked = tuple(parent for span in nearby for parent in parent_spans[kind][span].get(node.get(key), ()))
        return (1, linked) if linked else (-1, ())

    candidates = defaultdict(set)
    qualifier_nodes = set()
    parent_only = {span for spans in parent_spans.values() for span in spans
                   if _qualified_parent(text, _Hit(-1, *span, 0))}
    labels = {}
    for hit in hits:
        node = nodes[hit.node]
        if kind and node["kind"] != kind:
            continue
        if node["kind"] in parent_spans and (hit.start, hit.end) in parent_only:
            continue
        scoped, associated = scope(node, hit)
        label_key = (node["kind"], hit.start, hit.end)
        if label_key not in labels:
            labels[label_key] = _kind_hint(text, hit, node["kind"]), bool(_ID_HINT.search(text[:hit.start]))
        hint, id_hint = labels[label_key]
        if scoped < 0 or strict and (hit.quality < 3 or _residue(text, (*associated, hit))):
            continue
        if text[hit.start:hit.end].isdecimal() and not (hint or id_hint) and _residue(text, (*associated, hit)):
            continue
        qualifier_nodes.update(parent.node for parent in associated)
        rank = (hit.quality >= 3, hit.end - hit.start, hint, scoped, id_hint and hit.quality == 4)
        candidates[(hit.start, hit.end, rank)].add(hit.node)

    # Each overlapping phrase retains equally credible interpretations. Disjoint
    # phrases may identify several distinct entities in a single request.
    selected = {}
    occupied = [None] * len(text)
    ambiguous = False
    for start, end, rank in sorted(candidates, key=lambda candidate: candidate[2], reverse=True):
        indexes = candidates[(start, end, rank)] - qualifier_nodes
        if not indexes:
            continue
        if any(use and use[0] > rank for use in occupied[start:end]):
            continue
        representative = min(indexes)
        ambiguous |= len(indexes) > 1 or any(use and use[1] != representative for use in occupied[start:end])
        occupied[start:end] = [(rank, representative)] * (end - start)
        for index in indexes:
            selected[index] = min(start, selected.get(index, start))
    exact = sorted(selected, key=lambda index: (selected[index], index))
    if strict or any(nodes[index]["kind"] not in parent_spans for index in exact):
        return exact, ambiguous

    # A partial phrase can find a named purpose within a device or page.
    remaining = _residue(text, parents)
    if len(remaining) < 2:
        return exact, ambiguous
    without_parent = _without_hits(text, parents)
    terms = [node_kind for node_kind, pattern in _KIND_RE.items() if pattern.search(without_parent)]
    start = max(0, text.find(remaining))
    partial = []
    for index, node in enumerate(nodes):
        if (kind and node["kind"] != kind or terms and node["kind"] not in terms or
                not any(_occurrences(_normalized(node.get("name")), remaining))):
            continue
        hit = _Hit(index, start, start + len(remaining), 0)
        scoped, _ = scope(node, hit)
        if scoped > 0 or scoped == 0 and not exact:
            partial.append(index)
    if partial:
        return partial, len(partial) > 1
    return exact, ambiguous


def _switch(text, nodes):
    directional = next((match for pattern in _DIRECTION if (match := pattern.search(text))), None)
    explicit = bool(_POINT_SWITCH.search(text))
    if not directional:
        if explicit:
            matches, ambiguous = _locate(text, nodes, "point")
            return matches, ambiguous, None
        return None
    if not (explicit or _MODIFY.search(text) or "->" in text):
        return None
    source, source_ambiguous = _locate(directional["source"], nodes, "point", strict=True)
    target, target_ambiguous = _locate(directional["target"], nodes, "point", strict=True)
    if not (explicit or _KIND_RE["point"].search(text) or source and target):
        return None
    matches = list(dict.fromkeys(source + target))
    ambiguous = source_ambiguous or target_ambiguous or len(source) > 1 or len(target) > 1
    pair = None
    if len(source) == len(target) == 1 and not ambiguous and source != target and not _NEGATION.search(text):
        old, new = nodes[source[0]]["id"], nodes[target[0]]["id"]
        point_ids = Counter(node["id"] for node in nodes if node["kind"] == "point")
        if old and new and old != new and point_ids[old] == point_ids[new] == 1:
            pair = {old: new}
    return matches, ambiguous, pair


def _analyze(text, nodes, limit):
    direction = _switch(text, nodes)
    if direction is not None:
        matches, ambiguous, mapping = direction
        status = "ambiguous" if ambiguous else "matched" if mapping else "unresolved"
        result = dict(intent="point_switch", status=status, matches=[nodes[index] for index in matches[:max(0, limit)]],
                      steps=["核对源点位和目标点位的数据类型、读写属性及引用范围。"],
                      questions=[] if mapping else ["请明确源点位和目标点位的设备及点位 ID。"])
        if mapping:
            result["suggestedMapping"] = mapping
        return result

    modifier = _MODIFY.search(text)
    query = _QUERY.search(text)
    intent = "modify" if modifier and (not query or modifier.start() < query.start()) else "query"
    matches, ambiguous = _locate(text, nodes)
    status = "ambiguous" if ambiguous else "matched" if matches else "unresolved"
    steps = ["查看候选对象的定义及工程引用。"] if matches else ["从工程清单核对对象名称及所属范围。"]
    if intent == "modify":
        steps.append("核对现有配置、影响范围和预期结果。")
    questions = {
        "matched": [],
        "ambiguous": ["请提供对象所属页面、设备或稳定 ID，以确认候选。"],
        "unresolved": ["请提供工程对象的完整名称、稳定 ID 或所属页面与设备。"],
    }
    return dict(intent=intent, status=status, matches=[nodes[index] for index in matches[:max(0, limit)]],
                steps=steps, questions=questions[status])


def analyze(text, nodes, limit=8):
    """Return entity candidates and a read-only work plan for one request."""
    text = _normalized(text)
    try:
        if len(text) > _MAX_REQUEST_LENGTH:
            raise _TooManyMentions
        return _analyze(text, nodes, limit)
    except _TooManyMentions:
        return dict(intent="query", status="unresolved", matches=[],
                    steps=["缩小待核对的工程对象范围。"],
                    questions=["请缩短请求，或使用对象的稳定 ID 指定目标。"])
