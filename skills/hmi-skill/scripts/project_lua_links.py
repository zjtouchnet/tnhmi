"""Inspect saved Lua links and prepare reversible literal point ID changes."""

import base64
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
import re

import sequence_cache

from json_delta import DeltaError, _edit_lua
from project_references import _address, _key, point_access, widget_targets, WIDGET_METHODS


_EOL = re.compile(r"\r\n|\r|\n")
_LEXEME = re.compile(r"\s+|--|\[=*\[|\.\.\.?|[A-Za-z_][A-Za-z_0-9]*|[0-9]+|[^\s]")
_LONG_START = re.compile(r"\[(=*)\[")
_SHORT_STRING = re.compile(r'''"(?:[^"\x5c\r\n]|\x5c(?:\r\n|[\s\S]))*"|'(?:[^'\x5c\r\n]|\x5c(?:\r\n|[\s\S]))*' ''', re.X)
_ID = re.compile(r"[\w.:%$@/+#\[\]-]{1,128}")
_LIFECYCLE = (("initScriptBase64", "enable_init_script"),
              ("closeScriptBase64", "enable_end_script"),
              ("userTimerScriptBase64", "enable_user_timer"))
_POINT_METHODS = {"readByID": "read", "writeByID": "write"}
_PAGE_METHODS = {"openDialog", "reOpenDialog", "execDialog"}
_WIDGET_METHODS = (set(WIDGET_METHODS) - {"setWnd"}) | {
    "getUtf8", "getPropUtf8", "getGrid", "getDock", "getGant", "enable", "disable", "setReadOnly",
    "setTextColor", "getCount", "width", "height", "left", "top", "move", "moveNormal", "resize", "play",
    "addBoxString", "resetBox", "setBoxHelp", "addBoxHelp", "selBoxByID", "selBoxByIdx", "selBoxByName",
    "getBoxSelName", "getSelected", "listviewSetHelp", "listviewSetUICode", "unselBox", "setToolTip",
    "setInfoType", "appendText", "move2End",
}
_CONTROL_ACTIONS = {"control.update", "control.setFont", "action.control.set_value",
                    "action.control.show", "action.control.hide", "action.control.enable",
                    "action.control.disable", "action.control.set_read_only",
                    "action.control.set_text_color", "action.control.set_background_color",
                    "action.control.set_font"}


@dataclass(frozen=True)
class Token:
    text: str
    start: int
    end: int


@dataclass(frozen=True)
class Script:
    path: Path
    raw: bytes | None
    controls: Counter | None
    location: tuple = ()
    encoded: str | None = None
    enabled: bool = True


def _tokens(text):
    """Lex with character offsets. Comments and string bodies never produce calls."""
    tokens = []
    position = 0
    while position < len(text):
        match = _LEXEME.match(text, position)
        word, end = match[0], match.end()
        comment = word == "--"
        long_start = _LONG_START.match(text, end if comment else position) if comment or word[0] == "[" else None
        if long_start:
            closing = "]" + long_start[1] + "]"
            end = text.find(closing, long_start.end())
            if end == -1:
                return None
            end += len(closing)
        elif comment:
            newline = _EOL.search(text, end)
            end = newline.start() if newline else len(text)
        elif word in ("'", '"'):
            quoted = _SHORT_STRING.match(text, position)
            if quoted is None:
                return None
            end = quoted.end()
        if not comment and not word.isspace():
            tokens.append(Token(text[position:end], position, end))
        position = end
    return tokens


def _groups(words):
    """Index argument and table boundaries once, including nested expressions."""
    stack, groups = [], {}
    closing = {")": "(", "}": "{", "]": "["}
    for index, word in enumerate(words):
        if word in closing.values():
            stack.append((word, [index]))
        elif stack and (word == "," or word == ";" and stack[-1][0] == "{"):
            stack[-1][1].append(index)
        elif word in closing:
            if not stack or stack[-1][0] != closing[word]:
                return None
            opening, edges = stack.pop()
            ranges = [(start+1, end) for start, end in zip(edges, edges[1:]+[index])]
            if ranges[-1][0] == ranges[-1][1] and (len(ranges) == 1 or opening == "{"):
                ranges.pop()
            if any(start == end for start, end in ranges):
                return None
            groups[edges[0]] = (index, ranges)
    return None if stack else groups


