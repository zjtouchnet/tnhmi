# Lua 宿主 API 离线使用

外部AI界面任务的快捷路线：页面跳转不是名为navigate的Lua方法，直接看本页“Lua直接调用控件动作与页面导航”的 `ui:executeAction` 例子；不要grep整个API示例库找navigate。图表追加/清空用 `scripts/lua_api.py CLuaChartUtil.appendPoint --max-examples 1` 和 `CLuaChartUtil.clearData` 精确查询；表格先看 [对象与表格](lua-objects-and-tables.md)。CSV/文本内容写入查 `scripts/lua_api.py cutil.writeFile --max-examples 1`，不是查CTNFileUtil的FileStream/TextFile别名；目录创建/存在性由CTNFileUtil处理，路径、编码和错误分支见 [值与错误](lua-values-and-errors.md)。示例JSON是 `catalogs/lua/api_examples_v2_src/<owner>.json` 的 `examples` 数组，不是根目录owner文件或apis/items数组。查询返回未发布方法时停止猜别名，按准确语义入口查证。

包内 [Lua 清单](../../catalogs/lua/manifest.json)、[场景](../../catalogs/lua/scenarios_v2.json)、[对象示例](../../catalogs/lua/owner_examples_v2.json) 和 `catalogs/lua/api_examples_v2_src/<owner>.json` 可按需读取，无需程序 F1、MCP 或联网查询。先查对象，再查准确方法和参数，不把 C++ 内部辅助方法当公开 Lua API。

已知本轮要用的方法时，用 `python scripts/lua_api.py --queries CLuaChartUtil.setWnd CLuaChartUtil.setOption CLuaChartUtil.exportData` 一次取1..20个准确 API 的真实签名和返回类型，不重复逐方法调用或打印整个类。批量不带历史示例、不执行接口；不确定名称先有界 search，只有确需语义/示例的方法再单查。query、--queries、--search、--list-owners 四种模式不能混用。

学习顺序：[完整练习](../../assets/examples/script-workflows/README.md) → [值/返回/错误](lua-values-and-errors.md) → [事件实参](lua-events.md) → [原生对象和表格](lua-objects-and-tables.md) → [线程边界](lua-threading.md)。旧通用示例描述不替代这些经运行器实现核对的语义；尤其 allThreadStop 是查询，setHelp 的容器重载返回 void。

常用 `ui` 数据访问签名：

```text
ui:get(controlId) -> string
ui:set(controlId, valueString) -> bool
ui:getProp(controlId, propertyKey) -> string
ui:setProp(controlId, propertyKey, valueString [, needSet]) -> int
ui:hide(controlId) -> void
ui:show(controlId) -> void
ui:focus(controlId) -> void
ui:setFocusOutEvent(controlId, globalHandlerName) -> void
ui:read(deviceId, segment, address [, dataType="UINT16", length=1]) -> string
ui:write(deviceId, segment, address, valueString [, dataType="UINT16", length=1]) -> bool
ui:readByID(variableId) -> string
ui:writeByID(variableId, valueString) -> bool
```

显示/隐藏当前页的真实控件直接用 `ui:show(id)` / `ui:hide(id)`，例如父页隐藏或显示承载子页的tab；两者返回void，不用返回值判断成功。它们改变可见性，不关闭页面或销毁tab子页，也不是停止业务定时器的接口。先以实际可见页面/控件核验结果；无需猜`setVisible`或递归扫描源码。包内发布签名可精确查 `python scripts/lua_api.py --queries ui.hide ui.show`，底层绑定见 `catalogs/source-contracts/runtime/src/runtime/runtime_lua_util.pkg.txt`；该包没有对应的`runtime_lua_util.cpp.txt`，需要实现细节时先查source-contracts索引，不猜文件路径。

