# Lua 值、返回值和错误分支

从 [完整脚本练习工程](../../assets/examples/script-workflows/README.md) 的 `calculateValue` → `refresh_local_value` 开始读。本页解释为何这样写；准确重载签名仍查 [CUILuaUtil](../../catalogs/lua/api_examples_v2_src/CUILuaUtil.json) 和对应 owner。

## 控件与地址不是同一命名空间

| 调用 | 输入的意义 | 第一返回值及处理 |
|---|---|---|
| `ui:get(cid)` | 当前页真实控件 widgetId | string；可能为空，不直接参加算术 |
| `ui:set(cid,v)` | 控件 ID 和字符串值 | bool；false 表示没有成功更新 |
| `ui:read(deviceId,segment,address,type,length)` | 设备内部 ID、地址段、段内地址、解释类型、该地址服务的长度单位 | string；空或不可转换时停止计算 |
| `ui:readByID(variableId)` | 工程登记的变量 ID | string；不是把 IP/地址拼起来当 ID |
| `ui:write(...)` | 真实可写设备地址 | bool；成功不自动证明物理过程达成，本练习不调用 |
| `ui:luaError()` | 无参数 | 最近 Lua/宿主错误文本；按具体 API 判断清错，不能把所有成功调用视为自动清错 |

`deviceId="0",segment="LW",address="0",type="UINT16",length=1` 是本地 HMI 字地址；不是网络 PLC，不需要 TCP 端口。读取没有结果时显示错误，不偷偷使用演示值冒充实际读数。工程没有声明点位/不需要硬件的纯算法测试可以显式用测试输入 `"21"`，但测试数据和实际读取路径必须分开。

已登记采集点（含LOCAL）与`.tnp.variables`自定义local/global命名变量是不同身份。`ui:writeByID(string,string)`的字符串参数不证明它是命名变量setter；不要把`local.<页面>.<名称>`直接套进点位写接口。命名声明、编译存储和实际运行读写分别按[命名变量](../project/variables.md)验证，接口未发布或未证实时保留缺口，不改成另一个地址假装原需求完成。

当前运行器的 `ui:read`、`ui:write`、`ui:readByID`、`ui:writeByID` 有明确的错误生命周期：失败时保存错误；成功时清空宿主错误。因此在每次这些调用后立即捕获 `ui:luaError()`，不要等另一次成功读取后才查询前一次的错误。读取返回空串本身不能区分合法空文本与失败，写入检查实际 bool 返回。已加载登记服务时，不存在的点位 ID 读取返回空串、写入返回 false，错误为 `collected_variable_not_found`；服务未就绪是另一种错误，不能混为不存在 ID。随后成功读取真实登记点位会清空错误。这个清错规则仅针对上述四个接口，不能外推到 `ui:set` 或其它宿主函数。

批量状态写入后统一回读时，每个地址只保留一个最终期望值。例如阶段位先全部写 false、再把其中一位写 true，却同时核对旧的 false 和新的 true，必然自相矛盾。若业务确实需要中间态，应在对应步骤立即核对，不把它与最终态混作一组断言。REAL32 回读经过单精度量化，不能直接与 Lua 数字字面量做精确相等判断；先拒绝读取失败、非数值及非有限值，再按真实类型、输出精度和业务容差比较。整数仍精确比较，不用放大容差掩盖错误类型、字节序或地址重叠。

例如 `0.66` 的 REAL32 解码约为 `0.6600000262260437`，即使写入正确，用固定 `1e-9` 仍会误报回读失败。对这类单精度量值按业务分辨率选择绝对/相对容差，并检查实际回读；不要删掉确认或反复重放应用按钮。状态位和整数计数不套这个浮点规则。

`string.format`中的显示用百分号写成`%%`，如`string.format("%.2f %%", output)`；直接显示的普通字符串仍写`"— %"`，不要全局替换成双百分号。格式中的每个数值/文本占位符都需对应实参，先检查数值有效性；`"%.2f %"`可能在原生回调中报`bad argument ... to 'format' (no value)`，即使Lua语法和工程编译都已通过。遇到回读标签停在占位值，按本次运行日志的阶段/行号修格式调用，不先改设备类型或用pcall吞错冒充刷新成功。

文件接口同样需要核对真实边界。当前 Windows 绑定的 `cutil:writeFile` 走窄字符 fopen/fwrite，不能仅因页面 Lua 为 UTF-8 就宣称导出的中文 CSV 是 UTF-8；应检查实际字节与读回内容。`CTNFileUtil:fileExists` 则走另一条文件系统路径，中文路径可能在写入成功后仍被其拒绝。新建示例导出文件可用稳定 ASCII 类型名和序号，保留界面及 CSV 的中文内容，继续核对写入、存在性与实际内容；这不是更改原图库文件名的许可，也不能靠删除失败分支伪造成功。

