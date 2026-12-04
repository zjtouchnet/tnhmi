# 专用控件语义：多行编辑、等待条、分隔条和 BCG 指示器

本页补充几个不能仅凭名称和默认值理解的控件。字段的精确拼写、默认值和类型仍以
`catalogs/controls/authoritative/<type>.json` 与 `fields/<type>.json` 为准；这里说明字段之间的行为关系。

## `mult_edit`

- 用户说“多行文本框 / 多行输入框 / multiline text input”时，先查专用 `mult_edit` 目录；不要只因通用“文本”搜索命中 `edit` 就用普通输入框替代。明确要求普通输入框开启多行模式时，才沿用 `edit` 的该模式。用户无需提供内部类型编号。
- 新增时保留原生默认 `readOnly=false`。给出初始文字或说“显示两行”不等于要求锁定录入；未要求只读时不能自行把顶层或属性中的只读开关改为 `true`。
- `mult_edit` 固定创建多行纯文本编辑器。即使 `props.multiline` 缺失或为 `false`，它仍是多行控件；普通 `edit` 才由 `multiline` 决定单行/多行。
- 文本使用 `props.value`（兼容 `text`）显示；`placeholder` 只在没有正文时显示。运行时绑定更新默认替换全文，不是追加。
- `appendOnValueChange=true` 仅用于旧工程导入兼容：非空的新绑定值会追加为新段落。新建工程不要设置它。
- 自动换行方式是单词边界优先、必要时任意位置换行；对齐来自通用文本对齐设置。不要给它添加 `sci_edit` 的词法、行号、代码补全属性。
- 有有效写绑定时，写绑定是可编辑性的权威来源；旧工程残留的 `readOnly=true` 不应阻止写入。没有写绑定时，显式 `readOnly=true` 才锁定编辑。
- `codeStyle` 出现在默认快照中，但当前运行时创建路径没有用它切换为代码编辑器；需要代码语义时使用 `sci_edit`。

多行正文明确保存`value`。JSON的`\n`转义在解析后形成实际换行，不要把正文做成包含字面反斜杠n的字符串。`ui:set`替换全文；需要追加时从真实`ui:get`取旧正文后拼接，不能把placeholder或反馈用的`<empty>`写回正文：

```lua
local previous = ui:get("record_text")
local nextText = (previous == "" and "" or previous .. "\n") .. "巡检：通过"
if not ui:set("record_text", nextText) then
    ui:set("status_label", "正文写入失败")
    return
end
local actual = ui:get("record_text") -- 用实际结果更新本页反馈
```

空正文追加不产生开头空行；清空后实际get应为空，placeholder仍可见，但不是正文。追加只操作文本目标，不能顺带重置旁边group的标题。修改只读、字体、颜色时保持原内容和旧回调；恢复按钮恢复内容，不应回退本轮外观配置。

**运行器版本边界**：旧多行初始化在应用writeDevice等动态属性时丢失Qt内置readOnly配置，可能出现props.readOnly=true、无写绑定，却实际readOnly=false。配套运行端源码已在多行分支初始化前保存配置回退值，不将软键盘导致的物理只读当配置；保留写绑定优先规则，未改单行编辑器。隔离QA已核对实际只读初始化和脚本替换正文仍成功；这不等于正式随包运行器已替换，不能让AI把readOnly改false或禁用整个控件绕过。用户键盘输入拦截、运行时动态改readOnly后再变更绑定、真实PLC与软键盘组合尚未验收；不能从脚本更新成功推成用户也可输入。

## `line_wait`

这是默认目录仍保留旧段式字段的兼容控件；按当前运行器的实际字段生成，不把旧默认当成完整绘制契约：

- 运行时以整数读取 `min`、`max`、`value`，画出从左向右的实心进度矩形。新页显式给出三者，即使默认/authoritative目录没有列出这些键，也不能据此改用activeIndex。不要改写原始默认快照或把运行时字段伪装成默认值。
- 当前比例为 `clamp((value-min)/(max-min), 0, 1)`，不是旧资料中的value/range；非零起点可用。必须`max > min`；范围无效时仍有底色，但不绘制高亮，不代表已完成。例：10..110，值60是真正50%；低于起点只夹取画面比例，真实ui:get仍可回0而不是10。
- 默认快照提供的`segments`、`activeIndex`未被当前绘制路径消费；它也不是自动循环的等待动画。
- 高亮优先`highlightColor`，无效时回退`fillColor`；未完成区依次取非空`dimColor → grayColor → backgroundColor`，最终回退灰色。grayColor当前会参与底色，不能把它与未消费的segments/activeIndex一起当成无效字段。要换配色，改实际生效字段，不能只改被有效highlightColor或dimColor遮住的回退值。
- 控件自身不是输入按钮，不能据普通按钮调用ui:set成功宣称写绑定/控件点击动作已验收。脚本可以设置主值后从ui:get真实回读，再看实际填充；初值及min/max可能仅在控件保存配置中，没有同名Qt动态属性镜像。getProp/属性快照为空不等于正文配置没生效，不能为补镜像随意改程序；同时核对真实get、配置及实际PNG比例。

```json
{"min":10,"max":110,"value":60,"highlightColor":"#2563EB","grayColor":"#CBD5E1"}
```

量程修改还要维护按钮语义：若改20..220，半程应120、完成220、恢复20，新增四分之一为70；不能只改max而保留旧“半程60”。同批合并相关常量或回调，保留其它函数、绑定和未知字段，恢复不回退新配色。该例是确定值显示，不是时间/采集百分比换算或自动等待动画。

普通模型若要表现“未知时长的等待”，应选真正支持 marquee 的 `circular-progress-indicator`；不要把 `line_wait` 的名字当成动画能力证明。

