# 选择控件和颜色按钮属性语义

本页覆盖 `checkbox`、`radiobutton`、普通`switch`、`combobox`、`listbox` 和 `color_button`。真实默认值仍用 `python scripts/catalog.py controls show <type>` 获取；这里说明运行行为和容易误解的字段。

## checkbox 和 radiobutton

`text` 是显示文字；`value` 是运行状态，运行器把布尔 true、非零数字以及精确字符串 `"1"` 解释为选中，其它字符串不能按“非空即真”处理。用户切换后运行值标准化为字符串 `"1"` 或 `"0"`。

`buttonGroup` 是同一父窗口内的互斥组名称，不是顶层 `group_id`。非空且相同的名称进入同一个排他组；不同组不会因处于同一父窗口而互相取消。单独复选框通常留空，不能为了布局分组填写它。

`readDevice` 驱动显示状态；`writeDevice` 决定是否可写。`writeDevice.useDiffAddress=false` 时，运行器可以复用已启用的 `readDevice` 地址；为避免歧义，新工程仍应保存完整一致的目标。直接二值写入使用0/1，并按目标段转换；写失败会恢复先前的选中状态并设置内部失败标志。配置 `write.algorithm.type=setOn/setOff` 时强制写开/关，不等同普通 toggle。

`readOnly` 或运行器判定的绑定只读状态会阻止用户切换。radio 只在变为选中时触发 click 动作，不能假定取消选中也执行同一动作。

`checkbox` 的 `indeterminate:true` 在设计器和运行端以横杠显示初始不确定。`value` 继续保存 `"0"` 或 `"1"`。成功点击或实际接收到不同的 `value` 后恢复普通二态显示。`readOnly:true` 时点击会保留原值和横杠。`checkedColor` 设置勾选标记和横杠的颜色，`uncheckedBorderColor`、`checkedBorderColor` 设置两种二态边框色。先核对 `hmi_capability_query` 的 `fieldPaths` 再提交。

新增控件时，把选中值、只读和颜色放在 `widget.add` 的 `properties` 里。下面是一条可放入 `hmi_change_apply.changes` 的变更，`pageId` 用当前工程回读的页面 ID。

```json
{"kind":"widget.add","pageId":"home","tempRef":"alarmState","widgetType":"checkbox","geometry":{"x":40,"y":80,"width":180,"height":38},"properties":{"text":"报警状态","value":"0","indeterminate":true,"readOnly":true,"checkedColor":"#2137e4"}}
```

运行验收可以对 `checkbox` 的 `indeterminate`、`checked` 和 `value` 设置独立断言。单选组用 `hmi_runtime_verify` 的 `action:"click"` 点击实际 `radiobutton`，在同一回执核对目标选中和同组旧选项取消。两种状态的预期都应从当前工程配置得出。

## 普通 switch 与 BCG switch-gauge

新业务界面优先标准BCG `switch-gauge`及其造型；明确要求测试或修改现有普通`switch`时保留真实类型，不互抄两者专属属性。普通switch的主值用`"0"/"1"`，状态文字是`onText/offText`，背景轨道色是`onColor/offColor`；`text`不是当前开关值。另一按钮可用ui:set设置，再从ui:get回读；程序化设置屏蔽toggle信号，不等于实际用户点击、回调或设备写入已发生。

普通switch全局`onClick`+真实控件ID回调可自动注册（如`onClickrun_switch`）；不要再显式注册同一按钮。回调中从ui:get取当前状态，不自行猜反向值。绘制轨道随字体/状态文字大小计算，不因把控件width/height放大而等比例拉伸；长说明放旁边label，不用几何尺寸掩盖状态文字问题。

**运行器版本边界**：旧普通switch既有自身toggle派发，又可能被通用鼠标过滤器预派发click；继承的复选框命中区也不匹配自绘控件，导致程序化button.click可成功、控件中心鼠标点击却无效。配套运行端源码已排除重复派发，并给自绘switch定义全控件矩形命中区；隔离Qt press/release验证开/关、真实回读和点击计数1→2，每次只回调一次。三字状态文字另已调整为避让滑块的绘制区域。此为源码/隔离QA修复，**不代表正式随包运行器已替换**；旧版本遇此问题应报告原生缺口，不让AI用脚本去重、延迟、假反馈或换控件绕过。未据此认证全部造型、键盘、只读/绑定及PLC路径。

## combobox 和 listbox

