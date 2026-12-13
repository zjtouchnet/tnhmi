"""Conservative, offline expansion of a workflow goal and exact text edits."""
import re

from project_changes import Snapshot
from project_facts import _token
from project_references import _key
from workflow_plan import _MAX_REQUEST, _MAX_TASKS


_QUOTES = {'"': '"', "'": "'", "`": "`", "“": "”", "‘": "’", "「": "」", "『": "』"}
_GROUPS = dict(zip("([{（［｛【〔", ")]}）］｝】〕"))
_SEPARATOR = re.compile(r"[;；\r\n]+")
_MARKER = re.compile(r"(?:[-*•][ \t]+|[1-9]\d{0,2}(?:[、)）]|[.．](?!\d))[ \t]*|"
                     r"[(（][1-9]\d{0,2}[)）][ \t]*|[一二三四五六七八九十]+、[ \t]*)")
_FIRST = re.compile(r"(?:请[ \t]*)?先[ \t]*")
_NEXT = re.compile(r"(?:[,，;；][ \t]*(?:\r\n|\r|\n)?|\r\n|\r|\n)[ \t]*(?:然后|接着|再)[ \t]*")
_HEAD = re.compile(r"(?:请[ \t]*)?(?:将|把|修改|改|更新|调整|设置|新增|添加|创建|"
                   r"删除|移除|启用|禁用|检查|核对|查找|确认|配置|验证|测试|导出|生成|移动|"
                   r"(?:页面|控件|点位|设备|报警|趋势|配方|历史)(?=[ \t]))[^\r\n]+")
_CONTEXT = re.compile(
    r"(?:不(?:要|得|能|可|应|许|再|变|改|动|删除|修改)|禁止|请勿|保留|保持|避免|原样|"
    r"只(?:有|许|改|调整|修改|允许)|仅|除非|除外|否则|条件|如果|假如|若|前提|依赖|"
    r"取决于|以便|随后|之后|之前|完成后|上述|前述|刚才|前者|后者|[上下]一[步项]|"
    r"它|其余|其中|其(?:文本|属性|颜色|内容)|同(?:一|样|名)|另一个|"
    r"(?:该|此|这个|那个)(?:控件|页面|对象|点位|按钮|文本|项)|"
    r"\b(?:lua|function|local|return|end|if|then|elseif|else|repeat|until)\b|--|=)",
    re.IGNORECASE,
)
_IMPLICIT = re.compile(r"(?:请[ \t]*)?(?:将|把|修改|调整|更新|设置|改)[ \t]*"
                       r"(?:文本|文字|颜色|字体|大小|名称|内容|样式|属性|值)"
                       r"[ \t]*(?:改|换|设|为|[。.]?$)")
_UNQUOTED_TEXT = re.compile(r"(?:文本|文字|文案|标题|提示语|说明)\s*"
                            r"(?:修改|替换|更新|设置|改|设)(?:为|成)(?![ \t]*\0)")
_TEXT = re.compile(
    r"将页面[ \t]+(?P<page>[^\s]{1,128})[ \t]+的控件[ \t]+(?P<widget>[^\s]{1,128})"
    r"[ \t]+的文本改为[ \t]*(?:“(?P<curly>[^“”\x5c\x00-\x1f\x7f\ud800-\udfff]*)”"
    r'|"(?P<straight>[^"\x5c\x00-\x1f\x7f\ud800-\udfff]*)")[ \t]*[。.]?'
)


def _visible(text: str) -> str | None:
    """Mask grouped literal text while retaining the offsets of separators."""
    stack, quote, escaped = [], "", False
    visible = []
    for char in text:
        if quote:
            visible.append("\0")
            if escaped:
                escaped = False
            elif char == quote:
                quote = ""
            elif char == "\\" and quote in {'"', "'"}:
                escaped = True
        elif char in _QUOTES:
            quote = _QUOTES[char]
            visible.append("\0")
        elif char in _QUOTES.values():
            return None
        elif char in _GROUPS:
            stack.append(_GROUPS[char])
            visible.append("\0")
        elif char in _GROUPS.values():
            if not stack or char != stack.pop():
                return None
            visible.append("\0")
        else:
            visible.append("\0" if stack else char)
    if not stack and not quote:
        return "".join(visible)
    return None


