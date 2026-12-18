"""Shared offline discovery and delta checks for native 2D control animations."""
from functools import lru_cache
import json
import math
from pathlib import Path


GUIDE = "references/pages/animations.md"
MARKERS = {"visibleCondition": "visible", "blinkCondition": "blink", "colorCondition": "color",
           "horizontalMoveCondition": "translate", "verticalMoveCondition": "translate",
           "disableCondition": None, "stateExpr": None}


@lru_cache(maxsize=1)
def catalog():
    source = Path(__file__).resolve().parents[1] / "catalogs/controls/animations.json"
    return json.loads(source.read_text(encoding="utf-8-sig"))


def profile(kind):
    data = catalog()
    if kind not in data["controls"]:
        raise ValueError(f"No published animation capability for {kind}")
    return data["profiles"][data["controls"][kind]]


def route(kind, name):
    if kind == "scene3d":
        return "Use references/project/scene3d-draft.md for model/node actions and animation playback."
    if name == "disableCondition":
        return "Use page Lua ui:disable(cid) and ui:enable(cid), preserving access checks."
    if name == "stateExpr":
        return "Check the control's read binding and native state mapping. Do not invent an expression property."
    key = MARKERS.get(name)
    if key in profile(kind):
        direction = {"horizontalMoveCondition": "horizontal", "verticalMoveCondition": "vertical"}.get(name)
        return "Use props.animations." + key + (", params.movementType=" + direction if direction else "")
    if key == "visible":
        return "No native visible animation. Check page Lua ui:show(cid) and ui:hide(cid)."
    if key == "translate":
        return "No native translate animation. Check page Lua ui:move(cid, x, y) in page coordinates."
    return "No matching native animation for this control. Check its dedicated properties or choose another control."


def discover(kind, queries):
    """Keep ordinary results small. Only an exact animation request expands its schema."""
    keys = profile(kind)
    result = {"types": list(keys), "reference": GUIDE if kind != "scene3d" else "references/project/scene3d-draft.md"}
    if "color" in keys:
        result["colorTargets"] = keys["color"]["properties"]["params"]["properties"]["target"]["enum"]
    for query in queries:
        path = query.casefold().removeprefix("props.")
        marker = next((name for name in MARKERS if name.casefold() == path), None)
        if marker:
            result.setdefault("doNotWrite", {})[marker] = route(kind, marker)
        if path.startswith("animations."):
            key = path.removeprefix("animations.")
            if key in keys:
                result.setdefault("definitions", {})[key] = keys[key]
            else:
                result.setdefault("unsupported", []).append(key)
    return result


def _check(value, schema, path):
    kind = schema["type"]
    valid = {"object": type(value) is dict, "array": type(value) is list, "string": type(value) is str,
             "boolean": type(value) is bool, "integer": type(value) is int,
             "number": type(value) is int or (type(value) is float and math.isfinite(value))}
    if not valid[kind]:
        raise ValueError(f"{path} requires {kind}")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{path} must be one of {schema['enum']}")
    if kind == "object":
        for key in schema.get("required", []):
            if key not in value:
                raise ValueError(f"{path} requires {key}")
        for key, child in value.items():
            if key in schema["properties"]:
                _check(child, schema["properties"][key], path + "." + key)
            elif schema.get("additionalProperties") is False:
                raise ValueError(f"Unknown field {path}.{key}")
    elif kind == "array":
        if len(value) < schema.get("minItems", 0) or len(value) > schema.get("maxItems", len(value)):
            raise ValueError(f"Invalid array size for {path}")
        for i, item in enumerate(value):
            _check(item, schema["items"], f"{path}[{i}]")
    elif kind == "string" and len(value.strip()) < schema.get("minLength", 0):
        raise ValueError(f"{path} cannot be blank")
    elif kind in ("number", "integer") and not schema.get("minimum", value) <= value <= schema.get("maximum", value):
        raise ValueError(f"{path} outside published range")


def check_delta(kind, delta, merged):
    if not isinstance(delta, dict):
        raise ValueError("Widget props delta must be an object")
    for name in MARKERS.keys() & delta.keys():
        raise ValueError(f"{name} is a design marker. " + route(kind, name))
    if "animations" not in delta:
        return
    changes = delta["animations"]
    if not isinstance(changes, dict) or not changes:
        raise ValueError("Supply native animation entries by type")
    keys = profile(kind)
    for key, patch in changes.items():
        if key not in keys:
            raise ValueError(f"{kind} does not support animations.{key}. " + route(kind, key))
        if not isinstance(patch, dict) or not patch:
            raise ValueError(f"Expected an animation object for {key}")
        if list(patch) == ["enabled"] and patch["enabled"] is False:
            continue
        item = merged["animations"][key]
        _check(item, keys[key], "animations." + key)
        params = item.get("params", {})
        binding = item.get("binding", {})
        trigger = item.get("trigger", {})
        if binding.get("expressionEnabled") and not binding.get("expression", "").strip():
            raise ValueError(f"{key} needs an expression")
        if trigger.get("type") == "range":
            lo, hi = (float(trigger.get(k, "nan")) for k in ("minimum", "maximum"))
            if not (math.isfinite(lo) and math.isfinite(hi) and lo <= hi):
                raise ValueError(f"{key} requires ordered numeric trigger limits")
        elif trigger and trigger["type"] != "changed" and not trigger.get("value", "").strip():
            raise ValueError(f"{key} requires a trigger value")
        if not item["enabled"]:
            continue
        automatic = params.get("playMode") == "auto"
        if not automatic and not binding:
            raise ValueError(f"{key} requires a readable device binding")
        if params.get("driveMode") in ("position", "continuous") or params.get("animationCategory") == "position":
            if automatic or trigger or params.get("inputMinimum", 0) == params.get("inputMaximum", 100):
                raise ValueError(f"{key} position mapping requires distinct bounds, binding and no trigger")
        if key == "image_switch" and not (params.get("endImageSource") or params.get("imageSource")):
            raise ValueError("image_switch requires an active image")