### DSH 真实点选，不以普通 click 打开选择控件

`hmi_runtime_verify` 的普通 `click` 用于按钮；combo/listbox 点选已有选项使用
`action:"operate", operation:"choose", index:0基索引`，必须同时填写所属 `pageId` 和
真实 `widgetId`。不要先对 combo 发普通 click 再填业务预期，也不要用 `ui:set`
替代用户点选验收。以下只是工具形状示例，ID、索引和业务结果必须换成当前真实要求：

```json
{"runId":"本次真实runId","steps":[
  {"action":"operate","pageId":"当前页ID","widgetId":"下拉框ID","operation":"choose","expect":{"widgets":[{"widgetId":"下拉框ID","currentIndex":1,"value":"需求中的模式ID"}]},"index":1},
  {"action":"operate","pageId":"当前页ID","widgetId":"列表ID","operation":"choose","expect":{"widgets":[{"widgetId":"列表ID","currentRow":1,"value":"需求中的列表项ID"}]},"index":1},
  {"action":"click","pageId":"当前页ID","widgetId":"应用按钮ID","expect":{"widgets":[{"widgetId":"结果标签ID","text":"由需求独立计算的结果"}]}}
]}
```

combo通常发布 `currentIndex`，listbox当前行是 `currentRow`；`selectedCellText` 是
表格观察字段，不是通用的选项名称或保存ID。先核对首次运行回执，`value` 及其类型按
实际控件发布契约检查，中文显示名和业务ID仍分别对账。完整规则见
[DSH运行验证](../project/dsh-runtime.md)。
若整批预检明确返回 `No step was executed`，先修正上述请求再继续，不修改工程来迁就
操作类型错误，不原样重发同一请求。其它超时或已派发结果不能据此当作未执行。

新版插件按本次构建的真实控件类型，在派发前以 `unsupported_selection_expectation`
拒绝 combo/listbox 的 `selectedCellText`；整批请求会在任何步骤执行前检查。
这是参数错误，不是页面或Lua错误：按诊断中发布的字段重写请求，保持原业务期望，
不删失败记录、不重编工程、不重新搜索资料；独立操作要核对 `action.outcome`，
不能因为外层 `ok:true` 就宣称断言通过。插件不会自动改字段或用当前值替换期望。

本机 llama.cpp 的工具语法会约束对象字段顺序。插件的观察 schema 已将 `value`
放在 `currentIndex/currentRow` 等索引之后；生成断言也使用
`widgetId → currentIndex/currentRow → value`。旧定义中先声明 value、后声明索引时，
服务端可能把“索引后再写value”的生成限制成其它合法字段；这不是图库、控件或Lua错误，
加提示词、换显示名称不能修复。检查实际随包 schema，保留原始参数证据，
不要自动把 `selectedCellText` 当 value，也不要删除整个 expect 来绕过验收。

批量步骤也按服务端语法的必选字段优先顺序生成：`action/pageId/widgetId/operation/expect`
在可选 `index` 前；`expect.widgets` 内仍先索引再 value。插件保留动作分支，
不再在 operate 分支中嵌套 anyOf 条件；cell/edit-cell 所需行列和文本仍由整个批次的
运行前检查强制执行。参数生成对照正确不等于动作已经执行，必须检查真实逐步回执。

`items` 可为字符串数组，或对象数组。对象显示文字按 `label`、`text`、`name`、`value` 顺序取第一个存在值；保存值按 `id`、`value`、显示文字顺序取值。推荐明确写 `{ "id":"stable-code", "name":"显示名称" }`，不要以位置作为业务身份。

`items:["手动","自动"]` 配 `value:["manual","auto"]` **不是**显示名/ID的位置配对表：字符串选项自身就是其保存值。需要不同的业务ID时，把两者放在同一个选项对象中；单选 `value` 只放当前ID字符串。`hmi.py check` 对这种可疑平行数组给只读提示，不擅自重写或拒绝旧工程。修改选项顺序或显示文字时保留ID，同时核对初始 `selectedIndex/currentText/value` 一致。

**必须区分已保存选项与运行选择值。** 当前 `selectionDefinitionSource()` 会优先把含 `id/value` 的 `props.value` 对象数组当作选项定义，即使 `props.items` 已非空；它不是“单选状态列表”。因此只在 value 放一项 `{id:"medium",name:"中级"}` 会把真正选项缩成一项，不能凭 items 有三个字符串宣称三项都可选。该兼容路径合法，不把所有 value 数组一律判错。新静态示例可用下列不含歧义的形式，初始化选项、值与索引一致；已有工程修改前先查清使用的是哪条路径：

