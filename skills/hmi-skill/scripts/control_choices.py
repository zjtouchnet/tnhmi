"""Narrow switch or feedback artwork by intent, then verify the registered SVG groups."""
import argparse
import json
import re
import sys
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "assets/ui-style"
ALIASES = {
    "切换开关": "界面切换", "switch": "界面切换", "切换switch": "界面切换", "toggle": "界面切换",
    "toggleswitch": "界面切换", "界面开关": "界面切换", "切换": "界面切换",
    "开关": "界面切换", "滑块": "界面切换", "滑块开关": "界面切换", "切换按钮": "界面切换",
    "切换式开关": "界面切换", "切换风格": "界面切换", "切换风格开关": "界面切换",
    "切换式": "界面切换", "滑块式开关": "界面切换", "切换式按钮": "界面切换",
    "滑动切换": "界面切换", "滑动切换开关": "界面切换", "胶囊开关": "界面切换",
    "滑动开关": "界面切换", "标准开关": "界面切换", "开关按钮": "界面切换",
    "内置开关": "界面切换", "内置切换开关": "界面切换", "switchgauge": "界面切换",
    "蘑菇头": "急停反馈", "蘑菇头按钮": "急停反馈", "蘑菇头急停": "急停反馈",
    "蘑菇头急停按钮": "急停反馈", "急停蘑菇头": "急停反馈", "急停开关": "急停反馈",
    "深护圈圆键": "深护圈按钮", "深护圈圆形按钮": "深护圈按钮",
    "rocker": "翘板开关", "摇臂开关": "翘板开关", "翘板": "翘板开关", "船型开关": "翘板开关",
    "拨杆开关": "拨动开关", "拨杆": "拨动开关", "滑轨": "机械滑动开关", "滑轨开关": "机械滑动开关",
    "旋转开关": "旋钮", "旋钮开关": "旋钮", "旋转选择开关": "旋钮", "rotary": "旋钮",
    "钥匙选择开关": "钥匙开关", "keyselector": "钥匙开关", "旋转编码器": "编码器",
    "琴键式拨码开关": "琴键拨码", "侧拨": "琴键拨码", "滑动式拨码开关": "滑动拨码",
    "顶拨": "滑动拨码", "拨码开关": "拨码", "dip": "拨码", "dip开关": "拨码", "dipswitch": "拨码",
    "单选": "单选按钮", "radio": "单选按钮", "joystick": "摇杆", "操作杆": "摇杆",
    "脚踏": "脚踏开关", "踏板": "脚踏开关", "拉绳": "拉绳开关", "拨轮": "增减拨轮",
    "按钮盒": "按钮站", "悬挂站": "按钮站", "jog": "点动按钮", "点动": "点动按钮",
    "状态灯": "指示灯", "运行指示灯": "指示灯", "indicator": "指示灯", "lamp": "指示灯",
    "报警灯": "警示灯", "三色灯": "信号塔", "三色报警灯": "信号塔", "塔灯": "信号塔",
    "急停状态": "急停反馈", "急停按钮": "急停反馈", "急停": "急停反馈",
    "行程开关": "限位开关", "门磁": "门磁开关",
}
NUMBERS = dict(zip("一二三四五六七八九十", range(1, 11)), 两=2, 十二=12, 十六=16)
DIMENSION = re.compile(r"([0-9]+|[一二两三四五六七八九十]+)(档|挡|位|路|通道|键|向|bit|position)")
STYLES = {"平面": "平面", "扁平": "平面", "flat": "平面", "实体": "实体", "拟物": "实体",
          "physical": "实体", "立体": "实体"}


@lru_cache(maxsize=1)
def catalog():
    rows = []
    for name, role in (("switch", "控制"), ("indicator", "只读反馈")):
        data = json.loads((ROOT / (name + "-choices.json")).read_bytes())
        for family, choices in data.items():
            rows.extend(dict(item, family=family, role=role) for item in choices)
    return rows


NATIVE_SWITCH = dict(id="switch-gauge", widgetType="switch-gauge", family="界面切换",
                     role="控制", positions=2, example="flat_2")


def select(query):
    """None means outside the guide. An empty list means no compatible choice."""
    text = re.sub(r"[\s-]+", "", query.casefold())
    rows = _select(text.replace("多状态svg", "").replace("svg", "") if not text.endswith(".svg") else text)
    if not rows:
        return rows
    # Page IDs illustrate a position count, never the bit combinations of a DIP switch.
    result = []
    for row in rows:
        if row.get("positions") and row.get("style") and not row.get("example"):
            prefix = "physical" if row["style"] == "实体" else "flat"
            page = f"{prefix}_{row['positions']}"
            if (ROOT.parent / "examples/svg-selector/pages" / (page + ".tui")).is_file():
                row = dict(row, example=page)
        result.append(row)
    return result


