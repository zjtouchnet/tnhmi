# 图表和仪表：数据含义先于外观

本页用于原生 BCG 图表和仪表。用公司图库图片制作动态表盘、SVG 多列图表或 SmartArt 时，先读[图片和图表数据绑定规范](picture-data-binding.md)。

BCG 的 chart/gauge 不是同一套 props 通吃。先按 `requestedType` 选精确默认：例如 line-chart、bubble-chart、stock-chart、circular-gauge。canonical widgetType 可能相同，但 commandKey 决定图种和专用参数。不能只改显示名就转换图种。

外部 DSH 文件模式优先使用 `page_builder` 的 `widgets[].type` 指定精确 requestedType，让工具补完整默认；保留生成的 `widgetType:"chart"`、`props["bcg.kind"]:"chart"` 和字面 `bcg.commandKey`。当前目录29个 chart 请求项中，28个是具体 BCG 图种，generic `chart` 是默认 Line 路径，不是第29个图种；不能把同为 canonical chart 的所有变体当成已验证一个。运行器不按 `chart.kind/chart.category/chart.type` 猜图种，未知非空 commandKey 会被 factory 拒绝，而非可靠地回退到折线。

已知方法名时一次取所需签名：`python scripts/lua_api.py --queries CLuaChartUtil.setWnd CLuaChartUtil.setOption CLuaChartUtil.redraw CLuaChartUtil.exportData CLuaChartUtil.resetToDesignerConfig`。每个方法是独立参数，不能把整串方法合成一个带空格的引号参数；这种输入会直接报错并给出正确调用示例，不是接口不存在。不要先查44项整个类、把limit提高到无效的50，再逐方法发5次请求。批量仅返回真实声明，不等于函数已执行；具体语义/示例仍按需单查。

批量创建同族图时可复用布局和按钮逻辑，但每个图种必须合并自己的默认 `value`：分类多系列（area/column/bar及其3D/smart变体、line3d）用原生 y/y2 等列；单系列的 pie/doughnut/funnel/pyramid 等保留 x/y。多环使用 `nested-doughnut-chart`，每行 `x` 为各环共用类别，`y` 至 `y5` 按实际启用的列从内向外排列。先查当前精确变体，确认发布了对应列。historical-line/long-data 的数值 X 用 `xValue`。`chart.sub_type` 是系列样式层；股票的该字段另选 bar/candlestick 等样式。

**MCP 快路径**：先查 `hmi_capability_query(widgetType="chart", variantKey="line-chart")`。新增图表的差量形状如下，页面和布局按本轮实际目标替换；服务会补默认值，不要把原生文件 defaults 全部手抄进来：

```json
{"kind":"widget.add","pageId":"monitoring","tempRef":"trend","widgetType":"chart","geometry":{"x":40,"y":120,"width":640,"height":360},"properties":{"bcg.commandKey":"line-chart","chart.title":"温度趋势","chart.series":["温度"],"value":[{"x":"08:00","y":21.5},{"x":"08:01","y":22.25}]}}
```

此 MCP 差量不含 `bcg.kind`；该字段是内部序列化判别值，只能由服务补齐。后面的文件模式片段不是 MCP 参数示例。