```json
{"items":[{"id":"low","name":"初级"},{"id":"medium","name":"中级"},{"id":"high","name":"高级"}],"value":"medium","selectedIndex":1,"currentText":"中级","multiSelect":false}
```

单选 combo 应用 `value` 的顺序是：先精确匹配 item 的保存值，再把可解析整数当索引，再匹配显示文字，最后才写入可编辑文字。数字字符串因此可能被解释为索引；业务值本身为数字文本时必须用明确 item ID 并验证实际选择。`selectedIndex` 为0基，`-1` 表示无选择。

在设计器原生保存中，静态单选 `combobox` 只写 `value` 且命中明确选项 ID 时，保存会同步该选项的 `selectedIndex` 和 `currentText`。只写空字符串会清空初始选择。显式填写 `selectedIndex` 或 `currentText` 的请求保留其指定状态。连接模式保存后，用 `hmi_workspace_inspect` 传目标 `pageIds`、`widgetIds` 和 `fields:["value","selectedIndex","currentText"]`，从 `pages[].widgets[].properties` 读回三项。实际运行时核对 `currentIndex`、`text` 和 `value`。

单选 `combobox`、`listbox` 可以用布尔属性 `strictValueMatch:true` 按选项保存值匹配。绑定传入未知值或空值时会清除当前选择，重复 ID 取首个匹配项。显式设置 `selectedIndex` 仍按行操作。默认值为 `false`。例如选项 ID 为 `1`、`2` 时，严格模式下写入 `"1"` 选中第一项，写入 `"0"` 后为 `-1`。可用 `hmi_capability_query` 的 `fieldPaths:["strictValueMatch"]` 查验类型和默认值。

### 可编辑单选：建议值与自由输入

可编辑输入需 `editable:true`。`inputSearchMode:"suggest"` 只接受已有显示名称，提交未知文字后恢复已有选择；`"custom"` 允许未知文字作为当前值。两种模式均不把键入内容插入 `items`。匹配已有名称时回读其稳定ID；custom提交未匹配文字时应回读该文字，且 `selectedIndex:-1`，不能仍把旧行的ID当新值。选项数、显示文字、保存值要分别检查，不能只看输入框上已经出现新文字。

在 Windows 交互仿真中，先从运行状态核对 `canInput` 和 `inputSearchMode`，再用 [原生操作工具](../verification/runtime-operation-matrix.md) 提交文字。核对显示文本、实际 `value`、`currentIndex` 和 `optionCount`。custom 的自由文字应独立于已定义选项，suggest 则恢复上一次有效选项。失败绑定仍需核对实际已提交值。

### listbox：显示名称不等于脚本身份

原生 `listbox` 的默认 `value` 对象数组是**完整选项定义**，不是当前选择；单选的真实 `ui:get` 返回选中项的ID。例如保存 `{id:"pump-a",name:"一号泵"}`，回读是`pump-a`，不是“一号泵”。轮换/分支表必须和这个ID域一致；用中文名称与真实ID比较会永远匹配失败，随后回退第一项，形成“按钮运行但选择不变”。选项改名保留ID，增加选项时同时更新定义、显示项和参与轮换的ID表，不把已有定义缩为当前一项。

`ui:set`也能按显示名称匹配，但不应依赖名称作为业务身份；目标不存在时返回成功也不保证选中了所需项。按钮写后核对真实get，不以bool成功代替选择验证：

```lua
local targetId = "pump-b" -- 来自该控件真实选项的稳定ID
local ok = ui:set("pump_list", targetId)
local actualId = ui:get("pump_list")
if not ok or actualId ~= targetId then
    ui:set("status_label", "选择失败，实际ID: " .. actualId)
    return
end
ui:set("status_label", "当前泵ID: " .. actualId)
```

`items`与typed `value`定义已经明确时，不必再查询全库；一次inspect取真实ID/目标字段/hash，一次update合并定义和回调。`selectedIndex`是已有整数属性，动态设置后应从get核对ID；`itemHeight`虽非默认目录字段，运行器支持预置和动态处理，但缺省对象上直接setProp不保证能创建它。默认中没有不等于禁止字段；保留已有配置。程序化ui:set内部屏蔽选择信号，按钮轮换通过不等于用户点选列表行或selectionChanged回调已验收。

