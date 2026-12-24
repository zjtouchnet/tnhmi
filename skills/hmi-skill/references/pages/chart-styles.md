# 原生图表与页面配色

## 采样和跨页验证

- 图表窗口、采样周期、刷新周期分开。使用环形缓冲时分开维护下一写入位置、有效数量和采样时刻。按最旧到最新的顺序读取已写入样本。时间桶跳过时不能直接用经过的桶数当有效样本数。
- 现场点只显示实际采样和时间戳，缺数或坏质量不能默认为零。授权的本地演示若跨越多个采样时刻，按时间顺序推进并在每个边界记录当时的状态。不要用最后一个值填满中间的空洞，也不要把开机前的预置数据当作历史。
- 实测无样本、首样本、跨页停留超过两次采样、切回、缓冲回绕、计数类型上限前后和长短窗口切换。不要将取模后的槽号当作累计样本数，按运行时长选择计数位宽。核对最新样本与对应时刻的测量值，确认图例和系列一一对应。多条独立曲线同时突然归零时先查空槽和数据类型。

## 选型与样式

先按[数据含义与复用边界](visual-selection.md)选图，选定浅色或深色后同时复用页面、面板、图表、按钮和图例。已有工程沿用用户指定的主题。示例中的截图用于对照，工程使用可编辑的原生控件。

| 用途 | 推荐控件与页 | 深色 | 浅色 |
|---|---|---|---|
| 密集双曲线、时间窗口 | BCG `line-chart`，`pages/detail.tui` | [工艺曲线](../../assets/examples/process-trends-dark/README.md) | [工艺曲线](../../assets/examples/process-trends-light/README.md) |
| 少量展示数据 | 系统图库 SVG，`pages/summary.tui` | [展示页](../../assets/examples/process-trends-dark/summary.png) | [展示页](../../assets/examples/process-trends-light/summary.png) |

直接运行 `python scripts/example_brief.py process-trends-dark detail --type line-chart --pattern` 获取曲线控件 ID 和数据字段。用该 ID 在本地读取单个控件，重新绑定业务数据。

两个曲线示例目录分别为 `assets/examples/process-trends-dark/`、`assets/examples/process-trends-light/`，同名 .lua 提供数据。内置 DSH 查说明和页面源码，跳过 PNG 预览。

平面 `pie-chart` 和三维 `pie3d-chart` 共用[一个示例页](../../assets/examples/energy-share/pages/share.tui)、[一份脚本](../../assets/examples/energy-share/pages/share.lua)和[运行预览](../../assets/examples/energy-share/preview.png)。只需要一种时仅生成该种，不复制整个对照页。

## 统计与质量图

- [班次分析](../../assets/examples/control-pages/README.md)使用浅色主题 25，面板白色，正文 #102945。多系列分组把 customSizePercent 设为 100，以免柱子重合。堆叠用 chart.sub_type=stacked。手工图例随实际主题核对，环形图使用主题 22。
- [质量分析](../../assets/examples/control-pages/README.md)的气泡示例在 0–100 和 0–110 的轴范围设 bubbleScale=2400，其他范围必须重看大小和遮挡。箱线图零轴横穿箱体时单独排列组名。当前漏斗示例最后一行画在顶部。历史图在约 990 像素宽展示 30 点，核对首末样本，长窗口优先用普通 BCG 曲线。
- 深色可参考[双曲线](../../assets/examples/process-trends-dark/README.md)与[设备联动](../../assets/examples/control-pages/README.md)。暗色标题栏 #071C3C、强调色 #26E1FC，保留正文反差。先用截图检查多系列是否可区分，再决定是否使用深色主题。

## 文件结构速查

- 原生 BCG 在 .tui 中为 `widgetType:"chart"`，`props` 用扁平键 `"bcg.kind":"chart"` 和 `"bcg.commandKey"` 区分 `line-chart`、`pie-chart`、`pie3d-chart`。控件查询或添加工具按其契约选具体图种。不要把命令名直接写为 .tui 的 widgetType。示例里的 themeStyle 为字符串。
- 双线 `"chart.series":["供水","回水"]`，`value` 为行数组，例 `[{"xValue":0,"y":40.5,"y2":34.45},{"xValue":1,"y":41.67,"y2":35.41}]`。密集数据用 Lua 循环生成，无需把数百行写进提示或工程。见 [detail.lua](../../assets/examples/process-trends-dark/pages/detail.lua)。示例从页面初始化调用 showTrend(30)。
- 深色 SVG 摘要 `chart_trend_straight_dark.svg` 使用 `picture`，`pic_options["json-value"]` 是 JSON 字符串，内容如 `{"columns":["label","供水","回水"],"rows":[["0",40.5,34.45],["1",41.67,35.41]]}`。列定义随图库模板定。
- 饼图 `value` 如 `[{"x":"循环泵","y":46},{"x":"风机","y":27}]`。运行更新用 `local c=CLuaChartUtil()`，确认 `c:setWnd("",控件ID)` 成功，再 `c:setOption("value",行数组JSON字符串)` 并 `c:redraw()`。同页多图分别定位，别把一个图的句柄当成全部图。

## 饼图

- 默认采用深蓝底的高对比方案。平面饼图按类别固定用蓝 #005BFD、橙 #F67420、青 #01777E、灰蓝 #5177AD，图内用白字。深底图例可对应提亮为 #0060FF、#F87722、#14ACB7、#7495C3。浅色页面保留这套扇区色，避免改用亮青、黄、浅蓝组合。三维与平面保持相同类别顺序。
- 当前原生控件按整套 BCG 主题着色，无法逐项复现上述色值。示例以 `themeStyle=22` 验证交互，实际扇区和图例为 #5B9BD5、#ED7D31、#70AD47、#A5A5A5。不要把该主题当成目标配色，不要虚构颜色字段。换主题后应根据运行截图同步明细色块，并清楚告知色差。
- 两种饼图都用 BCG。默认在图内用无底框小字显示名称与电量。原生标签能清楚显示时，用 `label.position="center"`、`label.content="categoryName"`，关闭边框和引线，x 用名称、换行和读数，y 保持数值。若主题的原生字色接近底色，可参照示例关闭内建文字，用透明 label 关联同一批数据，按扇区中角重新定位。标签比明细小；核对小扇区和切换后的排版。
- 深色页底 #071421，面板 #0B243B，正文 #F4FAFF，次文字 #C0D6EA。浅色页底 #E9EFF6，白面板，正文 #112741，次文字 #415B76。三维饼图采用 `pieAngle=42`、`heightPercent=75`。调整尺寸或倾角时同步校准标签。
- 图、LCD 合计和明细来自同一批次。固定行序、关闭 `dataPointsSorting`。接入现场时检查数据质量、非负值和总量，总量为零时清除旧读数并提示无数据。密集分类用条形图。

## 曲线

- 大数据量、连续更新优先原生 BCG。示例用 `chart.series` 配合数值分钟 `xValue` 和 `y/y2`，按窗口设置横轴上限与主刻度，在 Lua 中整批更新后重绘。切换到长数据或历史图时单独核实系列配置和回读，不能假定静态 y2 会自动成为第二条曲线。
- 深色主题 21，页底 #091724，绘图区和面板 #10253A。浅色主题 25，页底 #EAF0F6，白色绘图区和面板。开启抗锯齿，线宽 3，关闭密集标记和交替色带。保留采样的真实峰谷。
- 少量概览用相同明暗版本的图库资源，按[图片绑定](picture-data-binding.md)核对各自的 `json-value` 列。详见[图表属性](property-charts-gauges.md)。
