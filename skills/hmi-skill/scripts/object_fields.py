"""Reviewable scalar fields for edits to existing native HMI objects."""

from dataclasses import dataclass
import re
import sys
from typing import Callable

import hmi_tasks as io
from json_delta import _typed_equal


_MISSING = object()
_PREVIEW_LENGTH = 160
_INVALID_TEXT = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ud800-\udfff]")
_COLOR = re.compile(r"#(?:[0-9a-f]{3}|[0-9a-f]{6}|[0-9a-f]{8})|transparent", re.I | re.ASCII)

# Only controls whose top-level props.text is a static caption. Input and
# code editors can store password values and executable code in props.text.
_CAPTION_WIDGETS = frozenset({
    "label", "button", "checkbox", "radiobutton", "group", "function_key",
    "set_bit", "set_word", "combo_button",
})


@dataclass(frozen=True)
class _Field:
    path: tuple[str, ...]
    value_type: str
    accepts: Callable[[object], bool] | None = None


def _field(key, value_type="string", accepts=None):
    path = (key,) if isinstance(key, str) else key
    return _Field(path, value_type, accepts)


def _name(value):
    return bool(value) and _title(value)


def _title(value):
    return len(value) <= 256 and value == value.strip() and not any(
        char in value for char in "\r\n\t")


def _text(value):
    return len(value) <= 4096


_FIELDS = {
    "project": {
        "id": _field("projectId"), "name": _field("name"),
        "displayName": _field("displayName", accepts=_name),
    },
    "page": {
        "id": _field("ui_code"), "displayName": _field("displayName", accepts=_name),
        "width": _field("pageWidth", "number", lambda value: 20 <= value <= 20000),
        "height": _field("pageHeight", "number", lambda value: 20 <= value <= 20000),
        "windowTitleText": _field("windowTitleText", accepts=_title),
        "backgroundColor": _field("backgroundColor", accepts=lambda value: bool(_COLOR.fullmatch(value))),
        "backgroundOpacity": _field("backgroundOpacity", "number", lambda value: 0 <= value <= 1),
    },
    "widget": {
        "id": _field("widgetId"), "widgetType": _field("widgetType"),
        "displayName": _field("displayName", accepts=_name),
        "text": _field(("props", "text"), accepts=_text),
        # Bound coordinates to the native maximum page size and the editor's layer range.
        "x": _field("x", "number", lambda value: -20000 <= value <= 20000),
        "y": _field("y", "number", lambda value: -20000 <= value <= 20000),
        "z": _field("z", "number", lambda value: -9999 <= value <= 9999),
        "width": _field("width", "number", lambda value: 0 < value <= 16384),
        "height": _field("height", "number", lambda value: 0 < value <= 16384),
        "enabled": _field("enabled", "boolean"), "visible": _field("visible", "boolean"),
        "locked": _field("locked", "boolean"), "readOnly": _field("readOnly", "boolean"),
    },
    "device": {
        "id": _field("deviceId"), "displayName": _field("displayName", accepts=_name),
        "enabled": _field("enabled", "boolean"),
    },
    "point": {
        # A point rename must also reconcile var_name and member names.
        "id": _field("pointId"), "name": _field("name"),
        "displayName": _field("displayName", accepts=_name),
        "description": _field("description", accepts=_text),
    },
    "alarm": {
        "id": _field("eventId"), "name": _field("name", accepts=_name),
        "message": _field("message", accepts=_text), "enabled": _field("enabled", "boolean"),
    },
    "history": {
        "id": _field("groupId"), "name": _field("name", accepts=_name),
        "enabled": _field("enabled", "boolean"),
    },
    "pid": {
        # Native validation requires a unique name across all PID loops.
        "id": _field("id"), "name": _field("name"),
        "description": _field("description", accepts=_text),
        "enabled": _field("enabled", "boolean"),
    },
    "recipe": {
        "id": _field("recipeId"), "description": _field("description", accepts=_text),
    },
}


def _well_typed(value, value_type):
    if value_type == "string":
        return type(value) is str and not _INVALID_TEXT.search(value)
    if value_type == "number":
        return type(value) in (int, float) and -sys.float_info.max <= value <= sys.float_info.max
    return type(value) is bool


def _eligible_fields(kind, obj):
    if not isinstance(kind, str) or not isinstance(obj, dict):
        return
    device_id = obj.get("deviceId") if kind == "device" else None
    # The Local HMI device uses its fixed native name regardless of the sidecar.
    local_device = (type(device_id) is int and device_id == 0) or (
        isinstance(device_id, str) and device_id.strip().casefold() in {"0", "local_hmi"})
    for name, spec in _FIELDS.get(kind, {}).items():
        if kind == "widget" and name == "text":
            widget_type = obj.get("widgetType")
            if not isinstance(widget_type, str) or widget_type not in _CAPTION_WIDGETS:
                continue
            props = obj.get("props")
            mode = props.get("inputMode") if isinstance(props, dict) else None
            if isinstance(mode, str) and mode.strip().casefold() == "password":
                continue
        old = obj
        for part in spec.path:
            old = old.get(part, _MISSING) if isinstance(old, dict) else _MISSING
        if _well_typed(old, spec.value_type):
            writable = spec.accepts is not None and not local_device
            yield name, spec, old, writable


def describe(kind, obj) -> dict:
    """Describe allowlisted, existing native fields with bounded value previews."""
    fields = {}
    for name, spec, old, writable in _eligible_fields(kind, obj):
        field = dict(pathComponents=list(spec.path), type=spec.value_type, writable=writable, value=old)
        if isinstance(old, str) and len(old) > _PREVIEW_LENGTH:
            field.update(value=old[:_PREVIEW_LENGTH - 1] + "…", truncated=True)
        fields[name] = field
    return fields


def validate(kind, obj, field, value, *, allow_unchanged=False) -> list:
    """Return the path for an admissible replacement, without changing the object."""
    for name, spec, old, writable in _eligible_fields(kind, obj):
        if type(field) is not str or field != name:
            continue
        if not writable:
            raise io.TaskError("read_only_field", "The object field is read-only")
        if not _well_typed(value, spec.value_type) or not spec.accepts(value):
            raise io.TaskError("invalid_field_value", "The replacement is invalid for this object field")
        if not allow_unchanged and _typed_equal(old, value):
            raise io.TaskError("unchanged_field", "The object field already has the requested value")
        return list(spec.path)
    raise io.TaskError("unknown_field", "The field is unavailable for this object")