def _literal(words, span):
    if span is None or span[1] != span[0] + 1:
        return None
    word = words[span[0]]
    if word.startswith(("'", '"')) and "\\" not in word:
        return word[1:-1]
    if word.isascii() and word.isdecimal():
        return word.lstrip("0") or "0"
    return None


def _table(words, groups, span):
    if not span or words[span[0]] != "{" or groups[span[0]][0] != span[1]-1:
        return None
    return groups[span[0]][1]


def _fields(words, groups, span):
    fields = {}
    for start, end in _table(words, groups, span) or ():
        if start+2 < end and words[start+1] == "=" and words[start].isidentifier():
            key, offset = words[start], start+2
        elif start+4 < end and words[start] == "[" and words[start+2:start+4] == ["]", "="]:
            key, offset = _literal(words, (start+1, start+2)), start+4
        else:
            return {}
        if key is None or key in fields:
            return {}
        fields[key] = (offset, end)
    return fields


def _action_links(words, groups, action_span, params_span):
    action = _literal(words, action_span)
    if action is None:
        yield "action", None
        return
    params = _fields(words, groups, params_span)
    target = _literal(words, params.get("target"))
    if action == "page.navigate":
        yield "page", target
    elif action in _CONTROL_ACTIONS:
        yield "widget", target
    elif action == "selection.operate":
        yield "widget", _literal(words, params.get("widgetID"))
    elif action == "control.batchUpdate":
        updates = _table(words, groups, params.get("updates"))
        if updates is None:
            yield "widget", None
        else:
            for update in updates:
                yield "widget", _literal(words, _fields(words, groups, update).get("target"))
    elif action == "variable.write":
        address = _fields(words, groups, params.get("target"))
        yield "address", tuple(_literal(words, address.get(key)) for key in ("deviceId", "segment", "address"))
    elif action == "flow.condition":
        # The runtime can execute nested branches. Report a coverage gap without
        # attempting to infer which branch executes or where it writes.
        yield "action", None


def _tokens_and_groups(text):
    # Local constant inference reads the same lexical stream immediately
    # after link discovery. Retain at most two small streams per command.
    if sequence_cache.active() and len(text) <= 128 * 1024:
        return sequence_cache.memo("lua-tokens", text, lambda: _parse_groups(text), limit=2)
    return _parse_groups(text)


def _parse_groups(text):
    if "\x00" in text or text.startswith("\x1b"):
        return None
    tokens = _tokens(text)
    if tokens is None:
        return None
    words = [token.text for token in tokens]
    groups = _groups(words)
    return None if groups is None else (tokens, words, groups)


def _links(text):
    # Cache syntactic references only. Each caller must still resolve them
    # against the current device, page and control definitions.
    if sequence_cache.active() and len(text) <= 256 * 1024:
        key = sequence_cache.document_key(text)
        yield from sequence_cache.memo("lua-links", key, lambda: tuple(_scan_links(text)), limit=512)
    else:
        yield from _scan_links(text)


