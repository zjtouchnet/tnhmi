# 条码、LCD、进度、温度与数值指示

## barcode

`barcodeDetailType` 优先于 format，二者均空才按 barcodeKind 选默认码制。新工程让 barcodeDetailType/format 一致；二维码例子使用 QR_CODE、barcodeKind=2d。barcodeValue/content 是编码文本（运行时动态 value 也参与当前值更新），不能把内容说明当码制。showText 控制人眼可读内容，showType 控制码制名称，不改变编码。

```json
{"barcodeKind":"2d","barcodeDetailType":"QR_CODE","format":"QR_CODE","barcodeValue":"PUMP-A-001","content":"PUMP-A-001","showText":true,"showType":false}
```

错误：只改 format=CODE128 但保留 barcodeDetailType=QR_CODE，仍可能使用二维码。不要把字符串已经能显示当扫描器可读证明；当前主路径调用 Zint 真正编码，但尺寸、留白、对比度、码制输入规则及目标扫描器仍要验证。减少 widget 高度会压缩编码区，不能靠 showText=false 保证任何小尺寸都可扫。

### 动态内容与清空的兼容取值边界

运行器绘制时优先取动态`content → barcodeValue → value`的非空内容，再回退保存配置；而`ui:get`通过`value → content → barcodeValue`取第一个非空值，两条路径不是同一个优先顺序。默认快照有content/barcodeValue，不能留下与业务内容不一致的旧默认；若脚本已动态写入这些别名，随后只改value也可能与码图不一致。已有工程先检查真实字段，不删除未知字段或绑定。

**现有配套运行器已实测的清空边界**：`ui:set(cid, "")`产生有效的空运行value，绘制器立即清空整个码区；但`ui:get`会跳过空串，继续读到保存的content/barcodeValue，反馈可能又出现初始码。不能据返回成功/空白PNG声称读取也为空，更不能在反馈中硬编码空值。无需修改原生程序的兼容处理是：对确实存在的content/barcodeValue用已有`ui:setProp`清空，同时清空value；检查每次调用，再从真实`ui:get`确认。以下是单控件路径，另一只码同理；多控件操作并非事务：

```lua
local okValue = ui:set("linear_code", "")
local okContent = ui:setProp("linear_code", "content", "", true)
local okAlias = ui:setProp("linear_code", "barcodeValue", "", true)
if not okValue or okContent ~= 1 or okAlias ~= 1 then
    ui:set("code_status", "条码清空失败")
    return
end
local actual = ui:get("linear_code")
ui:set("code_status", actual == "" and "<empty>" or actual)
```

这是案例脚本对当前取值行为的兼容，不代表原生getter的空值回退已经修复。恢复或切换批次后仍要核对实际码图和真实回读，不能只确认动态value存在。`showText=false`仅隐藏人眼可读内容，`showType=true`仍可显示码制标签；两者都不清空编码载荷。修改CODE128→CODE39时同步detailType/format和相关说明，按目标码制使用合法内容，本例只用大写字母、数字、连字符，不据QR可编码文本推断所有一维码也接受。

## lcd 与 numeric-indicator 不是同一个控件

给 LCD 留出工艺量程、负号和小数点所需的显示宽度。控件按可用空间缩小字号，读数无法完整显示时显示省略号。采集质量失效时，运行端显示横线，质量恢复后重新显示读数。
AI 新增只读工艺读数时默认用原生 `lcd` 并设置 `displayStyle:"text"`。设计器与运行器使用 `textStyle` 的字体和颜色显示完整读数，读绑定、工程量换算和 Lua 读写沿用 LCD 契约。名称和单位用相邻 `label` 标注。数值输入使用 `edit`，布尔报警用原生 `bit_lamp` 配合报警标签。

`displayStyle:"segments"` 使用 Qt 段码外观，`segments` 设置可显示的数字位数，`segmentStyle` 选择 `outline`、`flat` 或 `filled`。`textStyle.color` 设置前景色，`textStyle.backgroundColor` 优先于控件背景。`displayMode` 可配置 `dec`、`hex`、`oct`、`bin`。

```json
{"value":"128.8","displayStyle":"text","textStyle":{"size":24,"color":"#183047","backgroundColor":"#E8EEF5"}}
```

错误：segments=7 以为选择“七段码”，却改变了可显示位数。预留负号、小数点和可能的最大值宽度，并验证溢出显示。

### LCD 明确配置与动态写值

设计器连接模式通过 `hmi_capability_query` 查询 `displayStyle` 和其他需要的字段。修改显示方式时只改外观属性。`value` 和读绑定继续使用原控件的数据类型和量程。

按设备点表把寄存器值换算成画面标注的工程单位。原值每单位为 `0.1 ℃` 时，在 `props.readExpression` 设置 `return value / 10`。原值每单位为 `0.01 bar` 时用 `return value / 100`。保留已保存的 `readDevice` 地址、类型和长度。用真实运行端对照 PLC 原值和 LCD 读数，例如原值 315 显示 31.5 ℃，原值 270 显示 2.70 bar。若要求显示固定位数，另核对实际画面上的小数位。