`multiSelect=true` 时 combo 的 `value` 是选中项保存值数组，并用复选项呈现；`selectedIndex` 只表示是否存在选择，不能当作第一项的稳定业务 ID。listbox 的多选也返回保存值集合，排序或过滤后仍应使用 item ID，不保存行号作为业务身份。

**combobox 多选**初始状态与选项定义分开：`items` 对象的 `selected:true` 可声明初选；非空的纯ID `value` 列表是当前初选集合，而含id/name的对象数组仍走兼容定义路径。运行端曾在重载选项时丢失勾选标记、又没有应用初始ID列表；现有combo源码在初始化派发启用前恢复两条路径，非空ID列表优先。当前空初选不要留下相互矛盾的selected标记；不能把索引0当“第一项必勾选”。这不是listbox初选优先级的承诺，完整旧工程和全部动态/绑定组合也未因此验收。

多选 `ui:get` 返回 CSelectHelp 字符串。选中时第一行是 `id`、`name` 两列的表头，后续每行对应一项。列分隔符是字符 `string.char(1)`，行分隔符是 `string.char(2)`。清空后返回空字符串。使用 UTF-8 脚本可保留实际原生 ID 和显示文字。控件的运行属性 `value` 是带类型的 ID 集合。仅作展示时，可替换分隔符并将结果写给反馈标签：

```lua
local raw = ui:get("actual_multi_id")
local shown = raw:gsub(string.char(1), "="):gsub(string.char(2), ";")
ui:set("actual_status_id", shown)
```

多选下拉框和列表的操作回调均使用 `hmi_lua_edit_context` 和 `hmi_lua_apply` 的 `eventType:"selection_change"`。每次原生切换后，从对应控件读取已提交的选择。下拉框关闭时的当前行变化和列表的焦点移动属于导航状态。验收可让回调更新独立标签，同时核对 `selectedIds` 与标签中的实际 ID 和执行次数。

`showArrow=false` 只隐藏 combo 下拉箭头，不使其只读。`readOnly`、`editable` 和 `multiSelect` 共同决定编辑能力；多选模式的行编辑框不是自由文本入口。

### listbox：当前行与选中集合分开

listbox 的 `selectedIndex` 是从 0 开始的当前行。新建多选列表时，在 `items` 用 `{id,name}` 定义选项，在 `value` 单独保存 ID 数组。`value:[]` 表示初始不勾选任何项。即使当前行是 B，`value:["a","c"]` 也仅勾选 A 和 C。选项重排后保留每项 ID，按新显示顺序调整 `selectedIndex`。旧工程可以保留完整的 `value` 选项对象数组及 `selected` 标记。用设计器属性窗口调整当前行后，读回 `items` 和 `value` 核对勾选集合。

多项初选时保留完整`items`并为每个初选项设置`selected:true`，不要把`selectedIndex`误当整组选中项。旧构造末尾重装items曾将合法的多项初选缩成当前行一项；配对源码现先发布完整选项，再在启用用户动作派发前恢复配置中的初选集合。该修复限定构造初始化，不代表所有运行时items重载或仅改value的优先级已改变。

既有原生listbox也可把**完整选项定义**放在value对象数组中，items只保存显示串；这不同于错误的两份“显示名数组/ID数组”。此兼容形式已验证重排、初选B与原生增删选择；其中value不是当前选中ID列表，不能把未选定义删掉：

```json
{"items":["Gamma","Alpha","Beta"],"value":[{"id":"g","name":"Gamma"},{"id":"a","name":"Alpha"},{"id":"b","name":"Beta","selected":true}],"multiSelect":true,"selectedIndex":2,"currentText":"Beta","itemHeight":60}
```

原生多选行点击可增选及取消，取消最后一项后 `value` 为真正的空集合、`currentText` 为空，**selectedIndex仍可能保留最后当前行**。不能以 `selectedIndex>=0` 判断“还有选中项”，更不能把当前行当成已勾选的业务ID；用实际选中ID集合，脚本通过本页已说明的CSelectHelp格式读取。空 `ui:get` 的 `N/A` 若来自示例显示helper，只是展示回退，不是设备值或选项ID。

多选以稳定 ID 关联业务数据。多选下拉框和列表均可用 `hmi_runtime_verify` 的 `expect.widgets[].selectedIds` 核对完整集合，忽略顺序、保留 ID 类型。用 `selectedIds:[]` 验证清空。若业务要求精确顺序，使用 `value` 比较实际数组。`itemHeight` 控制行高，改动后核对列表视口内的实际行和原生点击效果。复选框命中区、滚动、键盘、修饰键和绑定失败回滚各自验收。

