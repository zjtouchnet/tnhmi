# 按控件查用法

新建工程先独立设计，再查单个控件用法。保留真实工艺连接，重新计算设备位置和管线，不能照搬整屏。文件方式先运行 `python scripts/catalog.py controls search "交接备注" --limit 1`，有 exampleRef 时按目录、页名和 ID 调用 `python scripts/example_brief.py control-pages handover --id notes --pattern`。摘要中的 id、type 对应原文件的 widgetId、widgetType，原生属性在 props。内置读取工具可按 `assets/examples/目录/pages/页名.tui` 和同名 Lua 定位。input-selection-workbench 的页面在其 project 子目录。

表中“字段”仅提供配置用法。可按类型运行 `python scripts/catalog.py controls show recipe_view --compact` 取原生结构。不要据此声称已经配好数据源、资源、事件或现场设备。用户明确了图种时优先其要求。复用只读反馈时删除示例写入、跳转和测试值，按当前点表核对每个控件的设备、段、地址、类型和量程。

| 控件类型 | 常用叫法 | 目录/页/控件 | 用法与限制 |
|---|---|---|---|
| `bit_lamp` | 位指示灯 运行指示灯 二态指示灯 | control-pages/feedback/pumpLamp | 循环泵运行位读反馈，0/1 两帧；启动请求不得冒充运行状态。 |
| `word_lamp` | 字指示灯 多态指示灯 信号塔 三色灯 | control-pages/feedback/tower | 多态工况按值映射图库灯塔帧，先核对帧义；未知码不能显示正常。 |
| `color-indicator` | 色标灯 颜色指示器 | control-pages/feedback/care | 用橙色标明检修提醒，同时提供文字说明，色标本身不触发控制。 |
| `pro_h` | 横向进度条 水平进度条 横向进度 | control-pages/indicators/progress | 批次完成量除以计划量，值与量程同单位，分母为零显示待计划。 |
| `pro_v` | 竖向进度条 垂直进度条 纵向进度条 竖向料位 | control-pages/indicators/fill | 料位以 0 至 100% 输入，查看容器外形时用动态 SVG。 |
| `thermo` | 温度计 温度柱 热度计 | control-pages/indicators/temperature | 夹套温度取实际值，校验单位和高低限。颜色阈值不能替代事件报警。 |
| `circular-progress-indicator` | 环形进度条 圆环进度 圆形进度 | control-pages/indicators/completion | 单项完成度使用 minValue、maxValue、value；多项构成用环形图。 |
| `date` | 日期选择 日期框 日期选择器 交接日期 | control-pages/handover/inspected | 巡检日用 selectedDate，核对打开时默认值、日期范围和格式。 |
| `listbox` | 列表框 单选列表 交接项目 | control-pages/handover/subjects | 按项目 ID 和名称列出巡检项，选中行与保存值分别核对。 |
| `mult_edit` | 多行备注 巡检备注 交接备注 多行输入 | control-pages/handover/notes | 交接备注用多行文本，保留换行。编辑后另接提交和持久化。 |
| `barcode` | 条码 二维码 设备二维码 条形码 | control-pages/handover/assetCode | 设备编码生成 QR_CODE，编码和下方明文相同。扫码识别需单独输入通道。 |
| `mileston` | 里程碑 工序节点 生产节点 | control-pages/steps/stages | 节点按工序排，value 行含 title、content、color。实际起止时间用状态时间轴。 |
| `line_wait` | 等待进度 复核进度 等待条 | control-pages/steps/waiting | 复核 5 项完成 2 项，在运行端需 min=0、max=5、value=2。只给 segments 和 activeIndex 会整条灰色。 |
| `analog-clock` | 模拟时钟 指针时钟 当前时间 | control-pages/steps/clock | 显示本机当前时间，计时和采集时间另取时间源。 |
| `digital-clock` | 数字时钟 电子时钟 | 字段 | 值班区显示本机时间，按 dateTimeStyle 选择时间内容，不用于显示工艺数字。 |
| `numeric-datetime-indicator` | 日期时间指示器 | 字段 | 仅维护专门的日期时间显示，核对年月日顺序。普通读数优先文字 LCD。 |
| `numeric-indicator` | 分格数码管 | 字段 | 仅维护已有或明确指定的数码管，普通数值用 lcd 的 text 模式。 |
| `calendar` | 日历 月历 | 字段 | 按月查看巡检日期，联动查询时传明确起止时间，不把控件日期当记录。 |
| `breadcrumb` | 面包屑 层级导航 | 字段 | 厂区到机台逐级返回，items 使用实际页面 ID，核对父级目标。 |
| `cad` | CAD图纸 工程图纸 | 字段 | 本地设备装配图核对 source、address 和可用文件，禁止编造资源路径。 |
| `circle` | 圆形 正圆 | 字段 | 泵站定位标记，宽高相等，调 fill 和边框；需要灯态时用指示灯。 |
| `ellipse` | 椭圆 | 字段 | 罐体剖面端盖，设置宽高和 fill，跟随罐体移动。 |
| `color_brush` | 画刷 色块 | 字段 | 工艺分区底色用 fill，置于数据和按钮下方，禁止遮挡点击。 |
| `color_button` | 选色按钮 颜色选择 | 字段 | 配色编辑从 colors 选择，保存颜色值前先验证目标属性。 |
| `combo_button` | 组合按钮 组合动作 | 字段 | 本地多步操作用 comboButton.actions，定义失败停止与重入策略，独立核对每步反馈。 |
| `function_key` | 功能键 系统功能键 | 字段 | 打开已配置的系统窗口，核实 functionKey 的动作及权限，普通跳页用按钮。 |
| `dock` | 快捷栏 停靠栏 | 字段 | 底部高频入口核对 buttons 的 ID、图标、权限与事件，不复制空目标。 |
| `toolbar` | 工具栏 | 字段 | 常用操作用 buttons 和显示文字，禁用不可用操作，逐一测试授权。 |
| `tab` | 页签 标签页 | 字段 | 同屏切换子页，核对目标引用与 lazyLoadPages，禁止循环嵌套。 |
| `spliter` | 分割窗 分隔窗 分屏 | 字段 | 左右分区先确认 orientation 与左右页面引用，不放未创建的页面。 |
| `group` | 组合框 分组框 | 字段 | 同一区域的测点按组排版，移动后核对层级与子控件命中。 |
| `line` | 直线 引导线 | 字段 | 示意连接用 geometry 和箭头；管道流动用 pipe。 |
| `shape` | 几何图形 流程形状 | 字段 | 流程标记选择 shapeFamily 与几何模板，文字和图形边界分开核对。 |
| `map_view` | 地图 地图分布 | 字段 | 站点定位先确认 source.mode、坐标系及来源，空源给 emptyText，不虚构地点。 |
| `scene3d` | 三维场景 3D场景 三维组态 | 字段 | 设备布局查 scene3d.instances 和相机，按真实图库 ID、单位和设备绑定逐项检查。 |
| `inference` | 视觉推理 视觉检测 | 字段 | 先验证图像源和模型目录；默认关闭推理，核实类别后才配 resultBindings。 |
| `pdf` | PDF文档 PDF手册 | 字段 | 查看本地操作手册，核实 filePath、source 与发布资源。未提供时保留待配置。 |
| `video` | 视频监控 摄像头 | 字段 | 先确认授权视频源和解码能力；关闭 autoPlay，避免把口令写进画面。 |
| `web` | 网页浏览 网页控件 | 字段 | 仅在明确要求且有可信地址时显示网页，原生 HMI 画面不用网页代替。 |
| `svg` | 内嵌SVG SVG源码 | 字段 | 内嵌矢量内容使用 svg_cont；系统图库的动态仪表和容器用 picture。 |
| `sci_edit` | 代码编辑器 脚本编辑框 | 字段 | 脚本草稿选择 language 与行号，输入文本不得自动执行。 |
| `recipe_view` | 配方表 配方管理 配方列表 | 字段 | 先确认工程配方组、字段和权限，再核对列与记录。浏览和下发分开。 |
| `sync_plc` | PLC同步 数据同步 | 字段 | 核对 syncPlc 源、目标、字节数与触发条件，默认不执行，写入须有授权。 |
| `set_bit` | 位设置 位写入 置位按钮 | 字段 | 单独写命令位，确认置位、复位或按压释放行为，读回用反馈点。 |
| `set_word` | 字设置 写字按钮 字写入 | 字段 | 写模式码先核对字宽与允许值，不把显示序号当写入值。 |
| `multi_state_switch` | 多态切换 多状态开关 | 字段 | 离散状态核对 imageStates、写值及反馈地址。物理档位另查分档示例。 |
| `toggle_switch` | 旧式切换控件 | 字段 | 维护 offText 与 onText 的双态映射。新建普通切换优先内置 switch-gauge。 |
| `knob` | 连续旋钮 调节旋钮 | 字段 | 连续调节先设 knob.min、max、step、value，离散档位用分档选择器。 |
| `circular-gauge` | 原生圆表 圆形仪表 | 字段 | 原生圆表核对量程与刻度，普通压力指针优先图库动态 SVG。 |
| `linear-gauge` | 线性仪表 直线仪表 | 字段 | 长条量程展示先核对 minValue、maxValue 和主刻度间距，进度百分比用 pro_h。 |
| `time-gauge` | 时间仪表 | 字段 | 先核对宿主时间表的显示和支持字段，不用于计算加工周期。 |
| `chart` | 通用图表 | 字段 | 先按数据选具体命令，使用对应 bcg.commandKey，不用通用 chart 默认值猜测序列。 |
| `area3d-chart` | 立体面积图 | 字段 | 小时负荷以 x 为时段、y 为功率，三维适合展示，读差值优先平面折线。 |
| `bar3d-chart` | 立体条形图 | 字段 | 设备排名以 x 为名称、y 为数值，排序后检查显示方向和遮挡。 |
| `doughnut3d-chart` | 三维圆环图 | 字段 | 同一总体按 x 名称和 y 数量分片，验证非负、总量与图例一致。 |
| `funnel3d-chart` | 立体漏斗图 | 字段 | 逐级通过量按 x 工序、y 件数，验证上下顺序与损失，回流不可直接相减。 |
| `line3d-chart` | 三维折线图 立体折线图 | 字段 | x 分类对应 y、y2 同单位序列，密集采样优先平面 BCG。 |
| `long-data-chart` | 长数据图 大数据曲线 | 字段 | 长序列按时间顺序提供 x 和 y，保留峰值，先测试刷新开销。 |
| `nested-doughnut-chart` | 嵌套环图 多层环图 | 字段 | 分层构成核对每圈分母和类别，先确认宿主层级格式，避免重复求和。 |
| `polar-chart` | 极坐标图 | 字段 | 按方位输入 x 角度和 y 幅值，检查 0 度和一圈的接缝。 |
| `pyramid-chart` | 金字塔图 | 字段 | 层级展示用 x 类别、y 规模，核对顶底方向。 |
| `pyramid3d-chart` | 三维金字塔图 | 字段 | 看层级规模，x 类别、y 数量，精确比较优先平面条形图。 |
| `smart-bar-chart` | 智能条形图 | 字段 | 多指标同单位分组对比，x 分类、y 和 y2 数值，不混用百分比与件数。 |
| `smart-bar3d-chart` | 三维智能条形图 | 字段 | 同类目多列使用 x、y、y2，确认前后系列都能看见。 |
| `stock-chart` | K线图 开高低收 | 字段 | 按时间桶汇总开高低收，先核实 y 至 y4 顺序，y5 成交量不能随意补零。 |
| `ternary-chart` | 三元图 三角坐标图 | 字段 | 三组分按 x、y、y2 提供，同一行相加为 100%，缺测不归零。 |
| `torus3d-chart` | 三维圆环体 圆环体图 | 字段 | 同一总体按 x 分类、y 权重，避免立体侧面掩盖小占比。 |
| `rect` | 矩形 面板底板 | control-pages/output/w1 | 按主题设置标题栏与边框，背景先放置。 |
| `label` | 标题标签 文本标签 | control-pages/output/w3 | 标题和单位独立排版，核对对比度和长文裁切。 |
| `button` | 普通按钮 | control-pages/history/first | 切换本地时间窗口，按当前 ID 重命名对应 Lua 回调，删除旧跳页。 |
| `event_view` | 报警表 | control-pages/alarms/alarmsList | 报警确认须配项目事件源和存储。 |
| `histogram-chart` | 直方图 | control-pages/distribution/bins | 按等宽连续区间统计数量。 |
| `boxplot-chart` | 箱线图 | control-pages/distribution/spread | 比较各组分散程度，先备齐五数。 |
| `picture` | 动态图 | control-pages/water/tank | 按测量值显示液位，普通图片不绑定。 |
| `historical-line-chart` | 历史曲线 | control-pages/history/samples | 按采样时间筛选窗口，并明确实际保存范围。 |
| `column-chart` | 分组柱图 | control-pages/output/grouped | 同量纲并排比较，互斥分量堆叠改查 quality 的 mix。 |
| `column3d-chart` | 三维柱状图 | control-pages/output/volume | 同批数据的立体展示，注意后排遮挡。 |
| `area-chart` | 面积图 | control-pages/power/usage | 按时段展示负荷，面积从零起。 |
| `doughnut-chart` | 环形图 | control-pages/power/share | 展示同一时长内的各状态占比。 |
| `bar-chart` | 横条图 | control-pages/quality/rank | 按类别排名并核对排序方向。 |
| `gant` | 甘特图 | control-pages/schedule/plan | 按实际计划的起止时间排程。 |
| `prograss` | 工单进度 | control-pages/schedule/complete | 计划量大于零时计算完成率。 |
| `state_timeline` | 状态时间轴 | control-pages/states/lanes | 同机台状态区间不能重叠。 |
| `event_timeline` | 事件时间轴 | control-pages/states/records | 单次事件使用发生时刻、标题和说明。 |
| `pipe` | 动态管道 | control-pages/water/lineA | 以有效反馈控制流动，真实流量取流量计。 |
| `funnel-chart` | 漏斗图 | control-pages/yieldview/funnel | 逐步损耗按实际显示核对上下方向。 |
| `bubble-chart` | 气泡图 | control-pages/yieldview/bubbles | 两个坐标与一个大小指标各有独立含义。 |
| `pie-chart` | 平面饼图 | energy-share/share/flat | 同一总量各分项，图内显示名称与值。 |
| `pie3d-chart` | 三维饼图 | energy-share/share/depth | 多类别比较时避免立体遮挡。 |
| `lcd` | 数字读数 文字液晶 | energy-share/share/total | 读数采用 text 模式，保留单位和有效位数。 |
| `edit` | 输入框 参数输入 | external-service-config/home/gain_input | 针对量程校验并开启触摸输入，只取输入框。 |
| `grid` | 表格 数据表 | external-service-config/home/samples_grid | 数据列与行键一致，不继承外部连接。 |
| `container` | 原生容器 | gallery-state-comparison/home/tank_0 | 维护原生容器，新增液位优先图库 SVG。 |
| `line-chart` | 实时折线 实时趋势 | process-trends-dark/detail/temperature | 密集双曲线按同一时间基准重算，按主题选配色。 |
| `timer` | 定时器 | pump-station-business/home/page_timer | 周期刷新应在离页停止，不用触发次数推算经过时间。 |
| `switch` | 原生开关 | pump-station-business/home/pump_switch | 维护既有切换，读写点分别核对。 |
| `switch-gauge` | 内置切换 | svg-selector/flat_2/toggle0 | 普通两态切换只配一次 toggle，回显跟随读回。 |
| `tree` | 树形目录 设备树 | tree-list-static/home/hierarchy_tree | 层级数据使用节点和 children，保持 ID 唯一。 |
| `ui_list` | 模板列表 | tree-list-static/home/rows_ui_list | 行字段与模板内控件 ID 匹配。 |
| `list_view` | 列表视图 | tree-list-static/home/rows_list_view | 每行一条记录，检查空状态和滚动。 |
| `combobox` | 下拉选择 | input-selection-workbench/project/home/gear_select | 按实际写入码选择，区别序号、文本和值。 |
| `checkbox` | 勾选框 | input-selection-workbench/project/home/allow_op | 多个独立条件逐项确认，不当互斥选择。 |
| `radiobutton` | 互斥单选 | input-selection-workbench/project/home/mode_manual | 同组只选一项，实际模式以反馈为准。 |
| `slider` | 滑块 滑动调节 | input-selection-workbench/project/home/output_slider | 连续调节限定范围、步长，写入频率独立控制。 |
