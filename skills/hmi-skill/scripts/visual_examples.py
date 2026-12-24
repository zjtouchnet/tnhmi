"""Selection by data meaning. Keep catalog defaults authoritative for actual fields."""
import re
from functools import lru_cache
from pathlib import Path

# command, example/page/widget, explicit words, task clues, reuse boundary
ROUTES = (
    ("column3d-chart", "control-pages/output/volume", "三维柱状图 三维柱形图 立体柱图 3d柱状图 三维柱图 3d柱形图", "",
     "强调空间效果时复用；需精确比较相近数值时优先二维分组。"),
    ("column-chart", "control-pages/quality/mix", "堆叠柱状图 堆积柱形图 堆积柱状图 堆叠柱图 堆叠图",
     "(各|每).{0,6}(构成|组成)|合格.{0,4}返工.{0,4}报废",
     "同单位各分量相加等于总量才用堆叠。chart.sub_type=stacked，x 分类，y/y2/y3 互斥。计划和实际不能相加。"),
    ("column-chart", "control-pages/output/grouped", "分组柱状图 分组柱图 柱状图 柱形图 竖条图 柱图",
     "计划.{0,6}实际|目标.{0,5}完成量|(产量|产出|数量|产能).{0,4}(对比|比较)|对比.{0,8}(产量|产出)|各机台产量(?!排名|排行)",
     "按类别比较同单位指标。x 机台，y 计划，y2 实际；并排用 simple 和 customSizePercent=100，不能堆叠。"),
    ("bar-chart", "control-pages/quality/rank", "横向排名图 横向柱状图 横向柱图 横向条形图 条形图 横条图",
     "排名|排行|从高到低|谁.{0,5}(最高|最多)|哪.{0,6}最耗电",
     "类别排序或长名称用横条，x 名称、y 数值。先排序并核对首行；连续数值分箱用直方图。"),
    ("doughnut-chart", "control-pages/power/share", "环形图 圆环图 环状图 甜甜圈图",
     "状态.{0,5}(占比|时长构成)|运行.{0,5}停机.{0,4}(比例|占比)",
     "同一总量中互斥部分用 x/y，中心可放总量。合计为零时显示暂无数据。发生时段用状态时间轴。"),
    ("area-chart", "control-pages/power/usage", "面积图 面积曲线",
     "负荷.{0,5}(变化|走势|趋势|曲线)|每小时.{0,6}(负荷|用电)",
     "按时间顺序展示量级，面积从零起。功率按小时积分才是电量。多条精细读数用折线。"),
    ("histogram-chart", "control-pages/distribution/bins", "直方图 频数分布图",
     "(尺寸|偏差|直径|轴径|公差).{0,6}分布|分箱|频数|落在.{0,6}区间",
     "连续测量值先按等宽区间计数，x 下界、y 频数。分箱计数之和须等于样本数；分类比较用柱图。"),
    ("boxplot-chart", "control-pages/distribution/spread", "箱线图 盒须图 箱形图 箱须图",
     "四分位|离散程度|中位数|波动.{0,4}(大|小)|哪.{0,6}更稳定",
     "比较多组离散程度。y 至 y5 按最小、Q1、中位、Q3、最大排序；只有均值时不能推算箱线。"),
    ("funnel-chart", "control-pages/yieldview/funnel", "漏斗图 工序漏斗",
     "工序.{0,6}(损耗|流失|通过量)|逐级.{0,4}(通过|减少)|各段通过量",
     "同批次逐级通过量才画漏斗；核对投料在顶、终检在底，示例输入顺序反向。并列工序用柱图。"),
    ("bubble-chart", "control-pages/yieldview/bubbles", "气泡图 泡泡图",
     "效率.{0,5}能耗.{0,6}(关系|产量)|功率.{0,6}效率.{0,6}产量|大小表示",
     "每行一个对象。x 功率、y 效率、y2 产量决定大小。按轴范围调 bubbleScale，不能把第三列当第二条线。"),
    ("historical-line-chart", "control-pages/history/samples", "历史曲线 历史趋势图 历史折线",
     "(回看|查看|查询).{0,5}(过去|最近|历史).{0,9}(压力|曲线|温度|变化)|过去.{0,6}压力",
     "先按时间筛选记录，再写入 xValue/y。例子仅有本页面的 90 秒内存窗口，跨天查询需历史源。"),
    ("state_timeline", "control-pages/states/lanes", "状态时间轴 状态时序图 设备时序图 状态时间线",
     "何时停|什么时候停|停过|哪些时段|停机时段|开停机记录|停了多久|运行区间",
     "看何时处于何种状态，用 lane/start/end/state，校验同设备区间互斥。当前是否运行用只读灯。"),
    ("event_timeline", "control-pages/states/records", "事件时间轴 事件时间线 维护时间线",
     "交接记录|故障经过|事件顺序|事件先后",
     "离散时刻用 start/title/content，错开相邻卡片。需要确认和解除时用 event_view。"),
    ("gant", "control-pages/schedule/plan", "甘特图 甘特 排程图",
     "工序排程|生产排期|工单排程|工序计划|任务依赖|生产排程",
     "计划起止及依赖用 gant；保留任务 id、日期和 progress。不要把计划当实际设备轨迹。"),
    ("pro_h", "control-pages/indicators/progress", "横向进度条 水平进度条 横向进度", "",
     "水平条直接绑定当前工程量。泵负载和液位按各自量程，与对应 LCD 读同一点；仅完成率需要先核对计划量。"),
    ("prograss", "control-pages/schedule/complete", "进度条 完成进度",
     "完成率|完成了多少|工单进度|生产进度",
     "单值用原生 prograss，完成数除以正计划量。无计划时标未知。分段负载表见 control-pages/drive。"),
    ("event_view", "control-pages/fieldalarm/banner", "现场报警 现场告警 流程图报警 报警标注 设备报警高亮 场景报警 报警条 现场异常 报警横幅 告警横幅 报警消音 报警消声 故障标注 报警引线 就地报警 设备报警标注 单条确认",
     "^(消音|消声|静音报警)$|现场屏?.{0,8}(报警|告警)|"
     "(设备|泵|阀|水箱|容器|管道).{0,8}(故障高亮|报警高亮|异常标注|异常发光|跳闸报警)|"
     "(报警|故障|告警).{0,6}(指向设备|设备定位|就地显示|在设备|标在|高亮)|液位(低|高)(时)?(报警|告警)",
     "单页一个 event_view 设 eventViewScene=true，已内置消音、翻页、单条确认和报警中心，无需另找 Lua 或另画按钮。设备用 alarmLinkCodes 关联事件子类型，恢复看反馈。"),
    ("event_view", "control-pages/alarms/alarmsList", "报警列表 报警记录 事件列表 报警确认 历史报警 报警历史 报警中心",
     "^(报警|告警|异常事件)$|确认报警|高限报警|报警解除|告警记录",
     "需要确认和解除时配工程事件规则、源点和历史存储，确认不等于条件解除。不能用时间线代替。"),
    ("pipe", "control-pages/pumpwatch/pw_tee", "循环泵管道 循环泵管路 循环泵压差 泵压差模拟 停泵压差 停泵差压 供回水管路 换热站管网 补水支路",
     "循环水?泵.{0,6}(管路|水箱|容器|管道|回路)|换热站.{0,6}(流程|管道|回路)",
     "循环泵右吸上排，补水支路接吸入口。直管、弯头和三通均用 pipe，核对法兰及互反端点。"),
    ("picture", "control-pages/pumpwatch/pw_pump", "循环泵 循环水泵 板换循环泵", "循环水机组",
     "先查图库短名。设备用独立图片，法兰间用原生 pipe 接回路，动画读运行反馈。"),
    ("pipe", "control-pages/water/lineA", "流动管道 管道流动 管网联动 动态管道 管道动画",
     "泵阀联动|泵.{0,6}水流|补水系统|水流方向",
     "管道启停由泵阀反馈共同驱动。查方向及停流画面；三通接缝另见 pipe-network-static。"),
    ("picture", "control-pages/water/pump", "水泵 补水泵 离心泵", "泵运行反馈",
     "本例是泵的反馈图，不是启停按钮。先查系统图库实际帧含义，不能把任意相位当运行。"),
    ("picture", "control-pages/water/valve", "阀门 球阀 切断阀", "阀位反馈",
     "开关型球阀用反馈帧；连续阀位要查支持工程量的图，不可套两态。"),
    ("picture", "control-pages/water/tank", "动态液位 补水罐 缓冲罐 补水箱液位", "水箱.{0,4}液位",
     "储罐使用支持 value 的 SVG，先确认单位与映射。普通设备照片不绑定数值。"),
    ("picture", "control-pages/drive/load", "电机负载表 电机负载 泵负载 水泵负载 分段进度条", "电机负载",
     "使用图库分段表显示负载百分比。单个工单完成度也可用原生进度条。"),
    ("picture", "control-pages/drive/motor", "电机 马达", "电机运行",
     "电机显示读反馈。实际转速与使能分开，普通设备图不要当指令。"),
    ("picture", "control-pages/drive/fan", "风机 风扇", "风叶旋转",
     "风机旋转需相邻的使能及角度点，验证停止后恢复。"),
    ("picture", "control-pages/drive/belt", "输送带 传送带 皮带机", "输送线",
     "多帧输送带停机用 0，运行循环相位 1–4；相位不代表档位。"),
)


