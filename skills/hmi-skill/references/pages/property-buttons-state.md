# 按钮与状态指示

按钮外观、读写算法和已有actions优先直接配置`.tui`，不因要求“可点击”就生成Lua。确需自定义逻辑时按[按钮与脚本工作流](../logic/script-and-button-workflow.md)选择唯一入口；普通按钮、组合按钮和功能键仍使用各自下述契约。

## 普通按钮的图文和交互外观

普通按钮的显示文字保存于 `widgets[].props.text`（下文简称 `button.text`）。修改已有按钮时，用户只要求文案/标题，就只改这个字段，保留顶层控件 `displayName`；只有明确要求重命名控件才改它，新建控件仍可按用途设置名称。`displayName` 是对象名称，不是显示文字的别名，旧式空目标首页导航还可能使用它识别按钮。

`hideText:true` 选择纯图标形态；若没有可加载图标且隐藏标题，按钮可能变成无可读标识。`imagePosition:"top"` 将文字放在图标下面；共享按钮路径的其它值采用图文并排，不可假定 `bottom/right` 都有独立布局效果。`imageWidth/imageHeight` 是图标框尺寸，两边各自为 0 时自动计算，不是隐藏或 1 px。

`backgroundColor/borderColor/textStyle.color` 是显式外观。不要只改 `themeType` 就假定覆盖保存的三种颜色：当前运行时按钮背景直接取 `backgroundColor`，文字取文本样式，合法显式边色优先；`themeType` 参与缺省边框决策。hover/pressed/disabled 背景由基色混合产生，不代表 PLC 的 0/1/故障状态。

正确：纯文本操作按钮，标题始终可读。

```json
{"text":"查看详情","hideText":false,"imageWidth":0,"imageHeight":0,"backgroundColor":"#2563EB","borderColor":"#2563EB","textStyle":{"color":"#FFFFFF"}}
```

错误：`{"hideText":true,"imageStates":[]}` 期望系统自动画“启动”符号。应提供真实图片引用，或保留文字。

普通按钮的 `imageStates` 用 `"0"` 和 `"1"` 分别登记释放和按压外观。系统图库预设保留原文件名和各帧的 `pic_options`。按钮的业务动作独立配置，写入行为由已确认的点位和动作模式决定。`set_bit` 的选中外观可由值驱动，`set_word`、组合按钮及功能键使用各自的配置。

普通 `button` 的直接写绑定使用按键状态 0/1。点击按钮写固定数值时，配置原生 `click → variable.write` 动作，清除这个按钮原有的直接写绑定，避免两条写入路径竞争。使用已校验的字点地址作为 `parameters.target`，将 `parameters["write.algorithm"]` 设置为 `{"type":"writeConstant","config":{"writeValue":{"sourceType":"constant","constant":{"value":68}}}}`。控件的 `value` 表示控件自身状态。保存后由独立绑定的 LCD 或运行端读回实际点值。

## 字设定 set_word 的步进与回绕

沿用设计器“多位写入”配置，在 `set_word` 的 `props.wordLamp` 写入开关模式、档位数、增减方向和是否循环。例如三档循环递增对应 `{"wordLamp":{"controlMode":"switch","stateCount":3,"operationMode":"increment","cycleMode":"enabled"}}`。`operationMode` 可选 `increment` 或 `decrement`，每次改变 1。`cycleMode` 为 `disabled` 时在 `0..stateCount-1` 限幅，为 `enabled` 时到头回绕。使用设计器里的档位数，范围 2 至 256，并容纳已有的图片状态数。原生多位写入表单保存 `wordLamp`。如果已有 `write.algorithm`，先读回并确认当前生效的模式，该旧写入对象可能优先参与运行。

用实际字点地址设置完整 `writeDevice`，包含 `enabled`、`deviceId`、`segment`、`address`、`type`、`length`。图库按压帧决定外观，独立 `word_lamp` 或 `lcd` 通过 `readDevice` 核验实际写值。仿真中测试 `0 → 1 → 2 → 0` 的循环，以及在 0 再减仍为 0 的限幅，通过每步好质量数值回执确认。不要把 `multi_state_switch` 的图片状态序列当成此控件的写入参数。

## 组合按钮 combo_button

组合按钮将 `comboButton.actions` 操作序列与 `comboButton.indicator` 指示器分开。原生目录 `supportsReadBinding:false/supportsWriteBinding:false` 表示它不是普通控件读写绑定入口；其指示源和动作目的地在组合按钮专用结构内，不能因此断言它不支持任何设备交互。

