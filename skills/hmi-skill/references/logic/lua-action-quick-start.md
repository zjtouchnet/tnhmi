# 动作、函数与设备读写速查

新建运行时业务优先使用页面同名 Lua。已有页面只改处理业务所需的函数、控件和事件入口。界面属性按用户要求更新，设备定义、持续采集与绑定、权限、报警规则和记录配置在原生工程中声明。

| 当前任务 | 首选入口 | 这次需要先取得的事实 |
|---|---|---|
| 校验、清空、计算、更新控件 | `ui:get/set`、`ui:getProp/setProp`、`ui:focus/show/hide` | 当前页、真实控件 ID、值类型和事件 |
| 表格、树、列表、图表的批量处理 | 对应 `CLuaGridUtil`、`CLuaTreeUtil`、列表或图表 API | 对象、列键或节点 ID、重载及索引起点 |
| 跳页、确认、窗口、认证退出、配方、报警 | 单步原生动作可直接配置；多步业务用 Lua 串接，按需调用 `ui:executeAction` | 只取当前调用的动作 ID、参数、权限和执行时序 |
| 依赖上下文、结果映射的原生事件 | 继续使用原生事件链，Lua 执行其中的业务段 | 触发器、输入输出、失败分支及当前绑定 |
| 文字、时间、数字、路径、编码 | Lua 标准库或精确查询 `cutil` 方法 | Lua 签名和返回值；`function.call` 另按其公开目录 |
| 数据库、文件、网络或报表 | 按需查 `ldb`、`db`、`CTNHttpUtil`、对应文件和报表接口 | 真实服务、输入容器、超时、线程、结果和副作用 |
| 多页复用函数 | 工程公共模块 `.tnp.commonFunctions` | 导出函数名、既有模块和调用方 |

准确接口见 [宿主 API](lua-host-api.md)、[动作](actions.md) 和 [公共函数](functions.md)。目录中的动作及签名是检索入口，运行证据按动作、平台和版本分别核对。区分 `void`、整数、布尔、字符串及 CIntent/CSelectHelp 等宿主对象。

## 控件、点位、设备地址分别读写

| 意图 | 调用 | 选择键 |
|---|---|---|
| 取当前页面输入 | `ui:get(widgetId)` | 真实控件 ID |
| 访问已登记采集点 | `ui:readByID(pointId)`、`ui:writeByID(pointId, valueString)` | 真实点位 ID，沿用登记的类型和地址 |
| 访问明确的运行地址 | `ui:read(deviceId, segment, address, dataType, length)`、`ui:write(deviceId, segment, address, valueString, dataType, length)` | 真实设备内部 ID 和地址契约，写入值是第四个参数 |
| 读已公布的系统值 | `ui:getSystemVariable(systemVariableId)` | 系统目录 ID；是否可写取该条目的明确能力 |
| 新增 dev、连接或点位 | `hmi_device_catalog_query`、`hmi_device_meta_query`、原生设备变更 | 现用融合驱动、所选实现和原生元数据 |

- 项目里已有采集点时优先按点 ID。外部点的按 ID 读取在非仿真时可能发起即时通信；持续刷新用读绑定。写入失败时先处理原结果，禁止再以裸地址重放同一次写入。
- 先确认点位保存成功，然后从提交回执的 `tempRefMap[ref].pointId` 取原生 ID。把地址、点位编号和控件 ID 分开。跨轮缺少映射时用 `hmi_operation_get` 取原操作回执，已有点位可批量查询当前设备。成组处理时先列出回执中每个点位的 ID，循环遍历该数组，禁止按首个 ID 加偏移推算。
- 新建控件后，从保存回执的临时引用映射取持久化 `widgetId`。配对 Lua、页面生命周期、`ui:get`、`ui:set` 和回调名均用这个 ID。用一次页面清单补足缺失的映射。布局批次的 `tempRef` 在运行端无法寻址。
- 本机仿真中未显式配置的数值点通常限制在 0–100。脚本要写入更大的工艺值或阈值时，先按实际点位设置项目仿真量程，并在运行端读回确认。[仿真配置](../devices/simulation-and-monitoring.md)
- 有联锁的启动回调先读取急停、门禁和故障状态，条件满足后才写启动命令。模拟故障与恢复由独立操作改变联锁状态。运行验收先验证联锁未满足时拒绝启动，再验证恢复后可以启动。
- 参数编辑器使用操作员熟悉的工程单位。例如接受 45.5 ℃ 的输入，校验工程范围和精度后把 455 写入 0.1 ℃ 寄存器，独立读回另一个已接受设定点并除以 10。提示文案应区分请求已发出与设备已接受。操作停止和报警确认也以独立状态读回报告结果。
- `deviceId="0"` 是本地 HMI。设备名、IP、驱动名、工程 local/global 变量 ID 均有独立身份。显示地址和运行地址须取准确转换；一基址 Modbus `4x` 显示 `101` 对应存储 `100`。长度和位域取当前驱动规则。
- 设备读取返回字符串，写入返回布尔值；调用后立即读取 `ui:luaError()`。判断合法空文本、`"0"`、`"false"` 和通信失败，按业务要求核对真实读回。
- 读写文件统一用冒号调用 `cutil`。查大小用 `cutil:fileSize(path)`，追加文本用 `cutil:appendFile(path, text)`，读取用 `cutil:readFileAsString(path)`。
- 创建设备时仅在元数据筛选后仍有不同可用实现时询问用户。只给型号和连接参数时仅创建设备；点表取用户提供的规格。点位新增、修改和删除以当前工具能力为准。配置成功与现场通信验收分别记录。