多选列表中，Ctrl+方向键/Home可只移动键盘当前行，不改变选中ID集合；因此当前行的 `selectedIndex` 更新不应被当成业务选择变化。空格/Ctrl+空格和复选框命中区会切换对应项的勾选与选择，实际选中集合、勾选集合和typed `value`应一致，选择变化回调每次提交只执行一次。滚轮只滚动视口，不应写入新的选择值。

当前listbox多选采用Qt `MultiSelection`，不是`ExtendedSelection`；未发布连续范围选择配置，不能承诺按住Shift就连续选中多行。隔离原生操作已核对：单选Shift+Down/End/Home仍选中唯一当前项；多选Shift+Down/Up/Home只移动当前行、保留原集合且不增加选择变化次数，Shift+Space才切换当前项，集合与实际回调同步。不要为“支持范围”猜造属性、替换整个控件或把导航行当作已选择集合；需要范围能力时明确实现边界。

只读限制用户输入，不应把多选改成单选或清除已选/勾选集合。配对运行端已将listbox的只读输入门控与multiSelect模式分开；原生负向按键及锁定→解锁→再锁定已有隔离证据，全部鼠标/绑定分支仍需分别验证。需要运行时锁/解锁的控件，不要保存顶层永久`readOnly:true`再期待`ui:setProp(id,"readOnly","false")`解除它；顶层/props均保持可写基线，用实际初始化入口和按钮通过字符串`"true"/"false"`改变动态readOnly。按钮只改变只读状态，不重填选项/重设选择来掩盖丢值。

初始化反馈也应从真实`ui:get`读取，不能把配置中的预期ID直接拼进label；否则运行器丢值时画面仍像正确，改初选后又会显示旧值。多选复用上述CSelectHelp展示转换，锁定/解锁后再读取实际集合及readOnly状态，不以按钮标题或脚本返回true代替当前状态。

单选列表直接绑定数值地址时，选项的实际保存值必须能编码为目标类型；显示名称不作为写值。当前选项解析优先取`id`，仅在id缺失时才取`value`；同时写`id:"auto"`和`value:7`不会变成写7，不能靠增加同名候选字段猜映射。既有选项修改前核对实际保存值和目标类型，不为绕过错误擅自改设备数据类型。

写失败应由原生绑定路径回滚，不在Lua选择回调里重设旧选项或预先报告成功。写-only的LOCAL/UINT16隔离验收已核对：非法文本编码失败后，实际内存值、当前项、selectedIndex和`ui:get`保持上次成功值，成功选择回调不增加；随后有效选择能继续写入并清除失败状态。诊断可用`ui:getProp(id,"tn_write_failed")`、`ui:getProp(id,"tn_write_error_code")`读取实际运行标志；它们不是应保存到TUI的配置，不手工清零掩盖失败。`virtual_plc_write_failed`也可能来自本地数值编码失败，不一定是网络/PLC断线。该证据不覆盖同时读写、外部断线、多选数组写数值或其它控件。

同地址读写需区分**绑定读取刷新**和**用户提交选择**：后者才能计作用户选择动作。单选listbox读写同一LOCAL LW0/UINT16的隔离实测中，另一个按钮通过真实`ui:write`修改该地址后，原生读取会刷新列表选中值；无需Lua轮询或`ui:set`列表来补刷新，也不应为此增加成功选择计数。读取返回值可保持数值类型，当前项ID及`ui:get`仍按该选择控件的字符串身份契约解释，不把所有内部值强制转成同一JSON类型。

`tn_write_failed/tn_write_error_code`记录该控件的上次写入结果，不是整个设备的当前通信状态。非法选项回滚后，其它写入使绑定读取恢复新值时，这两个标志可以仍保留失败；下一次该控件成功提交才清除。不要因“列表已刷新但失败标志仍true”就清标志、重写地址或修改正常程序。这里只验证同一本机数值地址、顺序到达的读取刷新，不代表外部断线、坏质量或乱序旧结果已验收。