def _scan_links(text):
    parsed = _tokens_and_groups(text)
    if parsed is None:
        yield 1, "syntax", None, None, None
        return
    tokens, words, groups = parsed
    lines = [match.end() for match in _EOL.finditer(text)]
    ui_uses, optional_widgets, scope = [], set(), 0
    for i, word in enumerate(words):
        if word in ("function", "if", "do", "repeat"):
            scope += 1
        elif word in ("end", "until"):
            scope = max(0, scope-1)
        elif word == "ui" and (i == 0 or words[i-1] not in (".", ":")):
            ui_uses.append(i)
            if scope:
                optional_widgets.add(i)
    # A bare use may alias, pass, parameterize or reassign the host. Keep those
    # chunks out of automatic edits, since the identity of `ui` is no longer proven.
    ui_indirect = next((i for i in ui_uses if words[i-1:i] == ["function"] or words[i+1:i+2] != [":"]), None)
    if ui_indirect is None:
        ui_indirect = next((i for i in range(2, len(words))
                            if words[i] == "ui" and words[i-1] == "." and words[i-2] in ("_G", "_ENV")), None)
    if ui_indirect is not None:
        yield bisect_right(lines, tokens[ui_indirect].start)+1, "host", None, None, None
        return
    for i in ui_uses:
        if i+3 >= len(words):
            continue
        method = words[i+2]
        line = bisect_right(lines, tokens[i].start)+1
        widget_kind = "optionalWidget" if i in optional_widgets else "widget"
        if words[i+3] == "(":
            _, arguments = groups[i+3]
        else:
            arguments = []  # Bare arguments and other call forms require review.
        spans = (arguments+[None]*3)[:3]
        values = tuple(_literal(words, span) for span in spans)
        if method in _POINT_METHODS:
            expected = 1 if method == "readByID" else 2
            value = values[0] if len(arguments) == expected else None
            first = spans[0]
            literal = tokens[first[0]] if value is not None and words[first[0]].startswith(("'", '"')) else None
            anchor = (tokens[i].start, tokens[first[1]].end) if literal else None
            yield line, "point", value, method, (literal, anchor) if literal else None
        elif method in ("read", "write"):
            yield line, "address", values, method, None
        elif method in _PAGE_METHODS:
            yield line, "page", values[0], method, None
        elif method in _WIDGET_METHODS:
            targets = sorted(widget_targets(method, values[0])) if values[0] is not None else [None]
            for target in targets:
                yield line, widget_kind, target, method, None
            if method == "listviewSetUICode":
                yield line, "page", values[1], method, None
        elif method == "executeAction":
            for kind, target in _action_links(words, groups, spans[0], spans[1]):
                yield line, widget_kind if kind == "widget" else kind, target, method, None
        elif method == "executeActions":
            steps = _table(words, groups, spans[0])
            if not steps:
                if steps is None:
                    yield line, "action", None, method, None
                continue
            for step in steps:
                fields = _fields(words, groups, step)
                for kind, target in _action_links(words, groups, fields.get("actionType"), fields.get("parameters")):
                    yield line, widget_kind if kind == "widget" else kind, target, method, None


def _items(value):
    return value if isinstance(value, list) else ()


def _project(documents, root, devices_dir):
    points, pages = defaultdict(list), Counter()
    devices, controls = {"0"}, {}
    for path, data in documents.items():
        if not isinstance(data, dict) or not path.is_relative_to(root):
            continue
        suffix = path.suffix.lower()
        if suffix == ".json" and path.parent == devices_dir and data.get("deviceId") is not None:
            device = data["deviceId"]
            devices.add(_key(device))
            for point in _items(data.get("points")):
                if isinstance(point, dict) and _key(point.get("pointId")):
                    points[_key(point["pointId"])].append((device, data.get("enabled") is not False, point))
        elif suffix == ".tui" and data.get("ui_code"):
            pages[_key(data["ui_code"])] += 1
            controls[path] = Counter(_key(widget.get("widgetId")) for widget in _items(data.get("widgets"))
                                     if isinstance(widget, dict) and widget.get("widgetId"))
    return points, pages, devices, controls


