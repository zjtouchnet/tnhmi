# 控件读写绑定和通用值来源

完整控件外层结构见控件专题和 catalog；本文件中的片段放入相应控件属性或动作参数，不能把它们当独立页面根对象。

外部文件模式绑定已登记点位时，按[统一流程](device-point-binding-workflow.md)找到真实 pointId 和地址，再按下列规则编辑页面。已提供的 `binding.set/binding.batch` 或 `page_builder` 可按支持范围选用。用户明确指定直接地址、表达式或图表系列时，按目标控件实际结构处理，不为迁就工具增加采集点。

## 判断运行时实际读取哪个来源

接手旧页或手改页时，先按页面和控件 ID 做[只读追踪](../project/external-file-mode.md#从一个控件看动作和反馈)。没有命令行时直接对照下列文件结构。只有读取来源遵循此顺序，按钮写入和 Lua 操作需要分别查证。

1. 先看启用的 `props.readDevice`。依次取其非空 `propertyName`、`targetProperty`、`bindingProperty`。都为空时按[运行器默认属性表](../../catalogs/controls/runtime-binding-properties.json)查实际控件类型。未列出的类型不能猜为 `value`。例如管道 `pipe` 的默认属性是 `pipe.enable_flow`。
2. 图表和表格每列的 `binding.readDevice` 分别对应 `chart.binding.<系列id>` 和 `grid.binding.<列id>`。保留稳定 ID。只改指定的一列，禁止按数组序号把其他列一并改掉。
3. 最后检查页面根部的 `bindings[]`。同一 `controlId`、同一 `propertyName` 最后一条生效。追踪结果 `supersededRead` 的 `supersededBy` 指向覆盖它的位置。修改显示来源时先确认独立绑定是否需要保留。显式绑定的属性不同，两个来源可以共存。
4. 若生成的来源是本地 LW/RW、长度为 1、有类型且没有位偏移，同属性同地址的简写如 `LW2` 仍沿用该类型。换成其他地址时不能沿用旧地址的数据类型。已有 `EXTERNAL:` 地址描述符要核对设备、段、地址、类型、长度、位偏移。系统变量、配方和动态值回对应契约核实。
5. 普通开关启用写入且 `writeDevice.useDiffAddress` 为假时，若 `readDevice` 已启用，写入仍用该地址。覆盖显示值的页面绑定不会同步改写命令地址。分别核对指令和反馈，只有实际读回才可确认运行结果。

以上对应配套运行器的 `project_db.cpp`、`runtime_page.cpp` 和 `binary_controls.cpp`。追踪覆盖普通读源、图表和表格列、页面显式绑定。动画、辅助地址、表达式、系统变量和运行期脚本改变的来源仍须单独检查。

## 控件设备读取

用户说“绑定到某点位”时，先按当前设备与稳定pointId解析该点，再按目标控件保存真实地址载荷。常见readDevice/writeDevice保存deviceId、segment、address、type、length、bitStart，而非永久跟随pointId；源点dataType对应绑定type，不要把pointId、显示名或IP填进deviceId/address。工程另有页面variableId绑定及Lua ByID调用，应按各自契约区分，不能一律当直接地址。批量和改地址/删除的联动规则见[统一流程](device-point-binding-workflow.md)。

典型地址载荷：

```json
{
  "readDevice": {
    "enabled": true,
    "deviceId": "1001",
    "segment": "4x",
    "address": "0",
    "type": "UINT16",
    "length": 1,
    "bitStart": -1
  },
  "source": {"type":"UINT16","length":1,"bitStart":-1,"editableSegment":false},
  "expressionEnabled": false,
  "readExpression": ""
}
```

deviceId 引用内部 ID，不能填 deviceCode 或 IP。address 仍是字符串；type/length 明确保存，不依赖默认猜测。readDevice 和 source 内重复的 type/length/bitStart 应同步。不同控件的属性保存位置可能在 binding 子对象或直接 props 中，严格按该控件 catalog 示例，不能一律包成同一种结构。图表曲线等还会在列表项中嵌套 binding。

读取不要求先创建一个命名采集点，运行器可走直接地址服务；若需要点位历史、上报或 ID 访问，应另有 points 定义。

## 写入目标

```json
{"writeDevice":{"enabled":true,"useDiffAddress":true,"deviceId":"1001","segment":"4x","address":"2","type":"UINT16","length":1,"bitStart":-1}}
```

useDiffAddress=true 表示显式写不同地址；false 时相关控件可复用读地址，具体跟随控件契约。没有写功能的指示控件应禁用写目标。输出必须是可写的实际地址；常量、Lua 表达式、只读 3x/1x 不能当写入目的地。写入值可来自下面的 ValueSource，但目标和输入必须分开建模。

注意同名字段的位置：部分控件目录（如listbox）还列出`props.useDiffAddress`，不能据这个顶层开关就假定`props.writeDevice.useDiffAddress`已经存在。实际通用写入助手会检查writeDevice内层标记，并在允许复用时考虑读地址。需要显式写不同地址时保存完整一致的writeDevice，按该控件的原生格式同步相关开关；读地址为空的个例可能仍能写入，不等于两个位置可任意互换。不要只因默认快照未列某个可选内层字段就删除已有合法地址信息。

通过 MCP 新增数值输入控件 `edit` 时，先查 `hmi_capability_query` 的公开属性。同一地址读写时，在 `widget.add.properties` 提交完整的 `readDevice` 和 `writeDevice`，两者使用相同的 `deviceId/segment/address/type/length`，并分别设 `enabled:true`。当前数值输入契约的 `writeDevice` 只填写其公开地址字段，省略上面保存示例里的内层 `useDiffAddress`。已有控件绑定登记点位时，优先使用 `hmi_external_plc_bind`。

同地址的单选listbox可同时启用readDevice和writeDevice，两个地址载荷保持相同的deviceId/segment/address/type/length，并按其原生格式保存一致的useDiffAddress=false；不把“同地址”误配成关闭读取或禁止用户写入。另一控件/脚本真实写入后，由正常绑定读取刷新显示，不重复触发该列表的用户选择动作。最近控件写失败标志和读取质量分开判断，详见[选择控件的读写与回滚语义](../pages/property-selection-and-color.md)。本机LOCAL/UINT16证据不能推定所有协议、数据类型和异步乱序分支已通过。

## 通用 ValueSource

统一结构为 `sourceType` 与同名 payload，保留 JSON 数字、布尔值、对象和数组的真实类型。

```json
{"sourceType":"constant","constant":{"value":25}}
```

```json
{"sourceType":"deviceVariable","deviceVariable":{"deviceId":"0","segment":"LW","address":"0","type":"UINT16","length":1,"bitStart":-1}}
```

```json
{"sourceType":"controlProperty","controlProperty":{"controlId":"input_setpoint","property":"value"}}
```

```json
{"sourceType":"function","function":{"language":"lua","code":"return 25"}}
```

常量 true 与字符串 "true" 不等价。controlProperty 引用当前页面有效控件 ID；特殊表格来源还带 widgetType/extType/extValue 等字段，应读取表格专题。function/expression 的执行依赖页面 Lua 环境，不是 JavaScript；不要把 React 表达式或 eval 字符串直接填入。

运行器还处理 manual（prompt/defaultValue/inputType）、systemVariable（id）、expression、special；仅在目标功能的 catalog 或专题明确使用时生成，不能认为每个值来源编辑器均展示相同选项。special 保存 `{kind,key}`，具体 kind 如日期、时间等以对应 catalog 为准。

## 本地地址和引用变化

本地 deviceId 固定 `"0"`。LB 是位，LW/RW 是字；数值输入应配 UINT16/REAL32 等真实数据类型，不能把系统变量名称塞入 LW 数字地址。系统变量通过 LSYSVAR/专用 ValueSource，配方通过 RECIPE/配方契约。

用 `hmi_local_plc_apply` 保存点位后，将返回的 `points[].readBinding` 原样复制到 `readDevice` 或读方向的 `binding.set.binding`。例如点位列表显示 `LW47`，原生读绑定包含 `segment:"LW"`、`address:"47"` 和实际类型、长度。Lua 使用同一条回执的 `pointId`。

### 系统变量的直接读绑定

从 `catalogs/config/system_register_catalog.json` 查到的只读系统变量，可使用 `deviceId:"0"`、`segment:"LSYSVAR"`、`address:<实际变量ID>`、`length:1`。目录中的 `dataType` 是系统值类型，写入控件地址载荷的 `type` 使用设计器对应类型：

| 目录 dataType | readDevice.type / source.type |
|---|---|
| `bool` | `BOOL` |
| `int32` | `INT32` |
| `uint64` | `UINT64` |
| `double` | `REAL64` |
| `string`、`datetime` | `String` |
| 其它类型 | `Raw`；先核实目标控件适用性，不推测数值宽度 |

例如最近事件确认状态的完整绑定片段如下，放入支持该读绑定的控件属性中；该值的 `-1/0/1` 含义见 [报警](../logic/alarms.md#确认与状态读取)：

```json
{
  "readDevice":{"enabled":true,"deviceId":"0","segment":"LSYSVAR","address":"system.alarm.last_event.state","type":"INT32","length":1,"bitStart":-1},
  "source":{"type":"INT32","length":1,"bitStart":-1,"editableSegment":false},
  "expressionEnabled":false,
  "readExpression":""
}
```

不需要为系统变量新建采集点，不将它的名称塞入 LW 地址，也不尝试写只读系统值。通用值来源需要系统变量时，使用 `{"sourceType":"systemVariable","systemVariable":{"id":"<实际变量ID>"}}`；这是 ValueSource 对象，不是 readDevice 的替代字段名。

映射依据是 `WorkspacePanel.cpp` 的 `bindingTypeFor` 和系统变量地址载荷构造；实际绑定值由运行端 `binding_service.cpp` 消费。目录类型与控件类型不要直接照抄为小写；此片段本身不证明事件已触发或已确认。

修改某个点的 address 不会自动迁移所有直接地址绑定：它们存的是独立地址载荷。离线修改必须同时检查直接绑定、点位 ID 引用、历史、事件、配方与 Lua；只改 points 数组可能让控件仍读旧地址。

## 源码依据

- `src/workspace/DataBindingPropertyPage.cpp`：`bindingState`。
- `src/workspace/BitWriteBindingPropertyPage.cpp`：`bindingState` 的 enabled/useDiffAddress。
- `src/workspace/ValueSourceEditorWidget.cpp`：`setValue`、`value`。
- `../tn_ai_app/src/runtime/runtime_action_executor.cpp`：`resolveV2Value`，常量、设备地址、控件属性、Lua 表达式、手动输入解析。
- `../tn_ai_app/src/database/project_db.cpp`：readDevice/source 地址载荷转换。
- `../tn_ai_app/src/service/binding_service.cpp`：地址描述与绑定值消费。