内容写入的公开签名为 `cutil:writeFile(fileName, content) -> boolean`；`CTNFileUtil:createFile` 不能代替写入CSV内容。目录接口准确名为 `directoryExists`、`createDirectory`，文件检查为`fileExists`，均按实际bool处理；不要猜`dirExists`或从owner等于类名筛选清单（条目owner表示发布来源，如baselib_v4）。导出表格时序列化真实记录、正确转义CSV字段，再写入并核对存在性及实际行/值；不同筛选结果若均需保留，使用不同目标名，不能后一份覆盖前一份后声称两份均已验证。

路径辅助也不能凭名字推断：当前`cutil:getFullFilePath(rel)`实际拼接**可执行程序目录**，不是将rel相对当前工作目录规范化，也不是工程路径解析器；`getExePath()`同样不是用户工程目录。若要求相对运行工作目录导出，直接把已有约定的`data/.../file.csv`相对路径交给文件接口，并明确显示其基准；写前创建/核对本次需要的目录与返回值。需要绝对工程目录或存储设置时仅使用宿主确实提供的参数/API，不用上述函数假装满足，也不调用Shell获取路径。安装目录可能只读，不把其默认当业务数据目录。

`data/...`也不自动表示“当前XDP同目录”。当前DSH运行载体把进程CWD置于运行根的`view`，而工作XDP可在其UUID子目录；相对CSV和独立SQLite文件会落到前者。不同工程共用运行根时，同名输出有覆盖风险；只在已确认专属的测试根或宿主明确提供的数据目录中写入，不能仅凭runId宣称文件隔离。现有`ui:getDir()`是交互选择目录，不是当前加载工程路径getter；缺少准确目录来源时报告缺口，不猜接口或改全局CWD。

## Windows 旧 Lua 字符串边界

UTF-8源码文件不代表旧Lua接口传入C++的每个string都是UTF-8；本轮Windows兼容运行路径交换GBK字节，不应为此把工程或Lua源文件改存GBK。`cutil:a2u(text)`返回UTF-8字节，只有已确认输入是本地编码、目标接口需要UTF-8时才用，不能全局套转换或二次转换已经正确的UTF-8。

这里的 `cutil` 是已绑定实例，调用必须保留冒号：`cutil:a2u(localText)`。`cutil.a2u(localText)` 缺少 self，会报 `argument #1 is 'string'; 'cutil' expected`；即使先检查了 `cutil.a2u` 存在，也不能省略调用时的实例参数。这是调用签名错误，不应通过改编码或吞掉异常解决。

当前运行端的 Lua `ui:set` 包装已根据调用脚本的编码处理文本。页面中文字面量及同一编码下的拼接直接传入，例如 `ui:set("实际labelID", "加一成功：当前值 " .. tostring(value))`。本机计数器验收中，额外套一层 `cutil:a2u` 会使中文状态乱码。旧运行端按目标版本核对转换边界，并实际检查中文回读。SQLite、HTTP 等明确要求 UTF-8 的接口各按自身约定处理。

- 旧树`setHelp(CSelectHelp)`五列路径按本地编码读取，原中文不要再转；同一兼容树的`addNodes(name,...)`和`setValue(id,name,img)`使用UTF-8转换边界，本轮实际通过`cutil:a2u(name)`保持“泵C”和改名后的节点中文正确。`getValueByName(id,"name")`则已经返回UTF-8字节，可直接`ui:set("tree_status", nameUtf8)`；不要再a2u，也不能直接拼接本地编码中文前缀。确需前缀时先将前缀单独转到同一UTF-8编码。
- 当前Windows `CLuaGridUtil:setValue(row,field,text)` 走 `CTNGridCtrl::SetGridValue` 的本地GBK字符串重载，`getValue`同样返回本地字节。页面Lua中已由宿主转换成本地编码的中文原字面量可直接传入/比较，不套label用的`a2u`，也不将其误当UTF-8再次`convertCode`。实际用电页把“投入/切除”先a2u后传Grid曾显示乱码；这不意味着所有表格/平台都要全局改编码。明确来自UTF-8接口的值才按该边界转换，保留源码UTF-8、稳定ASCII字段键和原数值；仍须看实际单元格与PNG。
- `ui_list/list_view`的`setHelp/addHelp`经`legacyUiText`优先识别UTF-8；某些GBK字节（例如“停止”）恰好也能解成其它UTF-8字符。本轮对进入这些列表的中文字段值显式`a2u`，实际模板回读/PNG确认“停止、待机”正确，保留ASCII字段键/ID。
- 两种列表的`get/getProp`经`legacyUiBytes`返回本地编码；不能把其中文结果与已经`a2u`的字符串按字节直接比较。业务用未转换的稳定ASCII行ID判重，显示文字只做呈现/回读；不要删除中文、改英文或替换控件来掩盖编码问题。

