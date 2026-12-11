# 输入控件：格式、限制与换算

适用普通 `edit`。用户要求“多行文本框/多行输入框”时先查专用 [`mult_edit`](property-specialized-controls.md#mult_edit)，不要以普通 edit 的 multiline 模式替代；明确要求普通输入框开启多行时才沿用 edit。初始文字不代表只读，未要求锁定时保留原生 `readOnly=false`。以下显示/输入语义不代替设备地址、字节序或采集类型的配置。

## 选择输入类型

| 字段 | 效果 |
|---|---|
| `contentType` | `text` 普通内容；`file/directory` 路径内容并允许对应选择器。文件/目录模式不走普通数值输入。 |
| `inputMode` | `password` 表示密码输入并绕开普通数值格式与步进路径；不意味着工程里的常量密码被加密存储。 |
| `dataFormat` | 小写 `bool/int8/uint8/int16/uint16/int32/uint32/int64/uint64/bcd16/bcd32/bcd64/real32/real64/string`；限制格式及编码范围。显式空字符串按 string 处理。 |
| `decimalPlaces` | 0..6 显示小数位，**不自动乘除 10 的幂**。整数值 123 配 2 位表示 123.00，不是 1.23。 |
| `value/defaultValue` | 当前值和初始/备用值。两者不能当设备写入目的地址；没有绑定时只是本地内容。 |
| `placeholder` | 空输入时提示，不是值，不应将提示写入 PLC。 |
| `multiline` | 多行文本形态；不是数组长度或 PLC STRING 长度。 |
| `readOnly` | 禁止用户修改，不等于停止绑定更新。控件顶层也有状态字段，完整工程应按页面契约保持状态一致。 |

`dataFormat` 优先于 `formatConfig.dataFormat`。未获得有效显式格式才从绑定类型/旧格式兼容信息推导。新工程直接给准确格式，不依赖不明显的回退。

普通文字或需要保留前导零、标点的输入框显式设 `dataFormat:"string"`。有符号整数选实际范围对应的 `int8/int16/int32/int64`。新建控件的默认 `uint16` 仍会校验输入，即使 `inputMode:"text"` 且 `contentType:"text"`。验收有符号输入时，用至少一个带负号的值走完按钮动作并核对结果。

`page_builder` 合并默认 edit 后会保留 `dataFormat:"uint16"`。需要压力/液位等小数时，须在 props 顶层同时覆盖为 real32/real64 和真实 decimalPlaces；只给 contentType=text、初值"0.72"、嵌套格式或 Lua tonumber 仍会拒绝键入小数点。先批量回读这些字段，再用真实键盘输入如0.66并经“应用”按钮核对业务读回，不把静态能画出0.72当输入成功。离线检查仅对已证实的“小数初值＋显式整数单行格式”给警告，不推断其它旧格式或自动改配置。

订单号、批号、物料编码是**标识文本**，即使只允许数字，也优先明确 `dataFormat:"string"`，
再按业务校验完整字符和长度；不套用默认 uint16、截断或丢失前导零。数量、温度等才按真实数值
范围选型。允许100000的数量不能存UINT16：控件、点位、Lua与读回必须同型；改为UINT32时还须
检查两个LW字的地址跨度，不能覆盖紧邻点位。只改输入框的格式并不能修复目的地溢出。

## 本地初值与等待绑定

普通 `edit`（包括多行形态）的创建期初值按非空 `value` → 非空 `text` → `defaultValue` 选取；数值 `0` 是有效值，不能当空值丢弃。新建本地输入优先明确 `value`，不要同时配置互相矛盾的初值。`text` 是原生字段，不是占位提示；`placeholder` 不参与这个回退。

这只是创建期回退，不是后续空值策略。运行中主动设置空内容必须保持清空，不能自动恢复旧 `text/defaultValue`。读绑定尚未收到有效值时，运行端内部等待标记会清除设计初值；不要自行生成该内部标记，或用初始化脚本把设计值回填成假实时值。

源码中的初始化回退修复已用同一冻结工程及隔离输入控件回归验证，未据此宣称旧安装包或全部PLC绑定通过。若当前安装程序把合法 `text` 初值显示为空，应保留现场与版本证据，不用脚本自动回填掩盖程序问题。

## 数值范围、步进与显示

`minimum/maximum` 是数值边界，不是字符长度；写换算后的数也会再次接受边界校验。比如 uint16 不能存 -1 或 65536，int16 的范围是 -32768..32767，bool 只接受 0/1；BCD16/32/64 是十进制位数限制 9999/99999999/9999999999999999，不要当同宽二进制无符号数。

`spinEnabled:true` 启用步进，但 file/directory/password 模式不适用。`spinStep` 是每次增减的数值量，必须大于 0；非法值回退 1。real32/real64 可用小数步进。整数 dataFormat 即使给小数 spinStep，也不会因此允许最终写入小数。

`minimum/maximum` 是可选字段，不在默认配置中出现不代表不支持。用户要求输入范围时，必须在生成的 props 中明确保留两端，并在一次 `page_builder inspect --properties minimum maximum spinStep` 中核对实际存在；不能只写步长和说明文字。原生属性对话框把非空边界保存为数值文本，空边界可省略；运行端按可解析数值读取，不从步长或控件类型推导范围。箭头先对上下限截断，再走输入验证/写入路径。

普通 edit 的 `ui:set(id, valueString)` 修改输入文字，`ui:get(id)` 读取该文字，不触发设备写入；不要用通用动态 `value` 属性代替这个主值契约来判定复位失败。原生箭头优先从当前输入文字计算下一步，再提交实际值。没有写绑定时只提交本地输入，有绑定时仍需独立核验设备写入。真实操作应检查上下箭头、上下限、修改后的步长，以及 Lua 复位后再次步进，而不以 setter 返回成功作为操作证据。

键盘/输入法确认后的普通编辑内容也按 `ui:get` 核对，不能用仍保留设计初值的动态 `value` 属性误判失败。`maxLength` 约束字符长度，不是数值上下限。`decimalPlaces` 的初值/绑定格式与用户当前键入的文本不同；未绑定输入键入12.5后不应无条件承诺自动显示12.50，更不能为了补零覆盖用户草稿。普通按键、输入法提交、只读拒绝、验证器拒绝、设备写入分别验收，不能由一个脚本setter成功推导。

数值键盘验证逐键处理，不承诺整串非法输入回滚成旧值。例如0..100整数框键入`150`，最后的`0`可能被拒绝，实际保留`15`；应读取实际文字，不能把它说成已经输入150、自动截断成100或保持原值。设备写入仍有独立的类型/边界检查。

`maxLength`是普通单行QLineEdit的原生meta-property，不是多行QPlainTextEdit的通用限制，也不是PLC STRING的字节长度。修改限制时保留输入初值、其它属性和配对Lua，只同步实际需要的提示文字；按实际输入和`ui:get`核对边界，不用Lua截断回填来冒充原生限制。旧配对运行器的行为刷新曾只读动态属性，将合法长度限制重置为32767；源码已改为保留当前原生限制，并以同一冻结工程及修改后8字符限制验证。此为源码/隔离QA修复，不代表正式随包运行器已替换；旧版出现超长输入时应报告版本缺口。

## 只读切换与显式提交

`readOnly`禁止用户编辑，但不禁止脚本`ui:set`或绑定更新；因此锁定后恢复文本仍可成功，恢复文本本身不应顺带解除只读。动态切换用`ui:setProp(id,"readOnly","true")`/`"false"`，返回整数须比较`==1`，再用`ui:getProp`读取真实状态，不能把Lua中的0或-1当失败布尔。按钮显示应来自实际getter和返回值，不写死“锁定成功”。修改绑定/写使能等行为属性后需要另核最终只读状态，不能将一次切换成功外推为永久锁定。

多行输入的换行与焦点提交是两件事，不承诺Tab或Ctrl+Tab在所有输入形态下都会失焦。用户要求“提交备注并离开输入框”时，可由真实按钮调用已发布的`ui:focus`切到另一个可聚焦控件，由真实失焦回调读取内容；精确注册和初始化见[输入失焦与显式提交](../logic/lua-events.md#普通输入失焦与显式提交)。

正确：静态压力输入样例，单位写在旁边 label；其值仍是数值。

```json
{
  "contentType": "text",
  "dataFormat": "real32",
  "decimalPlaces": 2,
  "minimum": 0,
  "maximum": 1.6,
  "value": 0.35,
  "spinEnabled": true,
  "spinStep": 0.01
}
```

错误：`{"dataFormat":"uint16","decimalPlaces":2,"value":1.23}` 不能凭小数位让整数目的地存小数。若 PLC 用百分之一单位，必须显式设计读/写转换，并验证真正的 PLC 类型。

## 格式不是换算

`formatConfig.type` 的 `hex/oct/bin` 只改变进制显示，`showBasePrefix` 决定前缀；`float` 的 `precision` 控制定点文本位数；`displayFormat` 使用 Qt 的 `%1` 占位形式，不是 Python `{value}`。一旦提供非空 `displayFormat`，运行时先采用该文本模板路径，所以不要再假定其它进制/精度格式仍以同样优先级执行。

`readExpressionConversionEnabled/readConversionExpression` 与 `writeExpressionConversionEnabled/writeConversionExpression` 是不同方向。默认 `return value;` 是恒等，不是自动推导比例。写转换返回 null/无值、表达式为空、引擎不可用均阻止转换，不能将失败结果当 0 写出。

只展示写方向的可复制片段：输入工程量，输出放大 100 倍后的整数；它本身不启用任何设备写入。

```json
{
  "writeExpressionConversionEnabled": true,
  "writeConversionExpression": "return math.floor(value * 100 + 0.5);"
}
```

不能孤立套用上述片段：原始类型、可输入的小数、写后边界和读方向逆转换需协调。设置 max=1.6 却把写后 35 再送该边界会失败；不应宣称一组 minimum/maximum 自动分别使用不同单位。工业量换算的验收应包括边界值、负值（如允许）、往返误差和实际写入类型。

`readDevice/writeDevice/useDiffAddress` 属于读写地址关系。MCP 创建同地址读写的数值输入时，按[写入目标](../devices/bindings-and-value-sources.md#写入目标)中的 `edit` 契约提交。即使输入文字变化，未启用有效写目的地也不说明 PLC 被修改；也不要为演示补一个生产地址。

## 溯源

- runtime `src/widget_factory/controls/edit_control.cpp`：`editDataFormatToken`、`editDecimalPlaces`、`formatValue`、`editUsesNumericDataFormat`、`editSpinEnabled`、`editSpinStep`、`evaluateEditWriteConversion`、`encodeEditDeviceValue`。
- designer `src/workspace/ControlPropertiesDialog.cpp`：edit 数据格式、上下限、读写表达式保存分支。
- 读绑定表达式和设备目的地的完整结构见技能包 logic/binding 专题；本页未证明读写链在真实 PLC 上通过。