动态数值使用已有 `ui:set(cid, "-5.25")`；动作路径使用 `ui:executeAction("control.update", {target=cid, property="value", value={sourceType="constant", constant={value=42.75}}})` 并检查布尔返回值。从 `ui:get` 真实反馈，同时确认LCD实际像素变化，不能只看返回成功或属性存在。`intValue`是Qt的整数取整回读，不是小数精度证据。

**运行器版本边界**：已发现旧原生 `ui:set` 和 `control.update` 直接调用基类 `QLCDNumber::display`，虽能改变数值回读，却不刷新绑定LCD的自绘缓存，导致大号数字停在旧值；`ui:setProp(cid,"value",...)`也走同一路，不能作为绕过。配套运行端源码已改为优先调用派生控件可写的QVariant `value` setter，普通QLCDNumber保留原路径；隔离QA已核对95、-5.25、80及动作42.75的回读和像素。该证据不代表正式随包运行器已更新：遇到旧版本应报告原生缺口，不能换成标签、伪造反馈或改案例地址掩盖问题。不要把本节当成新增API。

BCG numeric-indicator 的 `cells` 才是其数码单元数，decimals 为小数位数，drawSign/drawDecimalPoint/drawLeadingZeros 各自控制符号/小数点/前导零，digitType 控制字符段型，animationTimeMs 为数值变化动画时长。drawInvisibleSegments/invisibleSegmentsOpacity 控制未亮段，不是控件整体透明度；displayMode 不能从 lcd 机械复制到它。其完整颜色/格式枚举查当前 gauge 专属记录。

## prograss、pro_h、pro_v、slider

保留真实类型拼写 `prograss`。这组进度条使用整数 range/value；不要假设能直接以0.35绘制浮点百分比。量程是minimum/maximum，`vertical` 表达方向；range 兼容字段 min/max/step 的解析也存在，生成时不要保留两套冲突值。

进度的填充比例与文本分开：`displayFormat:value` 显示当前值；value_max 显示“值/最大值”；percent_value_max 同时显示百分比及值/最大值；默认 value_percent 实际为百分比文本。旧的非空 `format` 优先，支持 QProgressBar 的 `%v/%m/%p`，不是 edit 的 `%1`。showPercent 关闭的是可见文本，不是禁止比例计算。

```json
{"minimum":0,"maximum":200,"value":50,"displayFormat":"percent_value_max","showPercent":true,"fillColor":"#2563EB","emptyFillColor":"#E2E8F0"}
```

正确：填充25%，显示当前50/最大200。错误：value=50 就断言显示50%，或把 unit 改成温度后认为比例算法发生变化。

slider 的 step 是整数键盘/单步增量，不是采样周期；readOnly 与顶层只读状态共同控制交互。它没有自己的不透明背景面板，不能用 backgroundColor 当条带背景方案。写入目的地见绑定专题，不要把移动滑块等同真实设备已接收。

鼠标拖动按原生滑槽/滑块几何映射到整数范围，不保证结果是 `step` 的整数倍；例如 `step=5` 也不能据此断言拖动值必为0/5/10。`orientation:"vertical"` 与 horizontal 的坐标方向不同；默认非反向的垂直滑块向上增大。检查真实拖动时从当前滑块中心开始，核对移动后的原生value，再由真实按钮 `ui:get` 回读；不要用 `ui:set` 或“更新成功”文字替代拖动。修改量程后以新范围解释同一像素距离，旧截图和旧数值不能直接复用为新范围的验收结果。

## thermo

`minimum`、`maximum`、`value`、`lowAlarmValue`、`highAlarmValue` 是同一工程单位的数值；属性页数值编辑器范围为 `-1e12..1e12`，保留3位小数。接受属性页保存前必须满足 `maximum > minimum`。填充比按 `(value-minimum)/(maximum-minimum)` 计算并限制在0..1；超量程值不会填出控件，但读数仍可显示原值。`decimals` 是整数 `0..6`；`unit` 是仅供拼接显示的字符串，不做摄氏/华氏或其它单位换算。

有限选择项与含义：

- `style` 是字符串枚举：`standard`（工业柱形）、`classic`（带球泡）、`segmented`（分段柱形）、`compact`（紧凑读数）。`compact` 不绘制刻度；属性页在此样式下禁用刻度编辑，`bulbSize` 只对 `classic` 启用，`cornerRadius` 在 `segmented` 下禁用。
- `orientation` 是字符串枚举 `vertical` / `horizontal`。`scalePosition` 的属性页选择随方向变化：纵向 `left/right/none`，横向 `top/bottom/none`；保存的值是 `scalePosition` 本身，绘制器会把横纵相对侧归一化。运行时接受的侧值并集为 `left/right/top/bottom/none`。
- `valuePosition` 的保存值是 `top/bottom/left/right`。属性页另提供“Do Not Show”，该项只把 `showValue` 设为 `false` 并保留上次位置；不要把 `none` 当作需写入的 `valuePosition` 值。`showValue=false` 时不预留读数区域。
- `scaleCount` 是整数 `2..32`。当 `scaleStep=0`（自动）时，它用作量程间隔的分母：步长为 `(maximum-minimum)/scaleCount`，绘制端点后通常得到 `scaleCount+1` 个主刻度；空间容量限制可再增大步长。`scaleStep` 是数值 `0..1e12`、3位小数，零表示自动，正值表示请求的主刻度间隔，绘制器可能为适应可用标签容量增大实际间隔。`minorTickCount` 是整数 `0..10`，表示相邻主刻度之间绘制的次刻度数。

