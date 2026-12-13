"""Collect static HMI references from saved Lua without evaluating scripts."""

from collections import Counter
from pathlib import Path
import re

from project_lua_links import (
    _apply_spans, _links, _literal, _safe_target, _scripts, _text, _tokens_and_groups,
)


_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_KEYWORDS = set(("and break do else elseif end false for function goto if in local nil not or "
                 "repeat return then true until while").split())
_BOUNDARIES = _KEYWORDS - {"and", "or", "false", "in", "nil", "not", "true"}
_REVIEW_CODES = {"syntax": "luaSyntaxReview", "host": "luaHostReview"}


def _name(word):
    return word not in _KEYWORDS and _NAME.fullmatch(word) is not None


def _bindings(words, groups, field_keys):
    """Find names with one simple local binding and no apparent reassignment."""
    declarations, writes = {}, set()
    opening = {end: start for start, (end, _) in groups.items()}
    for i, word in enumerate(words):
        if word in ("local", "for"):
            start = i + 1
            if words[start:start + 1] == ["function"]:
                start += 1
            end = start
            while end < len(words) and _name(words[end]):
                name = words[end]
                if word == "for" or name in declarations:
                    writes.add(name)
                declarations[name] = end
                next_token = end + 1
                if (words[next_token:next_token + 1] == ["<"]
                        and words[next_token + 2:next_token + 3] == [">"]):
                    next_token += 3
                if words[next_token:next_token + 1] != [","]:
                    break
                end = next_token + 1
        elif word == "function":
            start = i + 1
            if start < len(words) and _name(words[start]):
                if words[start + 1:start + 2] == ["("] and words[i - 1:i] != ["local"]:
                    writes.add(words[start])
                while words[start + 1:start + 2] in (["."], [":"]):
                    if words[start + 1] == ":":
                        writes.add("self")
                    start += 2
                start += 1
            if words[start:start + 1] == ["("]:
                writes.update(words[left] for left, right in groups[start][1]
                              if right == left + 1 and _name(words[left]))
        elif (word == "=" and i not in field_keys and i > 0
              and words[i - 1] not in ("=", "<", ">", "~") and words[i + 1:i + 2] != ["="]):
            end = i - 1
            while end >= 0:
                start = end
                while start >= 0:
                    if words[start] in ("]", ")"):
                        start = opening[start] - 1
                    elif start >= 2 and words[start - 1] == ".":
                        start -= 2
                    else:
                        break
                if start < 0 or not _name(words[start]):
                    break
                if start == end and declarations.get(words[start]) != start:
                    writes.add(words[start])
                if start < 2 or words[start - 1] != ",":
                    break
                end = start - 2
    return {i: name for name, i in declarations.items() if name not in writes}


def _scope_ends(words):
    active = [0]
    scope_at, scope_end = [], {}
    for i, word in enumerate(words):
        if word in ("end", "until", "else", "elseif") and len(active) > 1:
            scope_end[active.pop()] = i
        scope_at.append(active[-1])
        if word in ("do", "then", "repeat", "function", "else"):
            active.append(i + 1)
    scope_end.update(dict.fromkeys(active, len(words)))
    return scope_at, scope_end


def _initializer(words, left, constants):
    start = left + 2
    if words[left + 1:left + 4] == ["<", "const", ">"]:
        start += 3
    if words[start - 1:start] != ["="] or start >= len(words):
        return None
    end = start + 1
    if end < len(words) and not (words[end] in _BOUNDARIES or words[end] == ";" or _name(words[end])):
        return None
    if _literal(words, (start, end)) is not None:
        return end, words[start]
    if (value := constants.get(words[start])) and value[0] <= start < value[1]:
        return end, value[2]
    return None


def _resolve_locals(text):
    """Substitute single-token constants in memory so the link rules stay shared."""
    if "local" not in text or (parsed := _tokens_and_groups(text)) is None:
        return text
    tokens, words, groups = parsed
    field_keys = set()
    for start, (_, ranges) in groups.items():
        if words[start] == "{":
            for left, right in ranges:
                key_end = groups[left][0] if words[left] == "[" else left
                if key_end + 1 < right and words[key_end + 1] == "=":
                    field_keys.add(key_end + 1)
    bindings = _bindings(words, groups, field_keys)
    if not bindings:
        return text
    scope_at, scope_end = _scope_ends(words)
    constants = {}
    for i, name in bindings.items():
        if i > 0 and words[i - 1] == "local" and (value := _initializer(words, i, constants)):
            end, literal = value
            constants[name] = (end, scope_end[scope_at[i]], literal)
    replacements = []
    for i, token in enumerate(tokens):
        if ((value := constants.get(token.text)) and value[0] <= i < value[1]
                and i + 1 not in field_keys and words[i - 1:i] not in (["."], [":"])):
            replacements.append((token.start, token.end, value[2]))
    return _apply_spans(text, 0, len(text), replacements) if replacements else text


def _link(page_id, location, line, kind, value, method):
    if kind == "address":
        address = _safe_target(value)
        if len(address) != 3:
            return None
        target = dict(kind=kind, **address)
        relation = "read" if method == "read" else "write"
    elif kind in ("point", "widget", "page") and (identifier := _safe_target(value)):
        target = dict(kind=kind, id=identifier)
        if kind == "widget":
            target["pageId"] = page_id
        relation = {"readByID": "read", "writeByID": "write"}.get(
            method, "navigate" if kind == "page" and method != "listviewSetUICode" else "uses")
    else:
        return None
    return dict(source=dict(kind="page", id=page_id), target=target, relation=relation,
                pathComponents=list(location), line=line)


def _collect(script, page_id, links, reviews):
    groups = {}

    def review(code, line):
        row = groups.setdefault(code, dict(code=code, count=0, lines=[], pathComponents=list(script.location)))
        row["count"] += 1
        if len(row["lines"]) < 3 and line not in row["lines"]:
            row["lines"].append(line)

    text = _text(script.raw)
    if text is None:
        review("luaEncoding", 1)
    else:
        original = [row[:4] for row in _links(text)]
        inferred_text = text if any(kind == "host" for _, kind, _, _ in original) else _resolve_locals(text)
        inferred = Counter()
        if inferred_text != text:
            # The replacement lexemes occupy the same line, even when a call
            # resolves to several references such as a batch widget update.
            rows = [row[:4] for row in _links(inferred_text)]
            inferred = Counter(rows) - Counter(original)
        else:
            rows = original
        for row in rows:
            line, kind, target, method = row
            optional = kind == "optionalWidget"
            if optional:
                kind = "widget"
            link = _link(page_id, script.location, line, kind, target, method)
            if link is None:
                review(_REVIEW_CODES.get(kind, "luaDynamic" + kind.title()), line)
            else:
                is_inferred = inferred[row] > 0
                if is_inferred:
                    inferred[row] -= 1
                if is_inferred or optional or not script.enabled:
                    link["review"] = True
                links.append(link)
    reviews.extend(groups.values())


def extract(path, kind, doc):
    """Return page script references for one saved file and grouped review items."""
    result = dict(nodes=[], links=[], reviews=[])
    if kind == "page" and isinstance(doc, dict):
        page_id = doc.get("ui_code")
        page_id = page_id if isinstance(page_id, str) else ""
    elif kind == "lua" and isinstance(doc, bytes):
        page_id = ""
    else:
        return result
    file_path = Path(path)
    controls = {file_path: None} if kind == "page" else {}
    for script in _scripts({file_path: doc}, Path(), controls):
        _collect(script, page_id, result["links"], result["reviews"])
    return result