外部文件模式保存原生默认中的字面键 `bcg.commandKey` 和 `bcg.kind`。**内部 MCP 模式不同**：以 `hmi_capability_query(widgetType="chart", variantKey="line-chart")` 返回的 selectedVariant 为准；新增使用 `widgetType:"chart"` 和 `properties["bcg.commandKey"]:"line-chart"`，服务补齐对应原生预设及内部 kind。不要把整份文件模式示例照搬成 MCP properties；`bcg.kind` 和预览内部字段不是模型可写属性。精确批量示例见 [图表 MCP 差量](../mcp/typed-changes.md#bcg-图表的原生变体)。

## 普通多系列图表

清空实时曲线的已采样数据时，先用 `hmi_lua_query` 按 `owner:"CLuaChartUtil", name:"clearData"` 精确查签名，再调用 `chart:clearData()`。保留采样绑定、动态系列配置和采样周期，清空后定时器继续接收新样本。`clearSeries()` 删除动态系列定义，用于切换数据组织方式。验收时核对清空前后的实际采样时间与数据行，并检查后续样本恢复。

### 按钮更新分类图：不要把类别改成数字

柱、条、饼等原生图表共用 `CLuaChartUtil`，不是 `CLuaBarChartUtil/CLuaPieChartUtil`。按当前页稳定代码绑定 `CLuaChartUtil():setWnd(ui:getDialogCode(), cid)`，缓存该对象；方法和返回值用 `lua_api.py` 精确查询。

`appendPoint(seriesName,x,y)` 的 x 是数值坐标，它不会把 0/1/2 翻译成 A/B/C，更不会生成“合格/不良”饼图分类。分类图需要保留行的 `x` 文本。修改一批已知分类数据时，可沿用设计器的 `chart.series` 与 `y/y2` 行结构，经已发布 `setOption` 写入 JSON 数组（会解析为 typed QVariantList），不必逐点建新动态系列：

```lua
local chart = CLuaChartUtil()
if not chart:setWnd(ui:getDialogCode(), 'production_bar') then return end
-- 仅当本次明确从脚本动态系列切回设计器 y/y2 数据契约时清除动态定义；
-- 已有用户动态系列不属于本次改动时，不可擅自清除。
chart:clearSeries()
local ok = chart:setOption('value', '[{"x":"A","y":55,"y2":5},{"x":"B","y":45,"y2":3},{"x":"C","y":75,"y2":7}]')
if not ok then return end
chart:redraw()
local actual = chart:exportData() -- 真实数据 JSON，不是独立计数器
```

由 Python 生成 Lua 时不要把 `json.dumps(rows)` 直接嵌入 Lua 的双引号字符串：JSON 自带双引号，会在页面装载时报 `')' expected near 'x'`。使用不出现在 JSON 内容中的 Lua 长字符串分隔符（例如 `c:setOption('value', [=[{"x":"A","y":55}]=])`，先检查内容不含 `]=]`），或真正的 Lua 字符串转义。`hmi.py check` 是工程结构检查，不保证 Lua 装载。计算真实行数不能用 `select('#', text:gmatch(...))`，那只是迭代器返回值个数；使用已发布解析接口，或显示有界的实际 exportData 摘要并如实说明其范围。

生成批量数据变换时同时处理主列 `y` 和需要的 `y2..y5`；`key[1:].isdigit()` 单独使用会漏掉 `y`。特殊图种按各自行契约：股价平移只改 OHLC 的 y..y4，不把成交量 y5 当价格；ternary 分量互换保持总和，bubble 的大小字段和 polar 的角度按任务保留。不能因为返回成功或部分系列变化就认定全部数据已经修改。

原生 `props["chart.series"]` 应有对应的中文系列名称，`legend.enabled:true` 才显示图例；系列稳定着色时核对 `autoColor`，不要让逐点自动配色混淆同一系列。饼图用 `x:"合格"/"不良"` 与数值 `y`，其分类图例不是两个独立数据系列。Windows旧脚本的非ASCII JSON仍按[字符串边界](../logic/lua-values-and-errors.md)处理，不反复转换已是UTF-8的字符串。

**bar-chart多系列并排与自定义宽度。** 当前配对运行器的`applyBarLikeProps`把`customSizePercent:100`作为正常宽度，关闭custom-size模式以保留BCG自动并排分组；`customOffsetPercent:0`关闭自定义offset。原生默认`customSizePercent:50`会启用自定义窄尺寸，多系列可能占用同一类别槽而遮住先绘制的系列。明确要求多系列比较时，可按实际版本验证仅将该图的`customSizePercent`改为100，保留零offset、`columnOverlapPercent:0`及原有simple子类型、数据和系列；`autoColor:false`只处理颜色，不能修复几何遮挡。

这不是更改所有新控件的默认值，也不能把`chart.sub_type`当成另一个分组开关。源依据是配对`chart_control.cpp::applyBarLikeProps`对custom-size/custom-offset开关的处理；较旧运行器仍须实际看图确认，配置正确不等于全部安装版本已支持。若仍遮挡，保留源数据/原图种并登记版本或渲染缺口，不删除系列、换成标签或改其它图种来放行。

`clearData()` 只清空行并保留动态系列；`clear()` 同时清空行和动态系列；`resetToDesignerConfig()` 才恢复原设计器配置。不能用 `clearData()` 后留下的 `runtime.chart.series` 配合新 `y/y2` 行：运行端会优先按动态 key 取值，可能得到空系列。实际追加分类必须保留全部原类别、各系列值及稳定名称，重复追加不重复；复位也要恢复真实数据，不仅改变提示。

`exportData()` 能证明对象数据，不证明绘制已完成。图表刷新会合并到后续事件循环；隔离验收的截图应给有界的绘制等待，不能把紧接 setter 的旧画面归为模型失败，也不能用固定等待代替核对新值。界面反馈保持可读：不要把长 JSON 放进单行矮标签后声称用户能看到完整结果。

对折线/面积/柱/条等支持多系列的图种，静态 `value` 每行代表一个横轴类别。`x` 是类别标签，`y/y2/y3/y4/y5` 是不同系列的数值；字面键 `chart.series` 是显示名称数组，不是行字段重命名表。提供 `xValue` 可走数值横坐标路径。系列只有存在有效数据字段才会被建立，增加一个名称不会自动创造一条曲线。

```json
{
  "bcg.commandKey": "line-chart",
  "bcg.kind": "chart",
  "chart.series": ["入口温度", "出口温度"],
  "value": [{"x":"08:00","y":28,"y2":33},{"x":"08:10","y":30,"y2":35}],
  "legend": {"enabled":true,"position":"right"},
  "markerVisible": true,
  "markerSize": 6,
  "axis.y.min": "0",
  "axis.y.max": "100"
}
```

错误：把 `value` 写为 `[{"x":"08:00","入口温度":28}]` 却只配置 chart.series，运行时并不由名称推导这个字段。另一个错误：`{"bcg":{"commandKey":"line-chart"}}` 是错误层级。

存在 `runtime.chart.series` 时，运行时使用其对象条目的 `key/name` 建立动态系列，优先于普通 y/y2 命名流程。这是运行时数据适配层，不应为静态图表任意编造这些内部字段。实时采集间隔、历史查询、来源绑定不是仅靠 value 样本就可配置完成。

温度、压力和流量有不同量纲与数值范围。不要直接共用一个数值轴后声称三条趋势都清晰可读，例如 0.42 MPa 与 118.5 ℃ 同轴时压力几乎贴零。可分别使用有准确单位的图表，或使用所选变体实际发布的多轴契约；不能为显示效果静默改原数值、量纲或编造第二轴字段。

## 实时系列绑定（内部 MCP）

先查询本轮准确 `variantKey` 的 `chartBindings`、`realtimeMaxPoints`、`realtimeSampleIntervalMs` 字段；安装版本未发布时报告缺口。只对原生支持实时采样的变体使用这些属性，不把 generic chart 或其它图种当成支持。根部 `readDevice` 只是普通单值绑定，**不能代替实时系列集合**；`chart.series` 名称和空 `value` 也不会生成采样曲线。

每条系列有稳定、唯一、非空 `id`，读源来自实际点位查询。以下是 `widget.setProperties.properties` 的形状，page/widget ID、段/地址/类型/长度均须换成当前工程查到的值：

```json
{"chartBindings":[{"id":"temperature","displayName":"温度","description":"实际温度","color":"#F59E0B","binding":{"readDevice":{"enabled":true,"deviceId":"0","segment":"LW","address":"<actual-address>","type":"REAL32","length":1},"source":{"type":"REAL32","length":1}}}],"realtimeMaxPoints":120,"realtimeSampleIntervalMs":1000}
```

MCP 对 `chartBindings` 作完整数组原子替换：要保留的旧系列也要包含，不把省略当成 upsert。`binding.source` 可选，传入时类型与长度须和 `readDevice` 一致；不传写来源、未知嵌套键或重复 ID。采样间隔范围100～3600000 ms，保留行数1～10000，不能用 animationTimeMs 代替采样配置。对不同量纲分别建图。

回读初始保存的系列数组用现有 `ui:getProp(chartId,"chartBindings")`，返回完整JSON；它先读有效live属性，
否则读宿主保存的初始props。`CLuaChartUtil:getOption`只读图表QObject属性，初始配置未镜像到该属性时可为空，
不能据此认定原数组不存在，也不复制预期数组或reset整个图表来掩盖。运行时显式空数组是有效值，不回退为初始数组。
需要暂存/恢复本页完整绑定时保留这个真实JSON及其它系列，按现有typed数组接口修改；不把3600000ms采样称为暂停。
这种配置读取与暂停样本行为仍是两项证据，必须以实际exportData/原生样本核对，不以getter返回或反馈文字算通过。

严格源检查、空图预览或 runtime 总体 PASS 均不证明动态采样；验收必须按每个预期 chart widgetId/bindingId 找到非空样本，至少3条且时间递增，再核对实际值随 LOCAL 输入变化。运行器会跳过空集合，因此 `chartSamples:[]` 不能报告“趋势通过”。

### 拆分已有趋势时保留全部原数据

用户只要求让其中一条曲线清晰可读，不等于授权删除其余趋势。拆分前按实际 `chart.series` 顺序读取每个系列对应的 `y/y2/y3/...` 与横轴 `x`；拆分后每个原系列仍须在一个明确的图表中出现，保留全部原时间点和原值。数值面板或参数表还显示温度/流量，不能替代它们的趋势曲线。

例如原行 `{"x":"09:00","y":72,"y2":0.22,"y3":110}` 对应温度、压力、流量。可将主图保留温度/流量（改为该图的 `y:72,y2:110`），另建压力图（`y:0.22`）；也可按准确单位拆成三图。不能把原图直接改为单压力系列后声称三种趋势均已保留。保留原控件ID和未请求属性；确需新增图时先分配空区域、合批调整关联几何，再回读各系列数据并看实际PNG。

## 坐标、线和标签

新建原生 BCG 图时，在同一个 `widget.add.properties` 中带上精确的 `"bcg.commandKey"`。例如历史折线用 `"historical-line-chart"`，再按这个变体的 schema 提交轴名称等设置。只传 `widgetType:"chart"` 会使用通用契约，`axis.x.name` 和 `axis.y.name` 在这个契约中不可用。遇到该字段被拒绝时，先用 `hmi_capability_query` 传入 `widgetType:"chart",variantKey:"historical-line-chart"` 精确核对变体。

| 字段 | 实际关系 |
|---|---|
| `themeStyle` | 当前BCG整数枚举0..38；7 Black And Gold、11 Black And Red、20 Black And Green、21 Black And Blue是真暗底。6 Dark Rose仍是白底，不能按名字猜。暗色工业页可先用21并看实际图；普通backgroundColor不代替BCG图表/绘图区主题。 |
| `chart.title`、`axis.x.name`、`axis.y.name` | 扁平字面属性键；前者为图表标题，后两者为可见轴的名称/单位。不同量纲分别写明确名称，例如温度(°C)、压力(MPa)、功率(kW)，不是未发布的xAxis.title/yAxis.title或另造嵌套axis对象。 |
| `axis.x.min/max`、`axis.y.min/max` | 字面键；同一轴两值均可解析且 max>min 才固定范围，否则走自动范围。留空是自动，不是 0。 |
| `xAxis.visible/yAxis.visible` | 轴可见性；网格线的可见配置独立，不要把关轴等同删除数据。 |
| `markerVisible/markerSize/markerShape` | 数据点标记；关闭可见性后改尺寸不会让点自动出现。size 是标记绘制尺寸，不是数据点数量。 |
| `lineWidth/lineDashStyle` | 曲线线宽和笔型，不改变 y 值。3D 等特定图种有独立处理，不保证所有平面线选项都生效。 |
| `label.visible/label.angle` | 数据标签是否显示及旋转角度；不是横轴坐标数据。 |
| `themeOpacity` | 0..1，运行时压范围后转换成百分数。写 50 不是 50%，而会压为 1。 |
| `animationTimeMs` | 毫秒动画时长；不是采样周期、刷新间隔或历史时间窗口。 |
| `showDataTable` | 开启图下附表后才有 dataTable.* 的外观；`dataTable.paddingX/Y` 是内部留白，不是图表数据偏移。 |
| `dataTable.customColors` | 自定义附表颜色开关；颜色值存在但开关 false，不应承诺采用自定义配色。 |

`treatNulls` 支持 value/skip/nopaint，分别映射图表库的按值处理、跳过、不绘制空值策略。此选项不能凭空补回采集器根本未产生的行；运行时追加数据本身也有“该系列字段缺失则跳过”的分支。不要宣称可用它将所有丢失时间点自动补零或插值。

专用面板还有明确的依赖开关：`fillClosedShape` 只有开启 `closeShape` 后才可编辑；箱线图 `notchSizePercent` 依赖 `notchEnabled`。它们表达“闭合后填充”和“启用缺口后调整缺口比例”，不是仅写入数字就必定启用功能。

正确：要自动轴，保留对应 min/max 空字符串。错误：min=100,max=0 以为会显示反向轴；此输入不满足固定范围条件，不能拿它实现反向轴。

## 历史折线与长数据

`maxPointCount` 对 historical-line-chart/long-data-chart 是最多保留的尾部样本数；<=0 不在此层截断。historical-line-chart 另有 `historyDepth`，两个正数同时存在取更小值。单位是**点数，不是秒**。要显示近 60 秒，不能仅写 historyDepth=60 而不确定采样间隔。

显示上限作用于绘图。修改指定样本时，先用 `CLuaChartUtil:exportData()` 取得当前完整数组，再用 `CTNJsonValue:fromString` 解析。按 `xValue` 等业务键找到唯一目标，通过 JSON Pointer（第 1 行 `/0/y`）对该字段使用 `setDouble`，成功后将 `dump(false)` 结果传给 `setOption("value", ...)`。保留其余行、字段、顺序和不可见旧样本。读回定位不到唯一目标时，跳过写入并报告原因。用连续两次编辑验收，第二次修改后也要读回第一次改过的值。

正确：对已有 200 个按时间排序的样本，历史折线设 maxPointCount=100、historyDepth=60，显示尾部最多 60 个样本。错误：对倒序输入期待运行时自动按 x 排序；截断基于数组尾部，并非按文本时间排序。

## 极坐标与三元图：复位数据不等于排版复位

`polar-chart/ternary-chart` 的响应式比例来自实际控件尺寸，由原生布局应用到字体等格式，不是写入工程的字号倍率。修改 `textStyle` 时保留原来的 family/color/unit 等键；明确要求 px 时才写 `unit:"px"`，不凭截图把 pt 当 px 换算。

已确认的旧运行端缺陷：更新/复位重建轴、系列格式后，图表仍保留旧缩放比例；BCG 遇到相同比例跳过传播，导致新格式没有缩放，图例变大并挤占绘图区。此时 `exportData()` 可以完全恢复，但画面仍不相同。这不是模型改错数据，不能靠减小持久字号、隐藏图例、删除系列或初始化时先复位来掩盖。

修复在 runtime `configureChartObject()`：只对这两类图，在禁用重绘后、清理重建前归一化比例，下一次绘制按现有响应式助手重新应用。该修复已用同一 XDP 及 AI 修改尺寸/显式 px 字号两种情况核验；仅隔离 QA 运行器包含本次修改，正式运行器尚未替换或发布。遇到旧安装版，需记录版本并报告程序缺陷，不重复改案例绕过。

验收分别核对真实更新/复位数据、绘制完成后的图表区域、轴/图例位置；反馈标签文字改变不要求整页 PNG 相同。重新绘制不应改变数据，再次复位也应稳定。

## 特殊图种不能套用多折线列义

| 图种 | 静态行字段含义 |
|---|---|
| bubble-chart | x 为横坐标，y 为纵坐标，y2 为气泡大小；没有 y2 时还有 size/z 兼容回退。不是第二条折线。 |
| ternary-chart | x/y/y2 表示三个组成量，另接受 a/b/c 作为优先字段；应按业务同一基数组织分量。 |
| stock-chart | x 填 `HH:mm`、`HH:mm:ss` 或 ISO 日期时间。y、y2、y3、y4 依次为开、高、低、收，y5 可带成交量并显示在独立量区。 |
| boxplot-chart | x 是组名，y、y2、y3、y4、y5 依次为最小值、Q1、中位数、Q3、最大值。先计算五数概括，再传入每组一行。 |
| histogram-chart | x 是区间标签，y 是该区间已算好的件数或频数。属性窗口保存时保留 x（例如 `"001"` 或 `"7.5–10"`）和数值 y。`sizePercent` 为 0 时绘制细线，设正值可用填充柱表示频数，宽度按数据间隔的百分比计算。 |
| nested-doughnut-chart | 例如 `[{"x":"合格","y":45,"y2":78},{"x":"待检","y":15,"y2":22}]`。填入的每列形成一个环，比例按该环自己的合计计算。空数值单元格对应的字段省略，批次类别 `"001"` 保留为文本。只改外环时，从 `exportData()` 读取当前完整数组，再修改对应列。 |
| pie/doughnut/funnel/pyramid | 普通静态行以 x 标类别、y 给量；百分比、尺寸和展示角度由图种属性决定，不能把 y 机械当屏幕角度。 |

箱线图默认显示分类轴和数值轴。给每行的 `x` 填实际组名，轴标题用 `axis.x.name` 和 `axis.y.name`。需要隐藏轴或网格时，分别给 `xAxis` 和 `yAxis` 保存对应的 `visible` 或 `gridVisible` 布尔值。两轴均隐藏时，箱体仍按原数据绘制。

启用缺口需要 `notchEnabled:true`，以及要绘制缺口的各组数据中一个正数 `notchHalfWidth`。这是从中位数 `y3` 向上下各延伸的半宽，使用数值轴单位。它可在箱线图的数据页编辑，也可随 `value` 行提交。值为 0 或省略时，该组仍显示普通箱体。`notchSizePercent` 控制缺口向箱体两侧缩进的比例。使用已知的区间半宽，五数概括不能单独推导出它。验收时用相同五数数据对比缺口开关及实际预览和运行画面。

已保存的静态 `value` 行可以在任何动态写入前通过 `CLuaChartUtil:exportData()` 读回。更新这些图种时保留每行完整结构，使用 `setOption('value', JSON数组)` 后再回读。通用 `appendPoint` 只携带 X/Y，无法表达气泡大小、三元组成、K 线或箱线所需的其余列。

核对行数时用 `CTNJsonValue:fromString` 解析导出数组，再用 `size("")` 读根数组长度。保留 JSON 字符串内的空格和原类别名称。若追加助手返回 `appended, beforeCount, afterCount`，用 `local callOk, appended, beforeCount, afterCount = pcall(appendRows, chartId)` 接收，先检查 `callOk` 和 `appended`，再显示实际回读的行数。失败后先回读四张图的状态，避免重放已执行的部分。

使用字符串拼接整行时，在非空数组末尾和新对象之间写入一个逗号，例如 `"[" .. body .. (beforeCount > 0 and "," or "") .. rowJson .. "]"`。先用 `CTNJsonValue:fromString` 验证新数组，再调用写入接口。`setOption("value", ...)` 收到非法 JSON 或非数组时返回 `false` 和 `chart_value_requires_json_array`，并保留原数据。

可复制气泡数据片段（合并 bubble-chart 默认）：

```json
{"value":[{"x":1,"y":20,"y2":8},{"x":2,"y":35,"y2":16}],"themeOpacity":0.7}
```

错误：把此数据原样换成 line-chart 后仍期望 y2 代表气泡大小。

### 气泡尺寸与两个轴的单位

`bubbleScale` 是气泡绘制比例，面板和图表库范围为 25..10000，默认 100；不是“最大气泡100像素”，也不是数据 `y2` 的单位。Qt 图表库的 `CBCGPChartBubbleSeries::OnCalcScreenPoints` 以两个轴中较小的像素/数值单位计算基础泡径，再按最大 `y2` 的相对比例和 `bubbleScale/100` 缩放。X/Y 量纲相差很大时，合法默认也可能只画出不到一像素的点，看似空图。

实测静态示例 X=0.1..0.85、Y=45..188、size=15..96，固定轴 X=0..1、Y=0..200，小图280×186，默认100几乎不可见；保持全部数据和轴范围不变，比例2000已可看到圆点。它只是这个尺寸/轴单位下的对照，不是所有工程的推荐值；比例10000在该图顶部裁切最大气泡，不能机械取最大值。先核对真实数据/固定轴范围，再按实际PNG调整比例、控件尺寸或获准的轴留白；不要修改原始数值来让气泡看起来更大，不要把合法默认当作固定视觉保证。

同样，密集小图的坐标/图例/数据标注会占用绘图区；页面边界检查不会发现相邻图框交叠，也不保证三元轴标题可读。先检查真实控件矩形，再选择足够的控件尺寸或分页，不编造未消费的“轴字体”字段。绘图与静态默认通过不等于运行端动态采集已经验证。

## 数码管 numeric-indicator 的小数显示

`value` 是数值；`decimals` 控制保留的小数位数，`drawDecimalPoint` 独立控制是否绘制小数点。默认小数点关闭。需要显示 118.5 ℃ 时，针对当前控件使用 `{"value":118.5,"decimals":1,"drawDecimalPoint":true}`；0.42 MPa 则是 `{"value":0.42,"decimals":2,"drawDecimalPoint":true}`，单位用对应标签或已发布的格式字段，不塞进数值。

`cells`、前导零、正负号及数码管造型分别配置，不等于小数精度或点位缩放。只改 `decimals` 可能看见 1185/000042，红色末位也不是可读的小数点；必须看实际页面图，不能按源文件 value 推断显示正确。此规则在设计器与运行端均由 `SetDecimals` 和 `SetDrawDecimalPoint` 两个独立调用实现；不要求自动改写用户已有的无小数点风格。

## 仪表的量程、刻度和指针

### knob：嵌套范围与兼容字段

原生 `knob` 是旋钮仪表，不是slider、圆形进度或普通circular-gauge。新默认配置把范围保存在嵌套对象 `props.knob`，不是字面键 `knob.min`：

```json
{"knob":{"min":0,"max":100,"step":5,"value":30}}
```

设计器/运行端的 `BCGChartGaugeCatalog::normalizedGaugeProps` 会在缺少顶层字段时，将该对象的min/max/step/value映射为minValue/maxValue/step/value；已有顶层同名兼容字段优先。因此改范围前一次inspect读取`knob minValue maxValue step value`，不能只改嵌套max却留下旧maxValue覆盖它；原工程两套字段并存时保持其请求值一致，不清除其它未知配置。

按钮通过准确已发布的 `ui:set(cid, 数值字符串)` 更新当前显示值，回读用`ui:get`；不要在每次点击后把初始`knob.value`当作当前值。初始化要求立即准确可读的新页，可按原生生命周期设置实际初值；加/减、封顶策略来自按钮逻辑，不由刻度step自动执行。`pointerStyle/pointerOffsetFromCenter`是指针表现，不是值或百分比，仍查knob精确默认/字段。

用 `binding.set` 为原生旋钮配置读绑定和写绑定，按点表传入设备、地址、数据类型和长度。用 `widget.add.readOnly=true` 新建只读旋钮，或用 `widget.setMetadata` 修改已有旋钮的只读状态。验证交互写入时，在本地仿真中实际拖动并松开旋钮，再从同一绑定点位的独立 LCD 回读。脚本 `ui:set` 用于更新控件显示，设备写入需单独验证。

当前原生 knob 拖动用控件中心计算角度，按225°到-45°顺时针270°映射到量程，再按 `minValue + round((value-minValue)/step)*step` 吸附并限制在量程内；不是按鼠标横向距离直接加减。按下和移动更新当前显示，松开时才走最终写入和 click 动作。按钮回读应读取本次实际 `ui:get`，不沿用初始嵌套 `knob.value`；没有写绑定的交互只证明本地值/动作，不能算PLC写入。其它绘制角度、全部造型/只读/算法组合仍需按具体需求另外验证，不从默认角度拖动扩大承诺。

### circular-gauge / linear-gauge

`circular-gauge` 的 value 是仪表工程量，`minValue/maxValue` 是同单位量程，不是指针角度。`startAngle/finishAngle` 是刻度区的角度，默认 225/-45 表达一个开口圆弧；不要使用 value=90 表示“旋转90度”，除非业务量程恰好如此定义。

`step` 是数值刻度步进；`majorTickStep` 单独控制主刻度间隔，传入仪表的主刻度 API，不是像素宽度。`majorTickMarkSize/minorTickMarkSize` 才是刻度线尺寸。`textLabelFormat` 是 printf 风格格式，例如 `%.1f`，不是 edit 的 `%1` 模板。

`closedRange:true` 选择闭合量程，此时使用 min/max/startAngle 和 drawLastTickMark/animationThroughStart；它与普通 start/finish 开口刻度区是不同分支。`animationThroughStart` 是闭合量程动画跨起点的选项，不应当成“页面启动动画”开关。

```json
{
  "minValue": 0,
  "maxValue": 1.6,
  "value": 0.8,
  "step": 0.1,
  "majorTickStep": 2,
  "textLabelFormat": "%.1f",
  "startAngle": 225,
  "finishAngle": -45,
  "animationTimeMs": 200
}
```

正确：压力 0.8 MPa 配量程 0..1.6 MPa。错误：PLC 原始 800 直接配此量程，以为控件能从标题“MPa”推导除以1000。

多刻度/多指针使用 `scales[]/pointers[]`。每条 scale 可以覆盖 min/max/step/角度；每个 pointer 的 `scale` 是从 0 开始的刻度索引，不是仪表控件 ID。若显式提供数组，其成员值可能覆盖顶层缺省，因此不能只改顶层量程便断言所有副刻度同步改变。范围着色和指针属性应复制对应 gauge 默认/面板结构，不从 chart 的系列结构改名生成。

## 溯源与边界

- designer `src/workspace/bcg_chart_gauge/BCGChartPropertyDialog.cpp`：`buildGeneralPage/buildAxisPage/buildDataPage/buildDataTablePage/buildRealtimeBindingPage`、`applyToItem`。
- designer `src/workspace/bcg_chart_gauge/BCGGaugePropertyDialog.cpp`：`buildGeneralPage/buildDataPage/buildBindingPages`、`applyToItem`。
- runtime `src/widget_factory/controls/chart_control.cpp`：`configuredSeriesNames`、`runtimeSeriesDefinitions`、`populateMultiSeries`、`limitedChartRows`、单系列气泡/股票/三元/箱线分支、轴范围配置。
- runtime `src/widget_factory/controls/gauge_control.cpp`：圆形/线性仪表量程设置、scales/pointers、`SetClosedRange/SetTicksAreaAngles` 调用。

本页是跨族主语义，并不把全部 3D、箱线、极坐标、饼图百分比、指针样式枚举或目标平台渲染细节标为已逐项解释。专属额外字段仍从该 commandKey 的 authoritative/fields/field-evidence/source-contracts 分层查证。