几何/透明度字段均按属性页实际类型限制：`tubeWidth`、`bulbSize` 为整数 `1..300`；`cornerRadius` 为整数 `0..100`；`borderWidth` 为整数 `0..12`；`backgroundOpacity` 为整数百分比 `0..100`。

`scaleColor` 控制刻度线颜色；`scaleTextStyle` 和 `valueTextStyle` 是嵌套对象，分别控制刻度文字与读数文字。可编辑成员为：`size` 数值 `1..200`（1位小数），`unit` 字符串枚举 `pt/px`，`color` 颜色字符串，以及布尔值 `bold`、`italic`、`underline`、`strikeOut`。`family` 仅保留为旧工程兼容元数据：当前属性页没有字体族编辑器，共用绘制器 `styledFont()` 强制采用应用字体；修改它不能实现温度计字体族切换，不要承诺此效果或删除旧值。`scaleTextStyle.color` 控制标签文字，`scaleColor` 控制刻度线，二者不能互换。schema 中的 `scaleTextStyle.bold` 等点路径表示对象成员路径，不是含点号的单一 JSON 键。属性页输入控件的 fallback 只用于编辑界面；没有 `typeProps.thermo` 默认值证据的可选成员不应被提升为生成默认值。

`lowAlarmEnabled` / `highAlarmEnabled` 分别启用低/高阈值变色；低值 `<=lowAlarmValue`、高值 `>=highAlarmValue`，绘制器先检查低阈值。不要把阈值顺序配反造成重叠；这些属性只影响控件绘制，不创建工程报警记录、通知或安全联锁。`showAlarmLines`、`showAlarmBands` 分别控制阈值线和色带。

`fillColor`是正常填充色，有明确配色要求必须显式写入，不能把默认蓝色当作用户要求的绿色。`standard/classic/compact`按当前值决定整体填充色；`segmented`则按每块**上端刻度值**取色，仅填满上端不超过当前值的块，块数为`clamp(scaleCount*2,8,64)`，并非整条随当前报警值统一换色。例：范围-20..120、scaleCount=5时有10块，上端为-6、8、22、36、50、64、78、92、106、120；高限80处可仅有红色阈值线、已填块仍蓝/绿，到95才填入红色92块。这是分段量化，不是报警失败；阈值线独立按精确80绘制。修改纵横向/样式时保留量程、单位、小数位、阈值开关/颜色、绑定和恢复值。

来源分支：设计器 `ControlPropertiesDialog::buildThermoGeneralTab()` 定义上述编辑器、枚举、范围与样式依赖；`thermoProperties()` 保留已有 props 并写回直接字段和 `scaleTextStyle` / `valueTextStyle` 嵌套 map，`accept()` 检查 `maximum > minimum`。`ThermometerRender::propertyKeys()` 是设计器回填及运行时属性传播共用的键集，不能把它的每一项当作可编辑、应保存的工程字段。其中 `tn_waiting_bound_value` 是运行器根据绑定注入并清除的等待状态，用于显示 `--`，不是用户配置，不要在新页面中生成。`src/common/ThermometerRenderUtils.h` 的 `roleStyle()` / `styledFont()` / `paint()` 负责角色样式、枚举归一化、刻度和次刻度绘制。控件默认值只以 `assets/config/widget_default_props.json::typeProps.thermo` 与 `src/editor/WidgetDefaults.cpp` 为准，不能把属性页 helper 的 fallback 当成默认值。

```json
{"minimum":0,"maximum":120,"value":85,"unit":"°C","decimals":1,"highAlarmEnabled":true,"highAlarmValue":80,"highAlarmColor":"#DC2626","lowAlarmEnabled":false,"scaleCount":6}
```

正确：非分段样式85显示高温色；分段样式按各块刻度取色。错误：以为 highAlarmEnabled=true 就自动产生 alarm_history 数据库记录。

## 其它仪表边界

circular-gauge/linear-gauge/knob 的量程、刻度和指针见 [图表仪表](property-charts-gauges.md)。circular-progress-indicator、color-indicator、switch-gauge 的独立 BCG 行为见 [专用控件](property-specialized-controls.md)：不能用 thermo.highAlarmValue、普通 switch.onColor 等同名业务概念跨类型替换。

## 溯源

- runtime `src/widget_factory/controls/barcode_control.cpp`、`barcode_control_utils.h::normalizedBarcodeFormat`。
- runtime `src/widget_factory/controls/lcd_control.cpp::CBoundLcdNumber::refresh`。
- runtime `src/widget_factory/controls/selection_controls.cpp`：`rangeValue/progressTextFormat/createProgressControl/createSliderControl`、温度计 paintEvent。
- runtime `src/widget_factory/controls/gauge_control.cpp::configureNumeric`。
