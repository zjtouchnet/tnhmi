# 控件选择与基础属性

## 按实际行为选择

先查技能包 `catalogs/controls/authoritative-index.json`，按每项 defaults 和 fields 路径读真实默认值、字段类型与 pathComponents。再经 `catalogs/field-evidence/index.json` 查面板动态配置字段；源码契约快照提供完整上下文。`catalogs/config` 保存配置快照，旧 `catalogs/controls/controls/<type>.schema.json` 及 common 资料只作补充。不能因旧 schema 缺失就套用近似类型字段，也不能把默认字段清单当完整允许字段白名单。

| 场景 | 真实类型例子 | 关键区别 |
|---|---|---|
| 静态文字/动态数值 | `label`、`lcd` | label 文案为 text；lcd 常用 value，读值需配置值源 |
| 数值/文本输入 | `edit`、`mult_edit`、`sci_edit` | 多行与代码编辑不是数值输入的同义类型 |
| 按钮与设备操作 | `button`、`set_bit`、`set_word`、`function_key`、`combo_button` | 通用点击、置位、写字、系统功能及组合动作配置不同 |
| 开关与选择 | `checkbox`、`radiobutton`、`switch`、`toggle_switch`、`combobox`、`listbox` | 选中外观和真实可写目标分别配置 |
| 状态指示 | `bit_lamp`、`word_lamp`、`multi_state_switch` | 位灯、字灯和带写动作的多状态开关不能互换 |
| 连续值显示 | `pro_h`、`pro_v`、`prograss`、`thermo`、`slider` | slider 是可交互输入，进度/温度显示是否写出须按类型能力 |
| 几何外观 | `rect`、`ellipse`、`circle`、`line`、`shape`、`color_brush` | 专用 border/fill 等结构不要替换为 CSS |
| 工业设备示意 | `picture`、`svg`、`container`、`pipe` | 图库多状态、液位、独立管道是不同协议 |
| 导航/承载 | `group`、`tab`、`toolbar`、`dock`、`spliter` | group 是可视框，tab 关联页面，toolbar/dock 使用项目数组 |
| 媒体/标识 | `barcode`、`pdf`、`cad`、`web` | 静态资源引用与 URL/运行环境需求不同 |
| 时间/传送功能 | `timer`、`sync_plc` | 定时器/PLC 传送需真实地址与作用域配置，不只是可见图标 |

真实类型保留历史拼写：`spliter`、`prograss`、`gant`、`mileston` 等不能自行“纠正”。BCG 图表仪表另有命令型 widgetType；精确名称、默认值、系列/量程读取包内类型目录和对应数据文档。

## 通用外观与状态

常见 `props` 有 `backgroundColor/borderColor/textStyle`。某些图形和图表使用嵌套 `fill/border`；不要全局统一成一个字段。常见 border 数据包括 `enabled/color/width/lineStyle/opacity/joinStyle/capStyle`；fill 包括 `mode/color/color2/opacity/gradientType/hatchStyle`，具体枚举查该类型资料。

控件顶层 `enabled/visible/readOnly` 是布尔值。`props.rightLevel` 是控件权限要求；不是设计器顶层 locked。动态可见/禁用/颜色/移动设置有独立条件与值源，使用绑定分类文档的结构。

## 读值与写值

静态 `value`、读设备 `readDevice`、写设备 `writeDevice`、表达式值源是不同层。按钮画面变色不表示 PLC 写成功。具备写行为的控件要使用可写地址、正确段/类型/长度；常量和只读表达式不能作为写目标。`useDiffAddress` 等行为遵循具体类型，不凭名称猜默认写地址。

常见数值编辑器 `edit` 默认 `dataFormat` 是 `uint16`；实际工程可能使用有符号、浮点、字符串以及格式小数位，必须按绑定数据类型设置，不保留不适配的默认值。

普通 `button` 的页面跳转示例字段位于 props：

```json
{"text": "设备详情", "target.type": "page", "target.ref": "device_detail", "target.openMode": "replace"}
```

完整交互还可能使用 actions/functionKey/comboButton 等专用结构。`function_key` 的 `functionKey.actionType/windowFunction` 与上述 target 键不是同一种配置，按动作文档选择已有机制，避免重复执行。

## 选择、日期与媒体

`combobox/listbox` 常用 `items/value/currentText/multiSelect/showArrow/selectedIndex`。数组保留对象结构，选项 ID 与显示 name 分离；不要用显示位置替代业务 ID。`radiobutton` 的 `buttonGroup` 是单选互斥组，与页面的组合 `group_id` 不同。

`date/calendar` 使用具体日期文本与选项，默认配置中的 `@today` 属于默认值生成逻辑；离线根据业务填入实际值或使用明确的运行 API。`barcode` 可用 `barcodeKind/barcodeDetailType/barcodeValue/showText/showType`，不要把外观文字 content 当作所有条码模式唯一编码源。

`pdf` 有 `filePath/source/showToolbar`，`cad` 有 `address/source`，`web` 有 `address/source`。先确认目标运行环境和资源，媒体文件放工程内并验证编译资源链。缺文件时生成占位并明确报告，不伪造已有资源。PDF 运行功能由运行器处理，设计器能保存字段不等于目标设备可显示。

## 功能控件注意事项

`timer` 的 props.timer 是对象，含 `schemaVersion/scope/mode/timeBaseMs/input/output/measurement/elapsed/preset/reset`；preset 可以常量或地址，elapsed 可选输出。不能把时间单位毫秒直接当成 preset 计数。`sync_plc` 的 props.syncPlc 含 `mode/releaseOnUp/byteCount/triggerEdge/source/target/trigger`；源与目标都需要真实地址，传送的是明确字节数。详细动作、地址和运行范围应读取对应业务文档。

## 源码依据

- `src/editor/WidgetDefaults.cpp`：`widgetTypeDisplayName`、`supportsBindingCapability`、`makeWidgetSchemaState`、`applySurfaceDefaults`、`applyModelDefaults`。
- `assets/config/widget_default_props.json`：`baseSurfaceProps/capabilityProps/typeProps`。
- `src/editor/bcg_chart_gauge/BCGChartGaugeCatalog.cpp`：`defaultProps` 和命令型图表仪表类型。
- `tn_ai_app/src/widget_factory/widget_factory.cpp`：`RuntimeInteractionEventAdapter` 和各类型构造分派。
- `tn_ai_app/src/widget_factory/controls/`：`button_control.cpp`、`selection_controls.cpp`、`timer_control.cpp`、`barcode_control.cpp` 等真实实现。