输入框焦点/提交只需先读[输入失焦与显式提交](lua-events.md#普通输入失焦与显式提交)，其中已有上述焦点接口、回调和初始化路径；无需为此扫描全部CUILuaUtil示例或猜`setFocus`别名。

地址读写的`length`按实际地址服务解释，不是统一的字节数或寄存器数。例如当前Modbus TCP的4x段REAL32/UINT32、length=1占两个16位寄存器，0x段BOOL则是一位coil；LOCAL数值点当前仍是一个按类型宽度解释的标量，增加length不产生数值数组，见[本地点长度边界](../devices/points-and-members.md#修改检查)。按驱动元数据保存`address_base`和字节序；该驱动`AB CD`是32位四字节不重排，16位的`word_byte_order`不替代32位的`dword_byte_order`，不能把这个默认外推到其它设备。地址段`0x`也不代表把地址字符串当十六进制数。BOOL公开读取可能返回`"true"/"false"`，不要因低层协议使用1/0就只接受数字文本；解析、错误捕获及写入前联锁见[值与错误](lua-values-and-errors.md#写入前的运行状态联锁)。

外部设备的`ui:read/ui:write`使用真实设备内部ID和设备地址服务；不能为使按钮成功而改成`0`/LOCAL。`ui:get`只读取控件主值，不能代替外部设备读回确认。写入返回bool不是写后的数值，也不证明机械过程完成；确需确认时，另用`ui:read`读取相同设备/段/地址/类型的实际字符串结果。数值读取为空或无法转换时按无有效值处理，不用`tonumber(raw) or 0`伪装成已恢复为0；文本类型的合法空值与错误区分见[值与错误](lua-values-and-errors.md)。也不在GUI点击回调里加sleep或忙轮询等待成功。

按钮读取失败时把本次结果明确显示为“读取失败”，不能继续把旧值当成本次读数；需要保留历史值时须另标“上次有效值”。显示错误不代表清空宿主诊断，不为清错额外读取成功地址，也不猜`clearError/getLastError`等未发布方法。由用户再次读取后，显示这次真实返回的新值；错误生命周期按[值与错误](lua-values-and-errors.md)处理。同步按钮耗时还可能包含与后台采集共用通信锁的等待，设备单次timeout不是整次按钮回调的总时限，不能把这段等待归为模型推理慢。

反过来，写入返回false也不证明设备未执行：请求可能已执行，只是确认包丢失。先保留写入结果，再核对实际设备状态；读回失败时保持“不确定”，不能凭旧显示值猜成功或失败。不要盲目重复启动脉冲、计数或业务执行等非幂等命令；重试须符合明确的幂等/业务确认策略。同步地址调用还可能等待通信结果，这段耗时不是模型思考耗时，也不能用GUI忙等掩盖。

`ui:get(id)` 读取控件主值；读取 `selectedIndex/currentText` 等指定属性用 `ui:getProp(id, key)`。不存在 `ui:get(id, key)` 属性重载：额外参数可能被发布绑定拒绝，或被Release绑定忽略后仍返回主值，不能因为得到字符串就当成正确属性。多选主值的CSelectHelp分隔符是字符值0x01/0x02，不是前两个字符；按[选择控件](../pages/property-selection-and-color.md)的表示读取，展示可用 `raw:gsub(string.char(1), "="):gsub(string.char(2), ";")`，不截断业务ID。`hmi.py check` 的离线配置通过不代表配对Lua的全部调用签名或回调已运行。

`setProp`返回整数：1成功，0未找到控件/调用环境不适用，-1字段不存在或转换失败；0和-1在Lua中都是真值，应比较`==1`。除专用几何/显示等入口外，通用字段必须已在原生props或Qt元属性中存在，绘制函数隐式缺省不算已保存字段。例如要动态旋转rect，先保存数字`rotationAngle:0`，不能等按钮运行时才创建它。已保存Map/List用完整JSON对象/数组字符串更新并保持类型；这是替换该属性值，不是对象深合并。缺键/类型不匹配时修正配置或输入，不增加权限、猜新接口或用硬编码反馈代替实际回读。

`readByID` 参数是工程登记的变量 ID，不等同于任意 `deviceId/segment/address` 拼串；直接地址使用 `read/write`。数值运算前 `tonumber` 并处理失败。不要将 `write` 的类型放到值之前。批量/结构数据应按实际 API 示例组装容器。

外部点位的非仿真`readByID`会经现有采集服务执行前台读取，不是单纯查询最近缓存。`writeByID`按登记点位的类型写入，不能通过调用参数临时指定另一种类型；修改点位地址但保留其ID时，原来的按ID脚本应继续使用该ID，见[点位修改](../devices/points-and-members.md#修改检查)。写BOOL只传明确的逻辑值，不用任意非空文本代替true；源码候选已为外部BOOL/BOOLEAN/BIT按ID写入复用直接写入的解析保护，其它类型仍保留原文本转交路径。旧安装包及其它输入/数组组合仍须独立核验，不能由技能文档更新假定程序已升级。

`local_hmi.json`登记的本地点同样使用真实`pointId`调用ByID接口，LB/BOOL实际访问本地位内存，读取可返回`"true"/"false"`。不要因为没有外部连接便改成`ui:get`或在Lua中保存假值。登记服务已加载时，不存在的ID读空串、写false并给`collected_variable_not_found`；立即保存每次错误，再决定后续处理，不注册虚构点位来绕过错误。后续合法读取会清错，不能回头用此时的空错误冒充前一次成功；完整规则见[值与错误](lua-values-and-errors.md)。

数值写入只传该接口接受的单值字符串，先检查类型范围并仍保留宿主实际返回；不能把`"1,2"`或JSON数组当成已发布的批量写协议。私有运行端已补LOCAL整数标量写入前的范围拒绝，UINT16/UINT32超界不再截断为0；本次LOCAL非法数值/越界返回的宿主错误是`virtual_plc_write_failed`，并非BOOL的`device_value_invalid`。不得为统一文案而伪造错误码、截断值或取消失败分支，旧安装包也未因技能同步而自动替换。

更新普通显示值不需要寻找BCG私有对象或C++ setter：`ui:set("实际仪表ID", tostring(number))`更新原生自绘仪表的运行value；`switch-gauge`传`"1"`/`"0"`表示开/关。`ui:setProp(id,"value",valueString)`委托同一set路径，返回整数1/0，不是Lua布尔。label/button的set显示文字，edit的set修改输入内容；这些调用不等于写LOCAL/PLC地址，真正设备读写仍用read/write或绑定。配置中的只读与运行显示更新也是不同概念。查范围、造型、颜色等专属属性时再按精确控件语义读取，不为刷新数值递归搜索运行端源码。成功返回仅证明找到控件并接受赋值，实际仪表呈现/绑定后续刷新仍需原生核对。

| 需求 | 按需读取的对象资料 |
|---|---|
| 页面/控件/事件 | `CUILuaUtil`、`cutil` |
| Grid/树/列表/图表 | `CLuaGridUtil`、`CLuaTreeUtil`、`CLuaUIListUtil`（ui_list）、`CLuaListViewUtil`（list_view）、`CLuaChartUtil`；树setHelp五列输入、两种列表包装与模板实例见[页面容器](../pages/property-page-containers.md)和[树契约](../pages/property-navigation-editor.md) |
| JSON/字符串/时间 | `CTNJsonUtil`、`CTNJsonValue`、`CTNString`、`CEDateTime` |
| 结果表/参数/容器 | `CSelectHelp`、`CParamString`、`CKeyVMap`、`CVector` |
| 本地数据库 | `CTNLuaSQLiteUtil`、`LuaSQLite`；连接/结果对象与提交按示例 |
| 远程数据库 | `LuaICE`、`CTNICEDBPool`；与项目远端服务配置一致 |
| HTTP/TCP/串口/文件 | 新 HTTP 使用 `CTNHttpUtil`，见 [HTTP契约](lua-http-client.md)；`CTNHttpPostUtil` 保持兼容；另有 `CTNLuaTcpClient`、`Serial`、`CTNFileUtil` |
| 推理 JSON/结果表与视频操作 | `CTNLuaInfer`、`CTNLuaPlayer`；先读 [媒体输出接口](lua-media-interfaces.md)，区分 Windows 推理空实现与真实 Linux 执行 |

`lua_api.py CLuaTreeUtil` 只查询已发布的类型声明，不是该类的方法列表。尚不知道方法名时，用 `python scripts/lua_api.py --search CLuaTreeUtil. --limit 10` 有界查找，再查询返回的精确 `Owner.method`；已知setHelp就直接查 `CLuaTreeUtil.setHelp`。不要因为类名查询没有示例便扫描全API库或猜别名。

公开的 `ui:executeAction(actionId [, parameters])` 的第一个参数是运行时动作类型/受支持的动作 ID，**不是控件 ID**。对于直接运行时动作，`parameters` 是该动作自己的参数表；例如 `control.update` 的控件 ID 放在 `target`，属性值使用 valueSource。无参数动作优先省略第二个参数，或传 `nil`；修正空表适配的运行端也接受 `{}`。非空数组不是参数对象，不能据此改变其它接口的数组/对象类型。不要把 `code = 'A001'` 之类字段当成通用动作参数，也不要把动作目录中存在的每个 `action.*` 项都视为 Lua dispatcher 已实现。

### Lua 直接调用控件动作与页面导航

运行端新版按设计器系统目录解析 `action.*` 别名。比如 `ui:executeAction("action.control.show", {target="status_label"})` 使用目录自带的显隐参数。调用时只传该别名的可编辑参数；固定命令和属性由原生目录提供。软件调用已挂接的按下或释放回调时，动作取得真实控件和触发器，因此 Lua 可以在按下时启动原生保持写入，由原生控制器处理释放、隐藏与取消。完整挂接仍以页面事件契约为准。

多步原生动作使用 `ui:executeActions(steps)`，在界面线程传 `{ {actionType=..., parameters=...}, ... }`。原生执行器处理条件分支、错误策略与 `flow.stop`；停止只结束这组动作。带 `thenSteps` 或 `elseSteps` 的单次 `flow.condition` 调用也使用同一路径；无分支调用仍返回条件结果。加入运行确认前核对目标运行端确有该方法，并按任务验证真实效果。

单步与多步原生动作都在界面线程调用；后台业务用原生线程接口返回 GUI 再执行。确认窗取消按布尔结果及错误分支处理；在动作序列中使用步骤自己的 `execution.onError`。读设备和控件的接口及线程要求见各自契约。

运行时 Lua 绑定将第三个 Lua 参数转换为 map，随后将不以 `action.` 开头的第一个参数作为动作类型交给运行时动作执行器。常见直接动作写法：

```lua
local ok = ui:executeAction("control.update", {
  target = "status_label", -- 当前页中真实存在的 widgetId
  property = "text",
  value = { sourceType = "constant", constant = { value = "ACKNOWLEDGED" } }
})
```

页面跳转使用 `page.navigate`，`target` 应是工程中真实页面 UI code/ID，而不是控件 ID；`navigationMode` 默认 `replace`，目录还定义 `dialog` 与 `tab` 模式：

```lua
local ok = ui:executeAction("page.navigate", {
  target = "home", -- 示例；替换为本工程真实首页 UI code/ID
  navigationMode = "replace"
})
```

如果意图是返回工程首页，也可调用运行时命令 `ui:executeAction("command.execute", { commandId = "page.home" })`；返回上一页则用 `page.back`。动作调用返回的布尔值用于判断同步执行/接受结果；`page.navigate` 的 replace 路径可能先排队再打开页面，所以 `true` 不是目标页已呈现的证明。需要验证当前页时，应另行检查运行时页面状态或用户可见结果。

已有owner的tab子页中，`page.back`是尝试关闭该子页，关闭片段可以拒绝，不保证切到工程上一张主页面；见[关闭生命周期](../pages/lifecycle.md#拒绝关闭不是隐藏页面)。真正关闭后由父页重新打开用`page.navigate`的tab模式和准确tabControlId，详见[页面容器](../pages/property-page-containers.md#真正关闭后重新打开)，不是向已移除的标签回写选择值。

不要用 `ui:openDialog("home", inputIntent, outputIntent)` 代替导航：该兼容 API 将目标页面托管在 `CRuntimePopupDialog` 中，以应用模态弹窗呈现，不会把当前页面切换为首页；当前运行时的 `openDialog` 以非阻塞 `show()` 打开并返回。只有确实需要弹窗时才用它。

### 确认全部报警

`action.alarm.acknowledge_all` 是运行端明确支持、无需参数的系统动作，可直接从 Lua 调用：

```lua
local ok = ui:executeAction("action.alarm.acknowledge_all")
-- 若需要显示结果，将 actual_result 换成本页真实 label ID。
ui:set("actual_result", tostring(ok))
```

调用返回实际布尔结果，不应直接把结果控件设为 `true` 或把报警状态设为已确认。该动作确认事件服务中的全部可见报警，不需要 `event_view` 提供选中行；单条或分组确认的上下文需求不能据此推断。

兼容注意：旧运行器可能在进入动作前把 `{}` 误判为空数组并返回 false；省略参数可避免此问题，不需更换动作 ID 或增加包装。调用后先保存返回值及 `ui:luaError()`，再进行其它读取/显示，避免后续成功读取清除前一调用的错误。验收应检查实际 `unack_count/last_event.state` 或事件记录确认时间，不能仅凭点击成功、空错误或标签文案判成功。

### 原生模态窗口的取消

`window.open` 打开原生模态窗口后，用户取消可能返回 false，宿主错误为 `system_dialog_cancelled:<runtime-ref>`（例如登录为 `sys_user_login`）。这是已打开后的取消，不是窗口不存在，也不是登录/改密操作成功。先捕获调用结果和错误，再展示“已取消”；不要把取消当网络/模型失败重试，不要为了绕过取消改变成 modeless、自动提交登录或清除任意错误。隔离验收须同时证明精确目标窗口可见及真实关闭，不能仅用这个错误字符串证明窗口出现。

此特定 ID 也支持 `ui:executeAction("command.execute", {commandId="action.alarm.acknowledge_all"})`，通过显式兼容分支进入同一个处理器。优先使用上面的直接调用；不能把这个特例外推为任意 `action.*` 的包装规则。系统变量目录缺少 `interactionAction` 字段，不等于这个已实现的直接调用不可用；也不能仅凭目录列出其它 ID 就推断它们已实现。

触发源、确认状态和实际只读系统变量见 [报警与工程事件](alarms.md#确认与状态读取)。

源码依据：运行端 `runtime_lua_engine.cpp::luaUiExecuteAction`、`runtime_lua_util.cpp::CUILuaUtil::executeActionValue`、`runtime_action_executor.cpp::executeRuntimePublicAction/RuntimeActionExecutor::execute/executeV2Action/openLegacyDialogInternal`；上述报警调用分别由 `executeSystemCatalogAction` 和 `command.execute` 的精确分支路由到 `acknowledgeVisible(-1, currentUserName())`。本段为源码核对说明，不代表这些 Lua 动作已经在目标工程中完成原生执行验收。

GUI 对象操作需在页面/GUI 线程执行；长时间读取、循环、等待不能放进点击回调无限阻塞。后台任务按照包内线程场景调度，返回主线程后更新控件。树节点脚本稳定标识使用 `id`，运行时生成的 `row` 不能当持久 ID；节点公开字段 `name/id/parentId/isforder/img/row`。

源码依据：设计器 `src/editor/lua/LuaApiCatalogData.inc`、`assets/help/lua/*`；运行端 `../tn_ai_app/src/runtime/runtime_lua_util.h/.pkg/.cpp`、`runtime_lua_util_stub.cpp`、`runtime_lua_engine.cpp::registerRuntimeLuaExtensionBindings/init`。这些 API 要在最终运行时宿主执行，但生成与编辑脚本不需要宿主安装。
