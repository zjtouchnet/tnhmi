# 页面生命周期与同名 Lua

## 两处脚本各有用途

`home.lua` 是 home 页的脚本文档，可放页面函数；`.tui` 根 `lifecycle` 为明确的页面初始化、关闭和周期脚本入口。仅在 `.lua` 定义函数不会自动成为生命周期处理器。可以让生命周期片段调用已定义函数，但函数名、参数和初始化顺序必须匹配。

```json
{
  "lifecycle": {
    "enable_init_script": false,
    "enable_end_script": false,
    "enable_user_timer": false,
    "user_timer_interval_ms": 1000,
    "initScriptBase64": "",
    "closeScriptBase64": "",
    "userTimerScriptBase64": ""
  }
}
```

这是 `.tui` 的局部结构示例：启用位和 Base64 字段都属于根对象的 `lifecycle`，不能直接铺在页面根层。修正误存层级时仅迁移已确认的字段并删除错误根字段，保留已有 lifecycle 的其它内容及所有控件；回读应同时确认正确嵌套和错误字段已移除。

三个脚本文本以 UTF-8 字节编码为标准 Base64 后写入对应字段。关闭字段叫 `closeScriptBase64`，不是 `endScriptBase64`；启用字段却叫 `enable_end_script`，须保留这一实际协议。

**不要凭模型记忆手写 Base64。** 优先用 [page_builder](page-builder.md) 的 `lifecycleScripts` 纯文本入参自动编码；直接编辑时也必须调用真实编码函数，并将保存后的字段解码逐字比较。`update_status_tick()` 与 `update_status_ticd()` 都是合法文本/Base64，只有前者在配对 Lua 定义时才可调用。原生编译成功不保证生命周期函数存在；初始化、周期和关闭入口都需分别核对精确名称。

`lifecycleScripts` 是辅助工具 spec **根级**输入，与 `page` 并列，如 `{"page":{"lifecycle":{"enable_init_script":true}},"lifecycleScripts":{"init":"initialize_home()"}}`。不能写入 `page.lifecycleScripts`，也不能保存为原生 `.tui` 的根字段。修改时省略的未知原生字段会保留；若旧文件已经误存这个辅助字段，仅补正确编码不会自动删除旧错字段，需明确清理该已确认错误字段，保留其他内容。

初始化与关闭脚本只有启用且内容非空才执行。周期脚本同样需要启用且内容非空；间隔范围为 100～86400000 毫秒，默认 1000。周期回调存在重入保护，前一轮未完成时不能依靠它并行启动另一轮工作。

## 拒绝关闭不是隐藏页面

原生关闭入口是 `enable_end_script:true` 配合 `closeScriptBase64`。片段可以写 `return can_close_page()`，对应函数必须在本页Lua中真实定义；不要漏掉 `return`，否则函数虽执行，结果未必传回关闭判断。通过 `page_builder` 时用根级 `lifecycleScripts.close` 提供该纯文本，工具负责编码。

当前运行端把关闭返回值规范化后，精确的 `false` 或 `0` 表示拒绝，错误为 `close_rejected_by_end_script`；拒绝时不应销毁子页或重建其草稿。返回其它内容不能自动当作同等拒绝；也不要用 `ui:setVisible`、切换tab或标签文字“已阻止”模拟关闭结果。测试关闭保护时，在运行状态中读取页面 `pageToken` 和 `closeScriptRejections`。操作后断言旧实例仍在、拒绝次数比操作前多 1。如果还有页面周期脚本，另查实际周期次数继续增长。真正重开后，新页面的拒绝次数从 0 开始。

在已有owner的tab子页中，公开 `ui:executeAction("page.back")` 会尝试关闭这个子页，不是保证返回工程上一张主页面；它同步返回boolean，关闭失败时保留宿主诊断。需要稍后展示结果时先缓存boolean，再由另一操作读取实际页面状态；不要靠紧接着一个成功的UI调用把失败诊断清掉。无owner的根页返回路径另受运行内核导航影响，不能从子页结果外推。

拒绝分支应分别核对返回值、关闭片段实际调用、同一子页仍存在、原草稿和后续输入。该子页page.back的 `false` 和 `0` 拒绝路径已有隔离运行器的真实按钮、草稿及后续键盘证据；不代表普通桌面或全部历史安装版。真正允许关闭、重复打开、嵌套子页、定时器和资源释放是另外的验收项，不能由拒绝关闭推定。