def _parts(text, start, separators):
    parts = []
    for separator in separators:
        part = text[start:separator.start()].strip()
        if part:
            parts.append(part)
        start = separator.end()
    tail = text[start:].strip()
    if tail:
        parts.append(tail)
    return parts


def _explicit(part, *, ordered=False):
    if _TEXT.fullmatch(part):
        return True
    visible = _visible(part)
    return (visible and _HEAD.match(visible) and not _CONTEXT.search(visible)
            and not _IMPLICIT.match(visible) and not _UNQUOTED_TEXT.search(visible)
            and (not ordered or not _SEPARATOR.search(visible)))


def expand(goal: str) -> list[dict]:
    """Split only self-contained list entries or an explicit sequence."""
    if not isinstance(goal, str) or len(goal) > _MAX_REQUEST * _MAX_TASKS:
        raise ValueError("Invalid or oversized workflow goal")
    goal = goal.strip()
    if not goal or any(ord(c) < 32 and c not in "\r\n\t" for c in goal):
        raise ValueError("Use a nonempty workflow goal without control characters")

    parts, ordered = [goal], False
    visible = _visible(goal)
    if visible is not None and "```" not in goal:
        first = _FIRST.match(visible)
        if first:
            separators = list(_NEXT.finditer(visible, first.end()))
            steps = _parts(goal, first.end(), separators)
            if (separators and len(steps) == len(separators) + 1
                    and all(_explicit(step, ordered=True) for step in steps)):
                parts, ordered = steps, True
        else:
            entries = _parts(goal, 0, _SEPARATOR.finditer(visible))
            marks = [_MARKER.match(entry) for entry in entries]
            if all(marks):
                entries = [entry[mark.end():].strip() for entry, mark in zip(entries, marks)]
            if len(entries) > 1 and all(_explicit(entry) for entry in entries):
                parts = entries

    if len(parts) > _MAX_TASKS or any(len(part) > _MAX_REQUEST for part in parts):
        raise ValueError("Use at most 64 workflow tasks of at most 2048 characters each")
    return [dict(id=f"task{index}", request=part,
                 dependsOn=[f"task{index - 1}"] if ordered and index > 1 else [])
            for index, part in enumerate(parts, 1)]


def auto_task(snapshot: Snapshot, task: dict) -> dict | None:
    """Propose a scalar replacement only when both native IDs match exactly."""
    request = task.get("request")
    if not isinstance(request, str) or len(request) > _MAX_REQUEST:
        return None
    match = _TEXT.fullmatch(request.strip())
    if not match:
        return None
    page_id, widget_id, curly, straight = match.groups()
    if _token(page_id) != page_id or _token(widget_id) != widget_id:
        return None

    _, _, pages, _ = snapshot.inventory
    page_matches = [(path, doc) for path, doc in snapshot.documents.items()
                    if path.is_relative_to(pages) and path.suffix.lower() == ".tui"
                    and isinstance(doc, dict) and _key(_token(doc.get("ui_code"))) == _key(page_id)]
    if len(page_matches) != 1:
        return None
    path, page = page_matches[0]
    widgets = page.get("widgets")
    if page.get("ui_code") != page_id or not isinstance(widgets, list) or not all(
        isinstance(widget, dict) for widget in widgets
    ):
        return None
    widget_matches = [(index, widget) for index, widget in enumerate(widgets)
                      if _key(_token(widget.get("widgetId"))) == _key(widget_id)]
    if len(widget_matches) != 1:
        return None
    index, widget = widget_matches[0]
    props = widget.get("props")
    if (widget.get("widgetId") != widget_id or not _token(widget.get("widgetType"))
            or not isinstance(props, dict) or not isinstance(props.get("text"), str)):
        return None

    old, new = props["text"], curly if curly is not None else straight
    if old == new:
        return None  # The native replace operation rejects a no-op.
    change = dict(op="replace", pathComponents=["widgets", index, "props", "text"],
                  oldValue=old, newValue=new)
    file = dict(path=path.relative_to(snapshot.root).as_posix(), expectedSha256=snapshot.hashes[path],
                changes=[change])
    check = dict(kind="widget", pageId=page_id, widgetId=widget_id, pathComponents=["props", "text"],
                 equals=new)
    return dict(files=[file], checks=[check], acceptance=[check], resolved=True)