详见 [设备与点位](../devices/ai-configuration-authoring.md)、[点位引用](../devices/device-point-binding-workflow.md) 和 [值与错误](lua-values-and-errors.md)。

## 最短写入路径

- 工程对话中的现有页面业务优先一次 `hmi_lua_edit_context`。用 `event:{widgetId,eventType}` 定位控件的实际回调及原生入口，用 `widgetIds` 限定相关控件，按需用 `query` 查常用脚本。按 `lua.eventEdit.strategy` 决定修改实际回调、创建约定回调、沿用已有原生步骤或进一步读页面脚本。
- 只读采样可在同一个 `hmi_lua_edit_context` 传入实际 `pointTargets`、反馈控件 ID 和 `nativeUiApis:["readByID","luaError","set"]`。使用返回的运行时签名和已保存的字符串点位 ID，每次读取后立即检查错误。查询已返回所需信息时，直接进入保存和运行验证。
- 只保存 Lua 时，直接用 `hmi_lua_apply` 提交 `pageId`、`operationId` 和局部 `edits`。精准修改一个控件事件时带同一个 `event`，工具按当前工作区版本和实际脚本校验。初始脚本为空时用 `initialSource`。收到保存回执后，用运行器触发真实控件事件并检查效果。结果待确认时用同一个 `operationId` 查询。
- `edits` 是 JSON 对象数组，例如 `[{"oldText":"return 1","newText":"return 2"}]`。报 `lua_edit_invalid_edits` 时没有保存，检查数组是否被整段引号包裹，再按当前已保存源码修正参数。替换文本为空可以删除匹配的原文。
- 新控件保存并取得真实 CID 后，读 `hmi_lua_edit_context` 的事件上下文。若返回 `lua.newHandler`，按其参数调用 `hmi_lua_apply`，用 `newHandlerBody` 传入回调内部语句。宿主生成函数声明并追加到现有脚本。已有回调按 `lua.eventEdit` 精确修改。
- 在提交的 Lua 源码中用实际换行分隔语句。字符串内部的 `\n` 保留为 Lua 转义。收到 `lua_source_escaped_newlines` 时直接修正原提交参数，用同一 `operationId` 重试。
- 页面脚本和生命周期按 Lua 5.1 编写。需要向下取整时用 `math.floor(a / b)`。检查普通文件是否存在用已发布的 `cutil:isFileExist(path)`。给 CSV 补表头时，用 `cutil:fileSize(path) == 0` 一次判断空文件或缺失文件。
- 读取逐行 CSV 时可用 `for line in string.gmatch(csv, "[^" .. string.char(13, 10) .. "]+") do ... end` 跳过空行。这种写法在 JSON 中提交 Lua 时无需嵌套换行转义。
- 需要捕获文件写入异常时，用 `pcall(function() return cutil:appendFile(path, text) end)`，保留方法接收对象，并同时检查 `pcall` 状态和实际写入返回值。
- 涉及设备点位和原生配置的混合任务，一次调用 `hmi_context_prepare`。`pages/widgetIds` 限定页面和控件，`luaTarget:{pageId,widgetId,eventType,functionNames}` 选事件或函数，`pointTargets:[{deviceId,pointIds}]` 选真实点位。需要时加 `luaMethods/actionIds` 取精确签名和原生参数。
- 已有入口的业务调整优先用一次 `script.patch.edits` 修改相关函数。自动回调足够时直接定义该回调。确实需要新增控件或变更事件入口时，把必要的原生差量和 Lua 合并到同一业务计划。
- 工程级局部修改用 `script.patch` 的 `edits:[{oldText,newText}]`；宿主按原始文件内容定位唯一锚点，事务记录原字节哈希。整份替换既有脚本仍需精确的 `expectedSourceHash`。本计划新建的空脚本可以直接提供 `sourceText`。
- 脚本编辑和右键 AI 事件使用当前草稿与 `hmi_code_propose`。保留候选和应用边界；事件候选只涉及目标处理体。
- 普通按钮点击使用事件 ID `click`。Lua 函数名使用 `onClick` 加控件 ID，例如 `onClicksample_button`。空脚本的回执提供 `lua.initialHandler` 时，用其中的事件参数和返回的函数名提交 `hmi_lua_apply`。已有自动回调、显式注册和 V2 调用沿用实际入口。复杂回调、页面生命周期和 GUI 线程查 [事件](lua-events.md) 与 [线程](lua-threading.md)。
- 跳页用本工程真实页面 ID。例如在已挂接的按钮处理函数内调用 `ui:executeAction("page.navigate", {target="details", navigationMode="replace"})`，保存返回和错误，结束当前流程；实际到达目标页另行确认。
- 表格可从 [追加十行示例](../../assets/examples/script-workflows/append_ten.lua) 入手；设备写入语义参照 [本地动作验证工程](../../assets/examples/lua-action-bridge/README.md)。