普通tab子页返回`true`允许关闭、旧页面/按钮销毁、父页继续操作并经真实tab动作重开，也已有单独隔离证据；没有据此证明所有后台任务、嵌套传播或资源服务都被释放。重开后的页面局部变量和草稿会按源码重新初始化。具体父页打开动作见[页面容器](property-page-containers.md#真正关闭后重新打开)，不要把拒绝关闭、隐藏、切换和销毁混为同一种操作。

## 隐藏子页与周期回调

页面生命周期的 `enable_user_timer/userTimerScriptBase64` 不是地址驱动的 `props.timer` 控件，也不是工程 `settings.globalTimers`；后两者见[定时器](../logic/timers.md)。当前page-host只按生命周期已启动/未停止、页面对象存在、周期入口已启用且非空决定是否运行，不以页面可见性暂停回调。

因此，`lazyLoadPages:false,singleActivePage:false` 的tab保留子页在切到其它标签后仍可执行本页userTimer；隐藏不是关闭，也不要为了“保持运行”再复制一个父页定时器。若业务需要隐藏时暂停，应另行设计明确的业务状态判断，不能假定切页自动停计时。`singleActivePage:true` 切走时会销毁非当前子页；返回时重建，页面局部Lua状态和周期器重新初始化，不能承担跨页持久业务状态。

上述预加载保留模式及单活动页模式已有独立隔离运行证据，包括真实切页、回调计数、旧对象保留/销毁和返回后的初值；修改周期/回调增量也另验。它们不证明所有惰性/嵌套/关闭拦截组合、定时精度或普通桌面版本均已通过。观察隐藏期间进度时，按钮只读取实际计数，不在采样按钮或返回事件里补算经过时间。

## 内部 MCP 配置

先用 `hmi_capability_query(operation="page.configure")` 确认安装版发布了 `properties.lifecycle`。没有发布时报告能力缺口，不传原生 Base64 或绕过 MCP 改文件。读取现值用 `hmi_workspace_inspect` 的精确 `pageIds` 和 `includeLifecycle:true`；保留其页面 hash、生命周期 hash 和本轮 revision。

MCP 使用完整原子的普通 UTF-8 文本配置，字段名与文件格式不同：

```json
{"kind":"page.configure","pageId":"home","properties":{"lifecycle":{"enableInitScript":true,"enableEndScript":true,"enableUserTimer":true,"userTimerIntervalMs":1000,"initScript":"initialize_home()","endScript":"close_home()","userTimerScript":"update_home_tick()"}}}
```

这三个示例函数必须已在同页配对 Lua 中定义；要增补函数，先用 `hmi_script_read` 取得本页完整源码与原字节 hash，再显式 `script.patch`。服务负责原生 Base64 编码，不把 `initScriptBase64` 等文件字段作为 MCP 输入。三个启用位、间隔和三段文本都必须提供；启用的片段不能留空。Lua 语法、公开 API 和危险调用按脚本规则校验，未来设备写入仍需宿主批准，模型不能自行批准。

准备不执行脚本，提交仅保存明确目标页；`page.configure` 不顺带修改 `.lua`。回读解码文本后还要验证真实 runtime 的 init、多个 tick、close 与导航重入。页面关闭会停该 page-host 的周期器；需要跨页持续的业务状态应由真实 LOCAL 点或已有持久机制保存，不能假设页面 Lua 全局变量跨页/进程存活。

## 离线编辑流程

1. 阅读整份同名 Lua 和现有 lifecycle，不覆盖其他功能函数。
2. 新增有明确职责的函数，调用包内真实公开 Lua API。
3. 在适合的生命周期片段调用函数，编码后写 `.tui`。
4. 仅开启需要的入口；保存编码后的脚本还要解码回验内容一致。
5. 有设计器时执行 Lua 语法检查、页面重载和运行生命周期检查。

新文件统一 UTF-8；已有脚本先判断编码并保留有效内容。不要因为一次读写把 GBK 老脚本无意替换为乱码。不能把 JS/React 生命周期名称 `useEffect/onMounted` 写入 Lua 或 JSON 来期待运行器识别。

初始化适合配置初值和刷新界面；周期脚本适合有界的短任务。PLC 周期采集优先使用设备和绑定机制；不要用紧密 Lua 循环、sleep 或无界网络请求占据页面线程。关闭脚本可能有业务返回值，不把它等同于无需检查结果的清理函数。

## 验证边界

`hmi.py check` 的深检核对三个 Base64 字段的标准编码和解码后 UTF-8，不运行 Lua，也不证明调用的函数存在或语法正确；即使停用的脚本字段也应保留有效编码。函数名/API 契约另行核对，实际语法、对象、设备、数据库、页面切换和关闭结果需由设计器/运行器验证。不要用“编码通过”代表回调已执行，也不要用“脚本语法通过”代表读写成功。

## 源码依据

- `src/document/PageDocument.h`：`PageLifecycleConfig`。
- `src/document/ProjectStorage.cpp`：`pageLifecycleConfigToJson`、`loadPageLifecycleConfig`、`decodeLifecycleScriptBase64`。
- `src/document/SourceProjectStorage.cpp`：同名 `.lua` 及 `SourceProjectValidator::validateLuaSource`。
- `tn_ai_app/src/database/project_db.cpp`：生命周期 JSON 解码。
- `tn_ai_app/src/runtime/runtime_page_host.cpp`：`executeInitLifecycleScript`、`executeEndLifecycleScript`、`executeUserTimerScript`、`refreshUserLifecycleTimerState`。
