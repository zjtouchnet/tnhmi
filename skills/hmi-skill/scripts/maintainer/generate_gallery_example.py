"""Build the gallery comparison example from the installed system gallery."""
import argparse
import copy
import json
from pathlib import Path
import shutil
import sys

SKILL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILL / "scripts"))
from picture_lookup import Lookup


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    target = args.directory.resolve()
    if target.exists():
        parser.error("Choose a new directory; existing projects are not overwritten")
    sources = read(SKILL / "assets/examples/gallery-state-comparison/example-sources.json")
    try:
        pump, container = Lookup().show_many([sources["pumpPicture"], sources["containerPicture"]])
    except (OSError, ValueError) as error:
        parser.error(str(error))
    for item, widget_type in [(pump, "picture"), (container, "container")]:
        if not item.get("presetComplete") or item.get("recommendedWidgetType") != widget_type:
            parser.error("The installed resource has no complete " + widget_type + " preset: " + item["shortFileName"])
    if len(pump["preset"].get("imageStates", [])) != 5:
        parser.error("The installed pump needs all five registered states for this example")
    shutil.copytree(SKILL / "assets/starter", target)
    project = read(target / "project.tnp")
    project["projectName"] = "GalleryStateComparison"
    save(target / "project.tnp", project)
    page = read(target / "pages/home.tui")
    page["pageWidth"], page["pageHeight"] = 1280, 720
    page["widgets"] = []
    label_defaults = read(SKILL / "catalogs/controls/authoritative/label.json")["defaultProperties"]
    def label(wid, text, x, y, width, size=16):
        props = copy.deepcopy(label_defaults)
        props["text"] = text
        props["textStyle"].update({"size": size, "unit": "px"})
        page["widgets"].append({"widgetId": wid, "widgetType": "label", "displayName": text,
            "x": x, "y": y, "z": 0, "width": width, "height": 32, "props": props})
    label("title", "图库状态与连续液位：配置对照", 24, 16, 1200, 24)
    label("subtitle", "状态编号只对应资源图，不预设运行/停机含义；下方是连续液位。", 24, 60, 1200)
    for i, state in enumerate(pump["preset"]["imageStates"]):
        props = copy.deepcopy(pump["preset"])
        props.pop("insertDefaultSize", None)
        props["value"] = state["value"]
        x = 30 + i * 248
        label("pump_label_" + str(i), "状态 " + str(state["value"]), x, 118, 220)
        page["widgets"].append({"widgetId": "pump_state_" + str(i), "widgetType": "picture",
            "displayName": "Pump state " + str(state["value"]), "x": x, "y": 160,
            "z": 0, "width": 215, "height": 160, "props": props})
    for i, level in enumerate((20, 55, 85)):
        props = copy.deepcopy(container["preset"])
        props.pop("insertDefaultSize", None)
        props.update({"value": level, "maximum": 100, "phase": 0,
                      "showAccessories": True, "showTop": True})
        x = 50 + i * 410
        label("tank_label_" + str(i), str(level) + "% 液位", x, 380, 310)
        page["widgets"].append({"widgetId": "tank_" + str(i), "widgetType": "container",
            "displayName": "Tank " + str(level), "x": x, "y": 422,
            "z": 0, "width": 240, "height": 250, "props": props})
    save(target / "pages/home.tui", page)
    save(target / "example-sources.json", sources)
    print(json.dumps({"success": True, "project": str(target / "project.tnp"),
                      "widgets": len(page["widgets"]), "container": container["picture"]}))


if __name__ == "__main__":
    main()