def find(query):
    """Prefer an explicit view, then a comparison or time question, then equipment."""
    text = re.sub(r"\s+", "", query.casefold())
    if any(k in text for k in ("饼图", "饼状图", "指示灯", "开关", "按钮", "编辑框")):
        return None
    explicit = [(len(word), row) for row in ROUTES if row[0] != "picture"
                for word in row[2].split() if word in text]
    if any(k in text for k in ("柱", "环形", "漏斗", "面积", "条形")) and any(
            k in text for k in ("3d", "三维", "立体")):
        return next((row for row in ROUTES if row[0] == "column3d-chart"), None) if "柱" in text else None
    if "分段进度条" in text:
        return next(row for row in ROUTES if row[1].endswith("/load"))
    if explicit:
        return max(explicit, key=lambda item: item[0])[1]
    if any(k in text for k in ("仪表盘", "压力表", "温度表", "实时曲线", "折线图", "数值显示", "转速")):
        return None
    for row in ROUTES:
        if row[0] != "picture" and row[3] and re.search(row[3], text):
            return row
    if any(k in text for k in ("曲线", "趋势图", "运行状态", "报警状态")):
        return None
    candidates = [(len(word), row) for row in ROUTES if row[0] == "picture"
                  for word in row[2].split() if word in text]
    if candidates:
        return max(candidates, key=lambda item: item[0])[1]
    return next((row for row in ROUTES if row[0] == "picture" and re.search(row[3], text)), None)