以上限定于已核对的Windows旧Lua兼容路径，不能外推到Linux或已明确采用UTF-8的新接口。编码转换成功也不证明模板存在，仍须逐字段回读与看图。

## 写入前的运行状态联锁

复位、配方下载、维护清零等操作若要求设备停止，点击回调必须在**写入前**读取真实运行状态并拒绝运行中操作。不能只依赖父页定时器以后不消费请求、按钮灰态或事后提示；读取失败/无法判定也必须拒绝，不能 `tonumber(raw) or 0` 当作停止。

BOOL读取有 string 返回契约，Lua 中 `"0"`、`"false"` 都为真。以下只把明确的0/1、false/true表示转换为布尔，地址替换成本工程真实运行位：

```lua
local raw = ui:read("0", "LB", "1", "BOOL", 1)
local readError = ui:luaError() -- 必须立即捕获，不能等其它成功读取后再查
local value = tostring(raw):lower()
local running
if value == "1" or value == "true" then running = true
elseif value == "0" or value == "false" then running = false end
if readError ~= "" or running == nil then
    -- 展示无法安全判断的原因；不改请求位、计数或历史
    return
end
if running then
    -- 展示运行中禁止操作；不提前置请求位
    return
end
-- 确定停止后才做本次请求的写入，并核对真实返回值
```

针对这一分支验证“运行中不写”和“停止后写入/由消费端完成”，分别对照请求位、计数和可见反馈；不把一个通用 click 返回成功当成联锁验证。

启动许可和持续运行联锁是两项要求。泵/阀/液位的本地演示若声明“关阀停流、低水位停泵、维护锁定”，不仅启动按钮要检查，关阀、改变水位、维护切换和周期推进也要按真实点值核对；阀已关却继续写流量或液位变化属于不同步。连续过程每次推进前先验证许可，按业务阈值钳制本步结果（例如从89向上限90推进5，只能到90，不能先到94再报到限）。暂停/故障不能仍允许推进或完成；完成计数只在合法状态转换时增加一次。手动模式不豁免安全联锁，主备/轮值文字必须与实际选择条件一致。危险许可读失败必须拒绝，不用 `tonumber(raw) or 0` 解释成“无故障”。

多点“跳停/锁定”不是事务：各写入都要保留即时错误并读回最终状态，部分成功时展示实际结果，不无条件报告“已跳机/全部关闭”。这不授权自动重试不确定写入或伪造回读；纯LOCAL仿真通过也不认证真实PLC的停机安全。只验证本次新增/改变的运行分支，不能因一次请求失败反复重放已送达操作。

状态转换后的提前返回也要刷新实际状态。例如注水切到排水时已确认写入停止，随后因出阀未开而拒绝排水，界面不能仍显示“注水中”。在已经改变状态的分支回读并统一刷新模式、阀和管道，再显示本次拒绝原因；不要依赖只在运行态执行的周期器稍后补刷。切换策略按业务决定（先停后校验或先拒绝且保持原过程），不能为满足旧断言偷偷改语义。验收分别核对最终状态与拒绝反馈，不能只检查提示文字。

写BOOL时同样先解析并拒绝无法识别的文本，再发明确的`"1"/"0"`；不能把任意非空字符串当真，也不能悄悄改成false。运行端源码候选对`ui:write`以及本地/外部变量`ui:writeByID`的BOOL/BOOLEAN/BIT复用解析失败保护，返回false与`device_value_invalid`，不向实际写入服务发请求；外部按ID写入先查登记类型，非BOOL类型不改变原有文本转交语义。Windows私有QA已实际验证登记的LOCAL LB/BOOL点按ID写`"1"/"0"`和拒绝`"not-a-bool"`，独立本地内存回读与直接地址读取一致，失败后原位保持；外部BOOL点的对应拒绝也已有实际驱动证据。旧安装程序未因此自动替换，BOOLEAN/BIT别名、其它输入、数组和其它非法类型仍未据此全部验收。错误应在后续调用前立即保存；确需确认实际状态时可再读取同一地址/同一点位并展示保存的错误与新读数，不能用读其它成功地址来掩盖前一次失败。已确认`device_value_invalid`是在写服务前拒绝；网络失败的false仍可能表示设备已执行但ACK丢失，两者不能混为同一种失败。