## `spliter`（历史拼写）

- 类型名必须写成历史兼容拼写 `spliter`，不能改成 `splitter`。
- 它是一根可拖动窄条，不是容器，也不会创建左右或上下窗格。
- `orientation="horizontal"`（以及除 `vertical` 外的值）表示左右分隔：控件画竖线、光标水平调整，拖动时修改 `left1..left5` 与 `right1..right5` 所指同级控件的宽度和 x 位置。
- `orientation="vertical"` 表示上下分隔：画横线、光标垂直调整，目标字段改为 `top1..top5` 与 `bottom1..bottom5`。
- 每个目标值必须是该分隔条父控件下的直接子控件 ID；空值、找不到的 ID、自身 ID 会被忽略。
- 默认快照只列到第 4 组，但运行时兼容第 5 组。若要使用 `left5/right5/top5/bottom5`，必须做设计器保存再载入与运行时拖动验证，不能只依赖默认快照。
- 拖动只改变当前运行时几何，不等于持久修改 `.tui` 布局。

## `circular-progress-indicator`

- `minValue/maxValue/value` 定义确定进度；`maxValue` 必须大于 `minValue`。`animationTimeMs` 是设置确定进度时的过渡毫秒数。
- `shape` 枚举：`arc`、`circle`、`line`、`pie`、`gradient`、`dots`；未知值回退 `arc`。
- `marqueeStyle=true` 时不再用 `value` 设置确定位置，而是按内部相位刷新；`marqueeSpeed` 在 0..1 内越大循环越快，未设置/不大于 0 时约 3 秒一圈。
- `progressWidth` 控制进度笔画宽度；`fadeColor/fadeSize` 控制尾迹变化；`clockwiseRotation`、`startAngle`、`angleRange` 控制方向和角域。
- `percentageFormat` 是 BCG 数字格式串，不是 Qt `%1` 占位模板。默认 `%1.0f%%` 表示零位小数百分比。
- `progress.*` 是带点的字面键，必须整体保存，不能展开为嵌套 `progress` 对象。
- 该控件是读显示，不支持写绑定或点击动作。

## `switch-gauge`

- `value > 0.5` 视为开，否则为关。
- `style` 枚举：`rectangle`、`rectangleNarrowGutter`、`roundedRectangle`、`roundedRectangleNarrowGutter`、`circle`、`circleNarrowGutter`；比较不区分大小写，未知值回退矩形。
- `drawTextLabels` 决定是否显示 `onLabel/offLabel`；`animationTimeMs` 是拨动动画时长。
- `switch.*` 均为带点的字面键；分别控制槽、开关状态、滑块、标签和边框颜色。`visualManagerTheme=true` 允许 BCG 视觉管理器主题参与绘制。
- 虽然默认目录将它标为无写绑定，当前运行时具有交互写入路径。仅在完整写入配置存在时才应作为输入控件：`readOnly` 会禁止交互，点击根据 `write.algorithm.type` 的 `setOn`、`setOff`、`toggle`/`toggle2` 生成 1/0，并在写失败时遵循统一写控制器策略。
- 该差异有明确的源码层次：默认快照的 `supportsWriteBinding=false` 来自 `WidgetDefaults.cpp::supportsWriteCapability`，不是所有专用属性页的能力总表。当前 `BindingDropUtils.h::usesBitWriteBindingPageForDrop` 包含 `switch-gauge`，设计器走 `BitWriteBindingPropertyPage`，不是通用写绑定页。不要修改原始快照标志，也不要仅据该标志把用户要求的 BCG 操作开关替换成图片或普通开关。
- 状态显示明确设置 `readOnly=true`；用户要求操作时设置 `readOnly=false`，依照位写页保存完整 `writeDevice` 和 `write.algorithm`，见 [读写绑定](../devices/bindings-and-value-sources.md)。生成本身不依赖真实 PLC；本地 LB 可以验证本地写入，真实 PLC 的写成功仍必须在目标采集链路核实。外观、`ui:set` 更新或静态预览不等于点击写入通过。

## `color-indicator`

- 这是只读颜色状态指示器，不是 `color_button`，也不提供用户选色。
- `style` 只有 `ellipse` 与 `rectangle`；其它值回退椭圆。`stretched` 控制 BCG 指示器拉伸，`opacity` 范围建议 0..1。
- `fillColor`、`gradientColor`、`borderColor` 分别是主填充、渐变和边框色。
- `flashing=true` 且 `flashTimeMs>0` 时按该毫秒间隔在正常透明度和 0 之间切换。`flashCount=0` 表示持续闪烁；正数表示完成指定次数的亮灭循环后保持点亮。
- 它没有独立 `value` 默认字段；若要根据 PLC 数值映射多种业务颜色，应使用动画/状态规则改变颜色字段，不能假设它自动解析状态码。

## 生成检查清单

1. 用 `catalog.py controls show <type>` 取得字段和本页路由。
2. 保持 `bcg.commandKey`、`bcg.kind` 以及所有带点键的字面拼写。
3. 不把展示属性当作采集、报警或写入能力。
4. 涉及 `spliter` 拖动、`switch-gauge` 写入、闪烁/跑马灯计时的工程，离线检查后仍需设计器和运行时验证。

## 溯源

- runtime `src/widget_factory/controls/edit_control.cpp::createEditControl`、`CBoundPlainTextEdit`。
- runtime `src/widget_factory/controls/line_wait_control.cpp::CLineWaitControlWidget::paintEvent`。
- runtime `src/widget_factory/controls/spliter_control.cpp::CSpliterControlWidget`。
- runtime `src/widget_factory/controls/gauge_control.cpp::configureProgress`、`configureSwitch`、`configureColorIndicator`、`CGaugeControlWidget`。