def _scripts(documents, root, controls):
    for path, data in sorted(documents.items()):
        if not path.is_relative_to(root):
            continue
        if path.suffix.lower() == ".lua" and isinstance(data, bytes):
            yield Script(path, data, controls.get(path.with_suffix(".tui")))
        if path not in controls or not isinstance(data.get("lifecycle"), dict):
            continue
        lifecycle = data["lifecycle"]
        for field, flag in _LIFECYCLE:
            encoded = lifecycle.get(field)
            if encoded is None or encoded == "":
                continue
            try:
                raw = base64.b64decode(encoded.strip(), validate=True)
            except (ValueError, AttributeError, TypeError):
                raw = None
            yield Script(path, raw, controls[path], ("lifecycle", field), encoded, lifecycle.get(flag) is True)


def _safe_target(value):
    if isinstance(value, tuple):
        return {key: part for key, part in zip(("deviceId", "segment", "address"), map(_safe_target, value)) if part}
    return value if isinstance(value, str) and _ID.fullmatch(value) else ""


def _finding(script, root, code, line, target=None, severity="review"):
    return dict(code=code, severity=severity if script.enabled else "review",
                path=script.path.relative_to(root).as_posix(), pathComponents=list(script.location),
                target=_safe_target(target), line=line)


def _text(raw):
    try:
        return raw.decode("utf-8-sig") if raw is not None else None
    except UnicodeDecodeError:
        return None


def scan(documents, manifest_path, devices_dir):
    """Return definite broken links and cases that need human review."""
    root = manifest_path.parent
    points, pages, devices, controls = _project(documents, root, devices_dir)
    findings = []
    for script in _scripts(documents, root, controls):
        text = _text(script.raw)
        if text is None:
            findings.append(_finding(script, root, "luaEncoding", 1))
            continue
        for line, kind, target, _, _ in _links(text):
            severity = "review"
            optional_widget = kind == "optionalWidget"
            if optional_widget:
                kind = "widget"
            if kind in ("syntax", "host", "action"):
                code = {"syntax": "luaSyntaxReview", "host": "luaHostReview", "action": "luaDynamicAction"}[kind]
            elif kind == "address":
                if all(target) and _key(target[0]) in devices:
                    continue
                code = "luaAddressReview"  # A native address need not be registered as a point.
            elif target is None:
                code = "luaDynamic" + kind.title()
            else:
                index = {"point": points, "widget": script.controls, "page": pages}[kind]
                key = _key(target)
                if index is None:
                    code = "luaWidgetScopeReview"
                else:
                    found = len(index.get(key, ())) if kind == "point" else index[key]
                    if found == 1:
                        continue
                    if found > 1:
                        code = "lua" + kind.title() + "Ambiguous"
                    elif optional_widget:
                        code = "luaWidgetConditionalReview"
                    elif kind == "page" and key.startswith("sys_"):
                        code = "luaPageScopeReview"
                    else:
                        code = "lua" + kind.title() + "Missing"
                        severity = "error"
            findings.append(_finding(script, root, code, line, target, severity))
    return findings


def _apply_spans(text, start, end, replacements):
    fragments, position = [], start
    for left, right, value in replacements:
        fragments.extend((text[position:left], value))
        position = right
    return "".join((*fragments, text[position:end]))


def _address_key(values):
    device, segment, address = map(_key, values)
    if re.fullmatch(r"[0-9]{1,20}", address) or (device == "0" and re.fullmatch(r"[0-9]{1,20}\.[0-9]{1,2}", address)):
        address = ".".join(part.lstrip("0") or "0" for part in address.split("."))
    return device, segment, address


