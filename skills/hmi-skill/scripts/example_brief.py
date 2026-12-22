"""Compact, read-only selection of reusable controls in packaged examples."""
import argparse
import json
from pathlib import Path


EXAMPLES = Path(__file__).resolve().parents[1] / "assets/examples"


def describe(widget):
    props = widget["props"]
    result = dict(id=widget["widgetId"], type=widget["widgetType"],
                  rect=[widget[k] for k in ("x", "y", "width", "height")])
    for field in ("bcg.commandKey", "themeStyle", "displayStyle", "imageSource"):
        if props.get(field):
            result[field] = props[field]
    if props.get("target.type") == "page":
        for field in ("target.type", "target.ref", "target.openMode"):
            result[field] = props.get(field)
    for field in ("readDevice", "writeDevice"):
        binding = props.get(field) or {}
        if binding.get("enabled"):
            result[field] = {k: binding.get(k) for k in ("deviceId", "segment", "address", "type")}
    if isinstance(props.get("write.algorithm"), dict):
        result["writeMode"] = props["write.algorithm"].get("type")
    frames = props.get("imageStates") or []
    if frames:
        result["frames"] = len(frames)
        if not result.get("imageSource"):
            result["imageSource"] = frames[0].get("imageSource")
    values = props.get("value")
    if isinstance(values, list):
        result["rows"] = len(values)
        if values and isinstance(values[0], dict):
            result["fields"] = list(values[0])[:10]
    options = props.get("pic_options") or {}
    if isinstance(options, dict) and "json-value" in options:
        result["data"] = "json-value"
    return result


def select(example, page, kinds=(), ids=(), offset=0):
    path = EXAMPLES / example / "pages" / (page + ".tui")
    if (not example or not page or any(c in example + page for c in "/\\:")
            or not path.resolve().is_relative_to(EXAMPLES.resolve()) or not path.is_file()):
        raise ValueError("Expected a packaged example and a page ID without extension")
    doc = json.loads(path.read_bytes())
    matched = [w for w in doc["widgets"] if (not ids or w["widgetId"] in ids)
               and (not kinds or w["widgetType"] in kinds or w["props"].get("bcg.commandKey") in kinds)]
    if offset < 0 or offset > len(matched):
        raise ValueError("Invalid offset")
    result = dict(source=path.relative_to(EXAMPLES).as_posix(), total=len(matched),
                  size=[doc["pageWidth"], doc["pageHeight"]], widgets=[])
    for widget in matched[offset:offset+12]:
        item = describe(widget)
        if len(json.dumps(item, ensure_ascii=False).encode("utf8")) > 1024:
            item = dict(id=widget["widgetId"], type=widget["widgetType"], abbreviated=True)
        result["widgets"].append(item)
        if len(json.dumps(result, ensure_ascii=False).encode("utf8")) > 4096:
            result["widgets"].pop()
            if not result["widgets"]:
                raise ValueError("Example widget identity exceeds the output limit")
            break
    end = offset + len(result["widgets"])
    if end < len(matched):
        result["nextOffset"] = end
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("example")
    parser.add_argument("page")
    parser.add_argument("--type", nargs="+", dest="kinds", default=[])
    parser.add_argument("--id", nargs="+", dest="ids", default=[])
    parser.add_argument("--offset", type=int, default=0)
    try:
        print(json.dumps(select(**vars(parser.parse_args())), ensure_ascii=False, separators=(",", ":")))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