def hint(row):
    _, location, _, _, note = row
    example, page, widget = location.split("/")
    note = "新页独立布局，用 --pattern 取单控件，勿套整页。" + note
    if page == "alarms":
        return (f"{note} 列表查 assets/examples/{example}/pages/{page}.tui 的 {widget}。"
                "需要现场报警横幅、消音或设备高亮时查 fieldalarm 的 banner。")
    if page in ("fieldalarm", "pumpwatch", "water") and widget != "tank":
        note += " 设备名放图外留白，避开底座。单泵 LOCAL 压差随反馈渐升，停泵或跳闸衰减，恢复不升压，见 fieldalarm.lua 的 updateDemoDP。实测只读。"
    if page == "fieldalarm":
        return (f"{note} 只查 assets/examples/{example}/pages/{page}.tui 的 {widget}，设备和管网自行布局。"
                "同名 Lua 和上级 fieldalarm.events.json。按项目重绑，禁止移植故障演练和模拟反馈写入。")
    if page == "pumpwatch":
        return (f"{note} 查 assets/examples/{example}/pages/{page}.tui 的 {widget}。"
                "按实际法兰位置独立走管，按点表重绑。")
    return f"{note} 只取 assets/examples/{example}/pages/{page}.tui 的 {widget}，按需读同名 Lua。"


@lru_cache(maxsize=1)
def usage_index():
    """Keep the human/DSH reference and the offline catalog on the same rows."""
    path = Path(__file__).resolve().parents[1] / "references/pages/control-uses.md"
    by_type, by_name = {}, {}
    for line in path.read_text(encoding="utf8").splitlines():
        if not line.startswith("| `"):
            continue
        kind, names, ref, usage = (column.strip() for column in line.strip("|").split("|"))
        kind = kind.strip("`")
        by_type[kind] = (ref, usage)
        for name in names.split():
            by_name[name.casefold()] = kind
    return by_type, by_name


def named_type(query):
    names = usage_index()[1]
    text = re.sub(r"\s+", "", query.casefold())
    if text in names:
        return names[text]
    # "泵负载 水平进度条" names both the data and its desired presentation.
    for name, kind in names.items():
        if kind in ("pro_h", "pro_v", "circular-progress-indicator") and name in text:
            return kind
    return None


def reference(kind, route=None):
    ref, _ = usage_index()[0].get(kind, ("字段", ""))
    if route:
        ref = route[1]
    if ref == "字段":
        return {}
    group, page, widget = ref.rsplit("/", 2)
    return {"exampleRef": {"example": group.split("/")[0], "page": page, "id": widget}}


def search_reference(kind, query, route, choice):
    if choice and choice.get("example") and kind in ("button", "picture"):
        page = choice["example"]
        return {"exampleRef": {"example": "svg-selector", "page": page,
                               "id": "pick0" if kind == "button" else "selector"}}
    if kind == "picture" and not route:
        if any(word in query for word in ("折线", "曲线", "趋势")):
            return {"exampleRef": {"example": "process-trends-dark", "page": "summary",
                                   "id": "overviewTemp"}}
        if any(word in query for word in ("压力表", "仪表盘", "表盘", "指针表")):
            return {"exampleRef": {"example": "svg-gauge-panel", "page": "overview",
                                   "id": "pressure_gauge"}}
        if not any(word in query for word in ("容器", "液位", "罐", "料斗", "反应釜")):
            return {}
    if choice and kind not in ("bit_lamp", "word_lamp", "switch-gauge"):
        return {}
    return reference(kind, route if route and route[0] == kind else None)