def _select(text):
    style = next((prefix for prefix in STYLES if text.startswith(prefix)), "")
    text = text[len(style):].removeprefix("风格") if style else text
    exact = [r for r in catalog() if text in (r["id"].casefold(), r["name"].casefold())]
    if exact:
        return [r for r in exact if not style or r["style"] == STYLES[style]]
    match = DIMENSION.search(text)
    if match:
        text = text[:match.start()] + text[match.end():]
    family = ALIASES.get(text, text)
    if text == "滑动开关" and (STYLES.get(style) == "实体" or match and match[1] not in ("2", "二", "两")):
        family = "机械滑动开关"
    if text == "开关" and (STYLES.get(style) == "实体" or match and match[1] not in ("二", "两", "2")):
        family = "开关"
    if family == "界面切换":
        if not match or match[1] in ("二", "两", "2") and match[2] in ("位", "档", "挡", "position"):
            return [NATIVE_SWITCH]
        return []
    kinds = (family,)
    if text.endswith(("蘑菇头", "蘑菇头按钮", "蘑菇头急停", "蘑菇头急停按钮")):
        for key in ("护圈", "钥匙释放", "金属座", "方座"):
            if text.startswith(key) and not match:
                return [r for r in catalog() if r["family"] == "急停反馈" and r["name"].startswith(key)
                        and (not style or r["style"] == STYLES[style])]
    if family == "拨码":
        kinds = ("滑动拨码", "琴键拨码")
    elif family == "按钮" and style:
        kinds = ("瞬时按钮", "启动按钮", "停止按钮", "点动按钮", "复位按钮")
    elif family in ("开关", "选择开关", "选择器") and (match or style):
        kinds = ("旋钮", "机械滑动开关", "翘板开关", "拨动开关", "编码器")
    elif not any(r["family"] == family for r in catalog()):
        return None
    candidates = [r for r in catalog() if r["family"] in kinds
                  and (not style or r["style"] == STYLES[style])]
    if match:
        raw, unit = match.groups()
        count = int(raw) if raw.isdecimal() else NUMBERS.get(raw)
        if not count:
            return []
        dim = {"键": "keys", "向": "directions", "bit": "bits", "路": "bits", "通道": "bits"}.get(unit, "positions")
        if unit == "位" and family in ("拨码", "琴键拨码", "滑动拨码"):
            dim = "bits"
        candidates = [r for r in candidates if r.get(dim) == count]
        if (not candidates and STYLES.get(style) == "平面" and count in (3, 4)
                and family in ("开关", "选择开关", "选择器") and dim == "positions"):
            # Each key uses two images. Never advertise a fictitious N-frame asset.
            return [dict(r, composition="互斥单选", positions=count,
                         example="flat_" + str(count)) for r in catalog() if r["id"] == "R1"]
    return candidates


def validate(row, item):
    frames = item.get("preset", {}).get("imageStates", [])
    return (item.get("shortFileName") == row["file"] and item.get("presetComplete")
            and len(frames) == row["frames"]
            and len({str(f.get("value")) for f in frames}) == len(frames)
            and all(f.get("useImage") and f.get("imageSource", "").lower().endswith(".svg")
                    and "value" in f for f in frames))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", nargs="?")
    parser.add_argument("--limit", type=int, choices=range(1, 6), default=3)
    args = parser.parse_args()
    if not args.query:
        return {"内置切换": "switch-gauge", **{role: sorted({r["family"] for r in catalog() if r["role"] == role})
                for role in ("控制", "只读反馈")}}
    rows = select(args.query) or []
    if not rows:
        return {"success": False, "reason": "未匹配此类型、风格或规格，查实时图库并复核，不自动替换规格。"}
    if rows[0].get("widgetType"):
        return {"success": True, "choices": rows, "totalCandidates": 1,
                "next": "直接使用内置 switch-gauge。操作模式绑定位读写与一次 toggle，不查询切换图片。"}
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from picture_lookup import Lookup
    shortlist = rows[:args.limit]
    items = Lookup().show_many([r["file"] for r in shortlist])
    valid = [r for r, item in zip(shortlist, items, strict=True) if validate(r, item)]
    return {"success": bool(valid), "choices": valid, "totalCandidates": len(rows),
            "next": "按 file 取完整实时预设。只读反馈不配置动作，档位和位序按点表核对。"}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        payload = main()
    except (OSError, ValueError, KeyError) as exc:
        payload = {"success": False, "reason": str(exc)}
    print(json.dumps(payload, ensure_ascii=False))
    sys.exit(0 if payload.get("success", True) else 1)