def _lua_edits(raw, text, candidates):
    spans = [(token.start, token.end, value) for token, _, value in candidates]
    spans.sort()
    updated = _apply_spans(text, 0, len(text), spans)
    encoding = "utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8"
    expected = updated.encode(encoding)

    def prepare(start, end, replacements):
        return dict(op="replaceText", oldText=text[start:end], newText=_apply_spans(text, start, end, replacements))

    def reversible(edits):
        try:
            result = _edit_lua(raw, edits)
            inverse = [dict(edit, oldText=edit["newText"], newText=edit["oldText"]) for edit in edits]
            return result == expected and _edit_lua(result, inverse) == raw
        except DeltaError:
            return False

    if len(candidates) <= 256:
        edits = [prepare(*anchor, [(token.start, token.end, value)]) for token, anchor, value in candidates]
        if reversible(edits):
            return edits
    # Repeated occurrences can share a single anchor. Expand towards whole
    # surrounding lines only when the shorter fragment cannot be reversed.
    start, end = min(anchor[0] for _, anchor, _ in candidates), max(anchor[1] for _, anchor, _ in candidates)
    boundaries = [0, *(match.end() for match in _EOL.finditer(text)), len(text)]
    left, right = bisect_right(boundaries, start)-1, bisect_right(boundaries, end-1)
    contexts = [(start, end)]
    contexts.extend((boundaries[max(0, left-n)], boundaries[min(len(boundaries)-1, right+n)]) for n in (0, 1, 2, 4))
    for start, end in contexts:
        if end-start <= 16384 and reversible(edits := [prepare(start, end, spans)]):
            return edits
    return None


def plan(documents, manifest_path, devices_dir, mapping, *, used=None):
    """Prepare changes for direct quoted `ui:readByID`/`ui:writeByID` targets."""
    root = manifest_path.parent
    points, _, _, controls = _project(documents, root, devices_dir)
    mapping = {_key(old): (old, new) for old, new in mapping.items() if _key(old) != _key(new)}
    mapped_addresses = [_address_key(_address(device, point)) for old in mapping for device, _, point in points.get(old, ())]
    edits, reviews = {}, []
    if not mapping:
        return edits, reviews
    for script in _scripts(documents, root, controls):
        def review(code, line, target=None):
            reviews.append(_finding(script, root, code, line, target))

        text = _text(script.raw)
        if text is None:
            review("luaEncoding", 1)
            continue
        candidates, script_used = [], set()
        for line, kind, target, method, change in _links(text):
            if kind in ("syntax", "host", "action"):
                review({"syntax": "luaSyntaxReview", "host": "luaHostReview", "action": "luaDynamicAction"}[kind], line)
            elif kind == "address":
                known = _address_key(target)
                if any(all(not value or value == part for value, part in zip(known, address)) for address in mapped_addresses):
                    review("luaAddressReview", line, target)
            elif kind == "point":
                key = _key(target)
                if target is None:
                    review("luaDynamicPoint", line)
                elif key in mapping:
                    source, destination = mapping[key]
                    source_matches, destination_matches = points.get(key, ()), points.get(_key(destination), ())
                    if script.controls is None:
                        review("luaUnpairedScript", line, target)
                    elif change is None or not _safe_target(destination):
                        review("luaPointLiteralReview", line, target)
                    elif len(source_matches) != 1 or len(destination_matches) != 1:
                        review("luaPointMappingReview", line, target)
                    elif any(not enabled or point_access(point) not in (_POINT_METHODS[method], "readWrite")
                             for _, enabled, point in (source_matches[0], destination_matches[0])):
                        review("luaPointAccessReview", line, target)
                    else:
                        token, anchor = change
                        candidates.append((token, anchor, token.text[0]+destination+token.text[-1]))
                        script_used.add(source)
        if not candidates:
            continue
        if script.location:
            spans = sorted((token.start, token.end, value) for token, _, value in candidates)
            data = _apply_spans(text, 0, len(text), spans)
            encoding = "utf-8-sig" if script.raw.startswith(b"\xef\xbb\xbf") else "utf-8"
            new_value = base64.b64encode(data.encode(encoding)).decode("ascii")
            edits.setdefault(script.path, []).append(dict(op="replace", pathComponents=list(script.location),
                                                         oldValue=script.encoded, newValue=new_value))
        else:
            replacements = _lua_edits(script.raw, text, candidates)
            if replacements:
                edits[script.path] = replacements
            else:
                review("luaAnchorReview", 1)
                continue
        if used is not None:
            used.update(script_used)
    return edits, reviews