在设计器内先定向查询 `hmi_capability_query(widgetType="combo_button",fieldPaths=["comboButton.actions","comboButton.indicator.source","comboButton.indicator.ranges"])`。用 `widget.add` 加唯一 `tempRef` 提交完整动作列表，再按保存回执的 CID 读回实际顺序。每个动作使用独立 `id`。`jogPlus`、`jogMinus` 使用正 `step` 和与点位匹配的 `minimum/maximum`，`delay` 使用整数毫秒，`changePage` 和 `closePopup` 只能放在最后。设置动态指示源时，设计器会生成对应的读绑定。

| `comboButton.indicator` 字段 | 语义 |
|---|---|
| `mode` | `none` 固定状态 0；`bit` 二态；`word` 多态。 |
| `invert` | bit 模式将布尔结果取反；不会将输入数字算术取负。 |
| `stateCount` | word 状态数量，2..256；bit 固定为 2。状态索引从 0 开始。 |
| `stateMode` | word 的 `direct` 直接把整数当索引；`range` 查 ranges。 |
| `ranges` | 有序 `{min,max,stateIndex}` 列表，闭区间匹配，**第一条命中获胜**。重叠范围不是自动择更精确者。 |
| `invalidPolicy` | `errorState` 跳到 errorStateIndex；其它路径保留当前有效状态。 |
| `errorStateIndex` | 异常映射目标，运行时压到 0..stateCount-1。不是额外新增的第 N 个状态。 |
| `source` | 专用直接地址结构 `deviceId/segment/address/type/length/bitStart/addressUnitBits`，不是通用 `ValueSource` 包装，也不能只填 UI 名称。 |

范围项只能使用实际消费键 `min/max/stateIndex`。`from/to/state` 不是别名：数据写入和根 readDevice 可以完全正常，而指示器仍回退/保持旧态。不能只看到 LW 写入正确就验收指示映射；必须独立读取 `tn_combo_state_index` 并核对实际显示。`hmi.py check` 会只读提示这种缺键，不自动删除未知字段或改写旧工程。

组合动作条目是 `{id,type,params}`，不是 `{type,parameters}`。例如 `type:"setBit"` 的 `params` 含 `mode:"setOn"` 与完整直接地址 `target`；`type:"setWord"` 的 `params` 含 `mode:"writeConstant"`、`target`、`value`（及需要的 step/minimum/maximum）。运行器按顺序实际写入，首个失败即停止，不是事务回滚；不要仅根据存储的 `failurePolicy` 宣称支持继续执行。

`comboButton.actions[]` 的 `id` 在本按钮动作数组内唯一。修改已有项保留原ID和顺序；新增或复制为同列表中的新增项时分配新唯一ID。设计器为缺失ID补UUID，并拒绝重复ID；直接编辑文件时同样检查此约束。

原生属性页会把有效 `indicator.source` 同步为根 `readDevice`（enabled:true、propertyName:"value"）。离线创建动态指示时同样需要这条读绑定来刷新原始值；仅写 indicator 对象不保证状态随设备变化。word `direct` 把数值当索引，stateCount=2时输入7不是“第二态”；使用真实范围映射 `{min:7,max:7,stateIndex:1}`，并提供完整对应图片状态。

### `combo_button.imageStates` 图片状态

`imageStates` 是按索引排列的显示映射，不是动作序列或 PLC 写入定义。`value` 必须依次为字符串 `"0"` 到 `"N-1"`，首项是唯一默认项；`mode` 为 `none` 或 `bit` 时必须恰好两项，`word` 时项数必须等于 `stateCount`（2..256）。修改 word 数量时要在同一 typed patch 中提交完整对应数组。每项只接受发布的状态字段；更新旧状态时，未声明的历史字段仅按相同 `value` 原样保留，不能新增或改写未知字段。

Common Pic 的 `imageSource` 使用原始短文件名（含扩展名），`pic_options` 必须来自该短文件名对应的真实 preset；不得使用缩略图路径、目录或自造图库参数。没有图片时可保留空 `imageSource`，但这不意味着运行时会显示图片。状态图案的可见性和控制动作仍需分开验证。

可复制的指示映射片段（覆盖默认 comboButton 的 indicator，保留其它默认项）。假设输入是整数温度，0..79 正常、80..100 高温，其它显示异常；初始 `value` 只用于演示，没有 source 时不构成实时指示。

