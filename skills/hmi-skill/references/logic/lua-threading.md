# Lua 线程、阻塞与页面寿命

按钮回调、页面生命周期和普通控件操作在 GUI 上下文执行。不能放无限循环、长 sleep、无超时网络请求或数千次同步设备读取。定时器是周期触发，不会自动将脚本变成后台线程；提高频率不能修复阻塞。

## 当前真实后台契约

`ui:run(luaScript,finishLuaScript="",threadCode="")` 从 GUI 发起，返回任务 key 字符串；空串表示未成功接受（无宿主、空脚本、重复编号、任务上限等）。每页最多 16 个、全局最多 64 个任务。`ui:isThreadRunning(threadCode)` 查询是否已有任务；业务上用稳定编号防重复发起，不以大量随机 ID 绕开限额。

工作片段在 QThread 中执行，但使用页面 Lua VM 的独立 lua_newthread 栈、共享全局表，**不是独立隔离的 Lua 虚拟机**。不要在工作片段和 GUI 同时修改全局容器/控件；任务需要的输入在发起时变成受控数据，纯计算使用 local 变量。运行器不会重复执行整份页面初始化脚本。

`finishLuaScript` 回到 GUI 线程，只在任务成功、未取消、页面仍开着时执行；它不是失败必达的 finally。失败写宿主 lastError，不能只靠 finish 关闭永远不会消失的“正在处理”状态。`ui:threadChangeValue(script)` 将 UI 脚本排到 GUI；不是从工作线程直接 `ui:set/getGrid`。不要把用户文本直接拼成可执行 Lua，字符串必须安全引用。

## allThreadStop 不是停止命令

`ui:allThreadStop()` 返回 bool：当前任务是否取消/页面是否已关闭。它是**查询**，不会主动取消任务。旧帮助场景把它写进 cancel_refresh 当“停止”，该示例不能作为当前语义依据。有限循环可周期检查此值提前 return，但不要假定一次调用已经停了所有线程。运行器关闭页面时使用内部 cancelRuntimeLuaTasks 标记取消，脚本指令钩子也检查取消；阻塞在原生 I/O 的调用仍受其自身超时限制。

## 实际选型

- 小规模纯计算、文本转换、一次本地值读取：留在短回调，见 [练习工程](../../assets/examples/script-workflows/README.md)。
- 周期显示：使用 [页面定时生命周期](../pages/lifecycle.md)，每次只做有界工作。
- 确需后台：阅读 [线程 API 场景](../../catalogs/lua/scenarios_v2/background.md) 的签名，但以本页纠正后的取消/共享 VM/失败回调语义为准；先对单任务、失败、关页做原生验证。
- 硬件写入重试：`tn_stable_write` 是同步有界重试；绝不把它当事务、安全联锁或后台服务。

当前练习不启动后台线程，避免将示例的纯计算包装成并发架构。无需程序即可生成线程配置和脚本，但仅 Lua 语法/模拟测试不能证明 UI 线程、关页、取消和真实 I/O 安全。

源码依据：`runtime_lua_util.cpp::CUILuaUtil::run/allThreadStop/isThreadRunning/threadChangeValue`、`startRuntimeLuaTaskOnUiThread/finishRuntimeLuaTaskOnUiThread/cancelRuntimeLuaTasks`；`runtime_lua_engine.cpp::createWorkerState/prepareWorkerScript/executeWorkerScript`。