**运行器版本边界**：配对源码已补齐当前行镜像与复选框状态到既有选择提交/失败回滚路径的连接。旧运行器可能显示勾选已变、实际get和回调却仍是旧值，或Ctrl导航后 `selectedIndex`滞后；应报告原生版本缺口，不让AI补轮询、手工计数或假选择来绕过。单/多选的键盘、滚轮、复选框以及重排/改名/初值修改已有隔离原生证据；这不等于正式运行器已替换，也不覆盖全部修饰键/初值组合、只读/绑定写失败及回调中销毁宿主。

**菜单点击与选中变化不是同一事件。** 业务逻辑依赖新选中值时用全局 `onSelChange` 直接拼控件ID，例如 `function onSelChangemode_select() ... end`，在函数中从 `ui:get("mode_select")` 取实际保存ID；`onValueChange` 为对应兼容变化事件。`onClickmode_select` 可能仅表示打开菜单，此时仍是旧选中值，不能用它验收选择完成，也不要因此改运行器把click强行等同selectionChanged。程序化设置值会屏蔽选择信号，不等于原生弹出、选中和回调已经发生。

## color_button

`colors` 是补充颜色字符串数组：运行端先保留固定内置色板，再追加有效且不重复的配置颜色；它不是替换整个色板，也不能用空数组表示不显示任何颜色。非法颜色会被跳过；`defaultColor` 是未提供有效当前值时的回退。用户提交选色后 `value` 与运行属性 `selectedColor` 更新，并触发 `valueChanged`。保存 Lua 回调时给 `hmi_lua_edit_context` 和 `hmi_lua_apply` 使用 `eventType:"value_change"`，在回调中用 `ui:get` 读实际颜色。

只读色样仍用 `color_button`。保存初始 `value`，并通过 `widget.setMetadata` 的 `metadata.readOnly:true` 锁定操作。仿真应能看到当前颜色，点击只读色样时调色盘保持关闭，颜色保持原值。

`enableCustomColor` 或 `allowPalette` 任一为 true 时，菜单允许“无透明颜色”特殊值 `"-1"` 和系统取色器。`"-1"` 不是普通十六进制颜色，不能格式化为 `#FFFFFFFF`。颜色值通常规范化为 `#RRGGBB`，但保存/写入设备前必须确认目标寄存器要求的编码；界面颜色字符串不是 PLC 整数编码的通用定义。

已有颜色按钮可由另一个真实按钮更新主值，再回读选择结果：
```lua
ui:set("status_color", "#22C55E")
local selected = ui:get("status_color")
```
主值value驱动实际色块；selectedColor适合回读，不能只写这个镜像而忽略已有value的优先级。colors只是候选表、defaultColor只是回退色，二者不代替当前选择。原生回读可规范化为小写十六进制，比较时先统一大小写，不为此改原文件名或PLC编码。

不需要系统取色的页面须同时明确`enableCustomColor:false`、`allowPalette:false`。按钮更新颜色、追加候选、用户从弹出菜单选色、系统自定义取色是不同验收项；前者的真实色块/回读通过，不等于后两个弹窗路径已测。

两个自定义开关都为 false 时仍能从内置和补充色板选色。互动运行的 `color_button` 发布 `canGesture:true` 时，用 `hmi_runtime_operate` 的 `color-palette-select` 选择实际色块，`color` 传 `#RRGGBB`，在 `expect.widgets` 核对原生 `value`。发布 `colorPickerAvailable:true` 时，用 `color-picker` 打开自定义颜色对话框，带 `color:"#RRGGBB"` 和 `decision:"confirm"` 或 `"cancel"`。确认时核对实际 `value` 和回调反馈，取消后核对进入前的值和反馈均保持。这个自动验收走隔离运行实例的 Qt 色彩对话框，系统吸色和 PLC 编码分别验收。只读色样核对 `readOnly:true`、`canGesture:false` 和不变的值。

## 证据和验证边界

复选、单选、下拉与滑块的组合、草稿/应用分离及禁止应用分支，见包内[输入与选择工作台](../../assets/examples/input-selection-workbench/README.md)。先按其ID表读配对Lua，或用page_builder的inspect只取目标字段；不为少数属性读取整份页面默认配置。该示例的运行证据不覆盖本页所有属性或下拉弹出菜单的人工操作。

依据包内/配对运行器契约：`src/widget_factory/controls/binary_controls.cpp`、`selection_controls.cpp`、`button_control.cpp` 和 `runtime/runtime_action_dispatcher.cpp`。以上说明来自当前实现阅读；三态、实际 PLC 写入、全部多选组合和系统取色器尚未逐项运行验证。