```json
{
  "value": 85,
  "comboButton": {
    "indicator": {
      "mode": "word",
      "stateCount": 3,
      "stateMode": "range",
      "ranges": [{"min":0,"max":79,"stateIndex":0},{"min":80,"max":100,"stateIndex":1}],
      "invalidPolicy": "errorState",
      "errorStateIndex": 2
    }
  }
}
```

还需提供与 0、1、2 对应的实际显示样式，否则映射正确不代表三态肉眼可分。错误：stateCount=2 却配置 errorStateIndex=2；运行时会将它压到 1，故障与第二态混在一起。另一个错误：范围 [0,100] 在前、[80,100] 在后，后者永远不会命中。若输入连续小数，不要照抄整数例子的 79..80 空档。

## 功能键 `function_key` 的图片状态

原生 `function_key.imageStates` 恰好一项，`value` 为字符串 `"0"` 且该项是唯一默认项。它只声明图片状态，不等于运行时一定可见：默认 `functionKey.vectorAppearance.enabled=true` 时，配对运行端直接绘制矢量外观并跳过图标；只有关闭矢量外观后，图片映射才可能显示。不要仅凭 `.tui` 中存在图片状态就报告图片已显示，需对实际运行端另行验证。

功能键的**初始默认**和**属性页能保存的参数**不同。新控件的`functionKey`缺省只含`actionType/windowFunction/vectorAppearance`；其它参数在schema的`optionalPropertyDefs`按实际类型发布，`presentByDefault:false`。`editorDefault`是打开对应属性页时的回退，不要求普通新增就把所有动作参数写入新控件；不能把这些参数回灌成“原生默认”。需要哪组才查询/修改哪组，保留其它组和未知字段。

| 参数组（相对`props.functionKey`） | 含义与修改边界 |
|---|---|
| `description`、`closePopupWithParent`、`showPopupCloseButton` | 描述、弹窗随父关闭及弹窗关闭按钮，三个独立字段，不因只改文字而变动。 |
| `popupSettings` | `titleBarVisible`和`positionMode:center/custom`；仅custom使用整数x/y（属性页范围-99999..99999）。 |
| `windowTransition.start/end` | 每段type/durationMs/direction；毫秒范围0..10000。公开的已知动画名不等于全部运行效果已验；旧非空动画名会被属性页保留，不擅自替换。 |
| `executeScript.functionName` | 选择本页Lua已定义的函数名，不填Lua源码、括号调用或凭空创建的回调名；还需正确的actionType。 |
| `calculator` | `keepOpenAfterPaste`与独立的`transition.start/end`；后者与窗口切换使用同一个动画编辑器，但不是同一份参数。 |
| `screenCapture` | `grayscale/cropWindow/rotate90`独立开关；保存参数不表示本轮实际截屏、选目录或打印已执行。 |
| `importUserData` | functionMode、dataPosition、accountMode和deleteSource；删除源文件默认回退false，未明确请求不要开启。 |

这些是源码核对后的可保存契约，不是逐种功能键动作的运行验收。修改时一次inspect取目标字段/hash，再同页批量update；不能因default fields中没有可选参数就删掉已有合法配置。

### 功能键执行本页 Lua：属性配置与运行动作须同时保存

设计器内从能力查询获取 `functionKey.executeScript.functionName`、`functionKey.releaseOnUp` 和对应的 V2 触发器。新增或编辑时可直接提交已发布的函数名字段，原生工具会创建所需的属性组。保存后分别回读属性页选择的函数名、实际 V2 事件和本页 Lua 定义。显示文字和控件名称分别使用 `properties.text` 和 `displayName`。

`functionKey.actionType:"executeScript"` 和 `executeScript.functionName:"increase_total"` 是属性页配置。**直接生成 `.tui` 时，仅保存这两个字段不会执行函数**：设计器属性页的 `applyToItem` 会将功能键迁移为 `props.interactions`，源工程编译不隐式执行这次迁移。外部文件模式须保留上述配置，并保存等效的 Interaction V2 动作。函数在同页 `.lua` 中真实定义为无参函数；不需要再加 `onClick` 或 `ui:setClickEvent`，否则可能重复执行。

例如在 `props.interactions` 保存以下对象，并在配对 `.lua` 已有 `function increase_total() ... end`：

```json
{
  "schemaVersion": 2,
  "events": [{
    "id": "increase_click",
    "enabled": true,
    "trigger": {"type": "click", "parameters": {}},
    "steps": [{
      "id": "increase_call",
      "actionType": "script.execute",
      "parameters": {"code": "increase_total()"},
      "execution": {"onError": "stopEvent", "retryCount": 0, "retryDelayMs": 0}
    }]
  }]
}
```