LOCAL数值输入还要检查声明类型的范围及有限性，不能靠掩码、取模或`tonumber(raw) or 0`清洗非法值。私有QA已验证UINT16/UINT32按ID写入越界时返回false、保留原值，REAL32的非法文本及不可表示的`1e40`也保留原值。现有LOCAL数值失败可给`virtual_plc_write_failed`，不要把所有输入失败强行改判成BOOL的错误码；捕获实际返回和即时错误，再以同一点/同地址的真实读数核对。该修复限定LOCAL物理整数标量，不外推到模拟点或外部驱动；位域先按自己的位宽做RMW，不将完整原始位模式当作普通signed标量再次拒绝。64位边界、其它输入组合和跨平台仍需独立验收。

## 一个可复用的纯函数

复用本地 helper 时，把 `local function` 声明放在引用它的函数定义之前，或正确前置声明。即使调用者稍后才执行，定义在声明点之前的函数体也可能捕获同名全局 nil；把 helper 移到文件头而不移动其依赖同样会出错。工程 JSON 检查和自写括号/关键字扫描不等于真实 Lua 加载通过。

```lua
local function calculateValue(raw, gainText)
    local value, gain = tonumber(raw), tonumber(gainText)
    if value == nil then return nil, "原始值不是数字" end
    if gain == nil then return nil, "倍率不是数字" end
    if gain < 0 or gain > 100 then return nil, "倍率须在 0 到 100 之间" end
    return value * gain, nil
end
```

自定义函数可以约定 `结果,error` 两个返回值，调用者先查 `结果==nil`。不能用 `if not result` 识别所有宿主失败：Lua 中 `0` 和空字符串都为真；某些返回值是计数、void 或 CIntent。`tonumber("0")` 是合法零，`tonumber("")` 是 nil。`tostring(false)` 是文本 `"false"`，不等于 JSON false；`setProp` 的字符串接口也不应套用其他接口的 bool 判定。

`ui:setProp(cid, key, value, needSet=true)` 的 **value 是字符串**，可选的 needSet 才是 Lua boolean。例如 `local r = ui:setProp("pipe1", "pipe.enable_flow", "false")`，须检查 `r == 1`；不能写第三参 `false`，也不能因 `-1` 在 Lua 中为真就显示成功。属性的原生布尔/数字/数组类型由运行器按既有字段解析字符串恢复；`.tui` 中的 JSON bool/数组仍保持原生类型，不因此改成字符串。此接口的 getProp 也是字符串回读。不能以 `pcall` 代替参数契约；遇到原生异常先保留错误调用与栈，区分参数错误、媒体输入和运行端问题，不仅凭最后出现的控件名称归因。

`pcall` 只捕获 Lua 异常，不将业务失败转换成成功，也不能撤销已经执行的写入：

```lua
local ok, result = pcall(function() return cutil:trim("  Batch A  ", " \t") end)
if not ok then
    ui:set("status_label", "函数异常：" .. tostring(result))
    return
end
if not ui:set("name_result", result) then
    ui:set("status_label", "结果控件不存在或不可更新")
end
```

## cutil、宏与动作的返回值不同

- `cutil:trim(s,t)` 的两个参数是源文本与要裁剪的字符集合，返回文本。保留 `t=" \t"` 的真实空白。
- `cutil:floor(number)` 返回向下取整后的数值；先完成输入数值校验。
- `function.call` 动作的 inputs/outputs 是结构化配置，见 [公共函数](functions.md)。不能把 `cutil.trim` 的标量返回和动作执行成功状态混为一谈。
- `tn_` 前缀函数通过页面宿主调用时必须返回 CIntent。检查字符串 `code` 转数值后的含义，再读取 error。普通 table 即使有同名字段，也不是 CIntent。

参数化公共宏（如 `tn_stable_write`）不应直接挂成一个无参数的点击处理器；用普通全局包装函数显式传入参数并检查返回。练习的 `tn_demo_label` 无硬件写入，展示相同 CIntent 契约。它是工程自定义宏，不冒充系统预装函数。

常见错误：点号调用丢失 self；把 `ui:write` 的 type/value 顺序写反；把计数 0 当 false；忽略 void 重载；把输入错误清洗成 0；先写 PLC 再校验参数；吞掉 pcall 的错误。对返回状态必须逐 API 处理，不能套一段通用“失败就 retry”循环。

源码依据：运行器 `runtime_lua_util.h/.pkg`、`runtime_lua_util.cpp::CUILuaUtil::get/set/read`，`runtime_page_host.cpp::invokeScriptFunction`，`runtime_action_executor.cpp::executeCommonFunctionAction`。部分旧 tolua 绑定还会回传引用参数；例子只消费已核实的第一返回值，不能凭返回列表长度猜业务结构。