`releaseOnUp:true` 时对应触发器为 `release`，否则为 `click`。上例使用发布的 `script.execute/code`；已有原生迁移得到的 `script.call/functionName` 不因本次文档而擅自改写。修改选择的函数时，同一批更新 `executeScript.functionName` 与对应动作的调用，保留事件/步骤ID、其它动作和未知字段。`events/steps` 是数组，替换时保留未请求修改的成员。结构、函数名存在或离线检查通过都不证明实际执行，须点击核对真实结果。

## 字状态灯 word_lamp：不要混淆两条渲染路径

`widget_factory.cpp` 会在控件使用图片变体或启用写绑定时创建 picture control，否则创建专用灯回退控件。以下映射是 **CWordLampControl 回退路径** 的精确行为，不保证可直接套入图片路径：

| `wordLamp` 配置 | 回退路径结果 |
|---|---|
| `mode:"data"` | 状态 = raw + offset。 |
| `mode:"lsb"` | 状态 = (raw & 1) + offset。 |
| `mode:"bitGroup"` | offset 是右移 bit 数，不再是加法偏移；按 stateCount 需要的位数取掩码。非 2 的幂数量可能产生越界状态。 |
| `mode:"cycleState"` | (raw+offset) 对 stateCount 取非负余数。 |
| `useStateSettings:true` | 先用 `stateSettings.entries[].data` 与 raw 相等匹配，条目索引为状态。不能同时期待 mode 算式也执行。 |
| `stateSettings.invalidInput:"gotoError"` | 未匹配进入错误状态；其它策略保留现态。因此保留旧颜色不能证明当前读数有效。 |

对应回退路径的正确片段：`{"value":6,"wordLamp":{"stateCount":4,"mode":"bitGroup","offset":1}}` 得状态 3。错误地把 offset 理解成统一“+1”会得到错误预期。图片状态、hideWhenNoStateImage 等另见现有图片专题及其运行时快照，不从回退函数推断。

## PLC 数据传送 sync_plc

先查询当前工程的设备和点位。用 `hmi_capability_query` 查询 `sync_plc` 的 `syncPlc.source`、`syncPlc.target`、`syncPlc.mode`、`syncPlc.byteCount`、`syncPlc.releaseOnUp`、`syncPlc.trigger` 和 `syncPlc.triggerEdge`。源选读地址、目标选写地址。提交两个完整地址对象，并按实际传送范围设置字节数。

```json
{
  "syncPlc": {
    "mode": "manual",
    "releaseOnUp": true,
    "byteCount": 2,
    "source": {"enabled": true, "deviceId": "0", "segment": "LW", "address": "20", "type": "UINT16", "length": 1, "addressUnitBits": 16},
    "target": {"enabled": true, "deviceId": "0", "segment": "LW", "address": "0", "type": "UINT16", "length": 1, "addressUnitBits": 16}
  }
}
```

`manual` 由控件操作发起，`releaseOnUp:true` 在松开时传送，手动模式可省略 `syncPlc.trigger` 或保留空对象。`trigger` 需提供 `syncPlc.trigger` 的位地址，使用 `type:"BOOL"`、`length:1` 和 `addressUnitBits:1`，并选择 `rising`、`falling` 或 `both`。Designer 按原生规则生成 `readDevice.propertyName:"syncTrigger"`。本地传送的源和目标支持 `LB`、`LW` 和 `RW`。使用外部设备时，按点位元数据提供地址单位，外部目标的传送位数必须整除该单位。

保存后用实际控件 CID 回读完整源、目标、模式和字节数。仿真用独立控件检查源、目标和相邻点位，手动方式检查一次点击后的值，边沿方式检查匹配和不匹配的变化。保留原生传送动作和地址，避免另加重复写入。

## 溯源

- designer `src/workspace/ComboButtonPropertyPage.cpp`、`ComboButtonModel.cpp`：专用指示器和动作结构；`ControlPropertiesDialog.cpp::normalizedWordLampConfig`、`applyToItem`。
- runtime `src/widget_factory/controls/button_control.cpp`：`buttonStyleForWidget`、`buttonIconSizeForWidget`、`buttonBackgroundColor`、`comboButtonStateIndex`、`usesValueDrivenCheckState`。
- runtime `src/widget_factory/controls/placeholder_control.cpp::CWordLampControl::updateState`；`src/widget_factory/widget_factory.cpp` 的 word_lamp 分发。

本页没有验证按钮执行顺序/异步失败/真实设备写入，也未宣称图片路径与回退路径在全部 wordLamp 配置上完全一致。
