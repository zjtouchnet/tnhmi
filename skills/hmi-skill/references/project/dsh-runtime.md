# TN HMI：编译工程、本机运行和看图

先区分入口：以下 `hmi_project_build` 与 `runtimeBuildId` 属于设计器连接模式。外部文件模式只有本轮另行发布 `hmi_build_project` 时才用它返回的 `buildId` 调用对应 `hmi_run_project`；不得混用两种构建标识。`hmi.py preview/verify --build` 仅证明导图/检查/编译，不等于已启动运行端。没有运行工具时报告未运行。

统一原生 DSH 窗口通过 HMI 插件操作当前设计器工程。先查本轮发布的能力；编译只走 `hmi_project_build` 的准备和执行流程，不启动另一套 AI，也不调用旧文件模式的编译入口。这里运行的是 `tn_app`。

按用户要求选择证据层级，不为普通文字修改自动运行整个工程。

在设计器的工程会话中，启动、恢复检查点、读状态、运行截图和停止工具可以直接调用。收到“跑一下看看”或“给我仿真截图”这样的实际运行请求时，使用 `hmi_run_project` 启动后取运行状态或窗口截图。静态布局检查使用 `hmi_ui_preview`。需要原生点击、输入或批量验收时，再用 `hmi_tool_scope` 切换到 `runtime`。启动失败时，按实际的构建或启动回执汇报结果。

用户要求“只操作当前实际运行中的本地仿真，不修改工程”时，先查询本会话现有的 `runId`，再对该运行实例执行用户明确要求的点击或输入。保留工程源文件。用户只要求观察状态或明确禁止交互时，只读回实际状态。同轮允许点击一个按钮并排除另一个按钮时，按用户明确给出的页面 ID 和唯一按钮标题定向点击。例如 `点击 qa_timer_idle 的“返回看板”一次，不要点击刷新`。先读实际页面和 CID，验收批次只含这一次点击及所需状态检查。

绑定 LCD 等数值控件时，运行端返回 `quality`（0 为无效，1 为不确定，2 为良好）。无有效采样时保留质量信息并省略 `value`。验证真实零值可同时断言 `quality: 2` 和 `value: 0`。纯监视页面可用预期的有效读数签收。交互页面需实际操作目标按钮或输入控件，并断言计数、文本或选项等发生预期变化。单查标题只证明标题存在。

构造操作/断言前先按[控件操作矩阵](../verification/runtime-operation-matrix.md)选目标类型；只用本轮schema与状态实际发布的字段，不把grid断言套到树/列表。已有成功步骤不为补齐例子重复派发。

| 需要 | 工具 | 证据边界 |
|---|---|---|
| 页面布局、配色、资源 | `hmi_ui_preview({"pageId":"home"})` | 设计器静态 PNG，不能证明脚本、按钮或 PLC |
| 编译当前会话工程 | `hmi_project_build` | 按实际 schema 准备并执行；取得独立 XDP、SHA 和 `runtimeBuildId`，未启动运行端 |
| 构建并启动当前工程 | `hmi_run_project({"operationId":"本次操作ID"})` | 当前已保存版本的独立构建和实际仿真状态 |
| 启动已核验的构建 | `hmi_run_project({"buildId":"实际返回的ID"})` | 独立 tn_app 可见仿真窗口和实际载入状态 |
| 恢复已停止的仿真 | `hmi_run_project({"buildId":"实际返回的ID","stateMode":"resume"})` | 新进程复用同一工程的有效检查点 |
| 查看实际画面 | `hmi_runtime_view({})` | 原生运行窗口 PNG + 页码、错误、PID、构建 SHA；模型应实际读图 |
| 真实按钮和导航 | `hmi_runtime_click` | 按当前 runId/pageId/widgetId 发送原生控件事件；页面切换必须经过真实导航按钮 |
| 虚构输入和掩码 | `hmi_runtime_input` | 原生输入事件；输入框实际 echoMode/字符长度和运行图，不读取或回显密码明文 |
| 选择、表格和拖动 | `hmi_runtime_operate` | 真实下拉弹出项、树节点、列表行、表格单元格/普通文字编辑、滑块/旋钮拖动；不直接设值 |
| 批量自动验收 | `hmi_runtime_verify` | 1–8 个有明确预期的 click/input/operate/check 步骤；失败或结果不确定立即停止 |
| 查看状态或结束 | `hmi_runtime_status({})` / `hmi_stop_project({})` | 仅本会话、插件自己启动的实例 |

分页模板列表使用 `hmi_runtime_operate` 的 `list-next-page` 和 `list-previous-page`，目标为 `ui_list` 或 `list_view` 的实际 CID。它们点击控件自带的箭头。用 `state.widgets[].listPage` 核对实际分页和箭头状态。页码从 1 开始，空列表为 0，`rowIndices` 是当页已实例化的零基行号。验证下一页可以同时断言 `expect.widgets:[{"widgetId":"ul1","listPage":{"pageNumber":2,"rowIndices":[3,4],"nextEnabled":false}}]`，其中 CID 和行号以当前工程为准。同样可用 `hmi_runtime_verify` 的 `operate` 步骤批验。箭头隐藏或禁用时，工具拒绝派发。先核对 `pagerVisible`、`nextEnabled` 或 `previousEnabled`。

面包屑 breadcrumb 使用 `operate/choose` 和 `nodeId` 直接点击控件上已启用的祖先项，目标 CID 为面包屑控件。先从 `breadcrumbItems` 取得实际可点项，再用 `value` 和 `visibleNodeIds` 核对点击后的路径。复杂路径可能截断观察项，`breadcrumbItemsTruncated:true` 时不要使用返回的部分项断言完整路径。

在 `hmi_runtime_verify` 中，每个 `choose` 步骤本身都必须带目标。树和面包屑使用该步骤的 `nodeId`，组合框和单选列表使用该步骤的零基 `index`。例如选中面包屑祖先 `line_a` 的步骤是 `{"action":"operate","pageId":"home","widgetId":"bc1","operation":"choose","nodeId":"line_a","expect":{"widgets":[{"widgetId":"bc1","value":"line_a","visibleNodeIds":["plant","line_a"]}]}}`。

如果实际点击触发的 Lua 回调抛错，`hmi_runtime_click` 返回 `action.outcome:"failed"` 和 `action.luaCallbackError`。其中含操作 ID、页面、控件、事件、回调名、可解析的行号和精简错误。`hmi_runtime_status` 的 `state.lastLuaCallbackError` 用相同操作 ID 关联最近一次点击。按回执只修改对应 Lua，保存后重新编译并用新运行实例复测。批量验收会在这个失败步骤停止，保留该诊断给模型。

点击回执只列出操作目标和 `expect.widgets` 选中的控件。需要读回被按钮更新的时间线、表格或其他控件内容时，把该控件的 `{"widgetId":"实际控件ID"}` 一并放入 `expect.widgets`，并检查回执里的实际状态。需要的明细未随回执返回时，在下一次操作前调用 `hmi_runtime_status` 读取。

先 `hmi_context` 确认当前工程。调用 `hmi_run_project` 时只传一个标识。用 `operationId` 构建并启动当前已保存工程，用 `buildId` 启动已有构建，其值要逐字复制自 `hmi_project_build` 回执的 `runtimeBuildId` 或运行回执的 `buildId`。核对原生 `sourceRevision`、构建 SHA 和实际 `runId`。

导航按当前构建对应的真实入口和动作目标安排，不能沿用旧会话“首页直达”的假设。已知目标时只查必要页面/按钮的现有配置；`control_not_allowed`先区分错误的所属pageId与尚未发布能力，不扩大权限或改工程来配合错误请求。页面已跳转但断言失败时先读状态，继续未派发步骤，不为了改绿重复点击。
运行工具启动完整工程入口页；同一会话再次查看正在运行的工程只读取原实例。
修改源码后停止原实例，通过当前原生编译流程取得新回执再运行。截图不会重新编译。

Windows 发布运行控制文件时可能短暂出现 EBUSY 共享锁。包装层仅在原有45秒启动期限内重读同一自有控制文件，
不重新启动进程、不重发按钮/输入；身份不匹配、坏JSON和权限错误仍立即失败。工具已经报错时先用
`hmi_runtime_status` 确认原实例是否存活、是否匹配当前工程，保留第一次错误；未知或存活状态不能直接再启动一份。

构建校验失败时优先处理返回的原生 `diagnostics` 中真实文件、行列和消息。
更新后的包装层保留最多8条、8 KiB诊断JSON并标记total/truncated，不额外重跑校验或返回私有构建计划。
若回执只有通用失败文本，调用一次已发布的 `hmi_project_check` 取得准确原因；
不要猜错源文件或反复原样构建。诊断/语法修正不是运行端功能通过的证明。

构建通过现有受控 MCP 的原生快照/校验链路，宿主绑定实际版本并保管授权；不向模型暴露
host token、任意写方法或提交参数。不直接调用旧 `--compile`：该命令会按进程名称结束
其它 `tn_app.exe`。插件不得以“需要编译”为由关闭用户工程、覆盖正式 XDP、修改安装目录
配置或借用其它进程的控制文件。

运行默认 `--simulation`，独立工作副本、配置、用户图库和状态。只看图时无需 interactive；
本轮要求交互验收时 `hmi_run_project({"buildId":"真实返回值","interactive":true})`，宿主按
不可变构建生成按钮、复选框、普通开关、图片位字写入控件及普通 edit 输入的允许范围。不是任意 Lua/宿主操作
接口，也不允许外部采集写入或部署。交互工具只按真实控件 ID 操作，然后读取新状态和画面；
静态设计图不能证明交互成功，不使用操作系统鼠标键盘。

普通 `switch`、`toggle_switch` 与图片 `set_bit`、`set_word`、`multi_state_switch` 按实际运行状态的 `canActivate` 点击。测试位写入时同时断言独立 `bit_lamp` 的好质量数值，测试档位时同时断言独立 `word_lamp` 的好质量数值，逐次核对完整循环和回到初值。指示灯只用于观察，已只读的开关只读状态。截图中按钮状态变化、图片加载或事件派发均不能单独证明点位已写入。

原生系统窗口的观察/关闭能力要另查本轮schema，主页面按钮支持不表示系统对话框也可操作。没有该通道时，不用打开模态历史/登录窗口来冒充内容查询通过，也不把主窗口PNG未显示另一个顶层窗口当作未打开。已派发后若出现`modalActive`或超时，先查状态、不重复点击；只停止本次自有实例，并检查实际退出码和clean checkpoint，异常退出不能笼统写成正常关闭或“只是强杀”。数据库查行、窗口打开和窗口内容操作分别计证据。

复杂工程使用配对运行器的 page-scoped 协议：按原生 `paths.pages` 递归发现磁盘 TUI，
不要求非必需的 `manifest.pages`；最多256页、每页至多256个控件、总计至多16384个控件、范围文件2MiB，观察只返回
当前页。超限明确拒绝，不删装饰控件凑数、不产生缺控件的部分范围。模型不要一次读取所有页。

### 常驻父页与可见标签子页

实际状态返回 `directTabProtocol:1` 时，`availablePages` 列出根页与可定位的直接标签子页。
只使用其中 `targetable:true` 的真实 `pageId`：`hmi_runtime_status({"pageId":"实际子页"})`
或 `hmi_runtime_view({"pageId":"实际子页"})` 仅改变观察目标，不切标签、不新建页面。
先通过父页真实按钮切换到需要的标签，再向子页的 `pageId/widgetId` 发送普通交互。
动作的 `pageId` 按控件实际所属页填写，不把当前观察子页套到所有按钮：父侧栏仍用父页，
子页表单才用子页。例如子页 `orders` 的 `ownerPageId` 为 `overview`，且导航按钮属于
`overview`，就以父页作为动作目标；不要点子页中保留但已隐藏的同名导航副本。
同页码存在多个实例、隐藏子页、嵌套子页不属于此定位能力；不能改作用域来绕过。

工具自动绑定刚观察到的 `pageToken`；手工传入时只能用当前状态的真实值。
页面销毁重建后即使 `pageInstanceId` 相同，旧 token 仍失效。动作后原子页消失不算成功：
跨页结果必须在 `expect.pageId` 明确写目标页，否则继续验证原动作页，不拿根页同名控件凑断言。
右侧“操作页面”选择与上述观察一致，截图仍为完整根窗口。旧运行器没有此能力时明确报告，
不要把根页状态当子页状态。声明只读或实际变成只读的输入框不能键入；需要取消只读时由工程的
真实授权操作完成，不用 QA 强设属性。原生明确返回本命令未派发时可以修正请求继续；
没有这一证明的超时/后置观察错误仍是结果不确定，不能重复操作。

## 运行数据的重新打开

默认 `stateMode:"fresh"` 从构建创建独立工作目录并采用工程初值。当前检查点保存本次运行的 XDP、事件库、已生成的历史库和三维布局库，以及 `data/rw_memory.dat` 中的本地保持区。脚本生成的自定义文件需独立核对。旧格式检查点会返回 `runtime_resume_storage_changed`，原数据保留。
需要核对配方/本地记录重开保持时，先 `hmi_stop_project` 并确认 `dataCheckpoint.available:true`，
然后用同一工程、未变源码的真实 buildId 调用 `hmi_run_project({"buildId":"实际ID","stateMode":"resume"})`。需要实际交互时再加 `interactive:true`。
若当前实例仍在运行，切换数据模式会返回 `runtime_state_mode_conflict`。先结束当前实例，再核对新回执的 `stateMode:"resume"`、新 `runId` 和旧数据的实际读回。
用户明确要求运行已有构建并保留工程文件时，使用已核验的 `buildId` 和无交互仿真。工程写入和对控件的运行操作仍受当前请求约束。

用户明确要求继续操作正在运行的本地交互仿真并保留工程文件时，沿用本会话实际运行的 `runId`，直接调用对应交互工具。先确认状态显示 `interactive:true`，再核对控件 CID 和当前页。只看画面或分析方案时使用状态或截图工具。原生只读权限会拦截交互执行。
插件重载后先重建相同源码取得新 buildId，再 resume。每次都是新进程，不复用磁盘中的 PID。
恢复校验工程路径、源码版本、配对运行器 SHA 和检查点各持久文件的哈希；拒绝时保留原数据，
SHM读标记/索引和零字节WAL属于可再生缓存，不作为已提交数据改动；主库、非空WAL和事务
日志仍须一致，路径与文件所有权仍逐项检查。不要删除/截断WAL来通过恢复检查。
不自动切成 fresh、不手改 receipt、不把源预置记录当运行记录。源码或运行器升级后的数据迁移
尚未由此支持。非正常退出、未完成/不确定操作不生成新恢复点。界面重新显示、实际 SQL 行、
原配方其它记录不变仍须分别核对；恢复点文件存在本身不是业务持久化证明。

`hmi_run_project` 和 `hmi_resume_project` 在拒绝恢复时返回 `errorCode` 和 `recovery`。当 `stage:"checkpoint"` 且 `launchDispatched:false` 时，恢复校验阶段已经结束。`runtime_checkpoint_missing` 表示尚无干净退出的检查点，`runtime_checkpoint_missing_file` 或 `runtime_checkpoint_changed` 要先恢复对应原文件。`runtime_resume_source_changed` 要核对检查点对应的保存版本，待授权的工程调整解决后再用匹配源码构建和恢复。用户决定从工程初值重新开始时才使用 `fresh`。

`hmi_runtime_operate` 只在 interactive 构建范围内使用：`choose` 用 combo/listbox 的0基
`index`，tree 用稳定 `nodeId`；`expand/collapse` 仍需当前可见节点；grid 的 `cell/edit-cell`
必须显式填写0基逻辑 `row/column`（不能只写期望选中行），后者还须提供实际可编辑的普通文字委托与虚构 `text`。目标须在真实
视口可见，不自动滚到隐藏目标，不把此能力推广到配方专用代理或系统对话框。
`drag` 的目标 `toX/toY` 是控件内0..1归一化坐标；slider 从真实滑块开始，knob 还需
`fromX/fromY`。不写属性、不直接调用回调。操作可能真实执行工程动作/Lua，只用于可信隔离工程。
断言可检查 `currentIndex/currentNodeId/currentRow/currentColumn/selectedCellText/value`，
拖动可用明确的 `valueMin/valueMax` 范围；不能把“事件发送”或当前行等同于业务保存成功。

### 树搜索与勾选的受限原生验收

仅当本轮工具schema确实枚举 `tree-search` / `toggle-check` 时使用；旧随包插件/运行器没有这组操作，不能仅凭本说明假定已发布。本轮新增操作先在隔离QA候选运行器验证，未据此替换正式程序。不搜索私有控制文件、增加任意输入目标或用Lua设置值冒充用户搜索/勾选。

- `operation:"tree-search", text:"关键词"` 向该树内可见的原生搜索框发送键盘事件；`text:""` 清空。需要显式text，最多64个非控制BMP字符，不能用input步骤将tree当成edit。
- `operation:"toggle-check", nodeId:"稳定ID"` 真实选中当前可见、启用且可勾选的节点，再发送Space切换一次。它不是幂等set-checked；结果不确定时不重放，也不为了重新断言再切一次。
- `treeSearchText` 为实际搜索文字，`visibleNodeIds` 为真实视口可见节点的原生顺序，不是源nodes数组；空数组可验证无匹配。`treeNodeCount` 用于确认过滤没有删除数据。
- `checkedNodeIds` 包括实际勾选的文件夹；Lua `getSelectedNodes(CSelectHelp)` 在勾选模式只返回叶节点，两者不能混用。完整集合仅在最多128节点且未截断时发布，不把缺字段当空集合。

批量步骤仍各自填写真实pageId/widgetId与expect。筛选、清空、叶勾选、文件夹勾选及读集合分开声明业务预期；后续增删改还须检查真实节点数、ID/名称、原勾选集合保持。只有按钮提示“成功”不能证明原生数据正确。

树不发布currentRow/currentColumn/currentIndex/rowCount/columnCount/selectedCellText。无匹配是visibleNodeIds为空，不是currentRow为0；误带这些字段时新版插件以unsupported_tree_expectation在整批任何动作前拒绝。原始模型服务输出中已经出现过这种多余字段，不能归咎于DSH事后改写。若旧包已派发且真实搜索结果正确、仅附加断言失败，保留原失败与实际观察，不为改绿重发相同查询；只继续未执行步骤，必要前置明确单列。

这些观察字段取决于控件。checkbox、radiobutton、switch、toggle_switch 发布 `checked` 时，选中态优先检查这个布尔字段，
不要给它填 `selectedCellText/currentRow` 等表格字段，更不能填 `"x"` 一类占位预期。
初次状态观察已经返回的字段和类型可作为协议依据，业务期望仍从需求及运算独立计算。
控件 props 中的数值类型不等于运行观察 `value` 的 JSON 类型：例如 container 的
动态主值可返回字符串 `"35"`，不能直接以数字 `35` 做严格相等断言。
普通开关的 `value` 在刷新与用户操作后还可能分别返回数字和字符串。检查一次点击时，先断言 `checked`，若有独立反馈控件，再用只读 `check` 和有限的 `waitMs` 观察它的实际数值与质量。脚本标签已更新时，设备绑定的 LCD 可能仍等待下一次采样。检查显示绑定时先排查[页面显式绑定覆盖](../devices/bindings-and-value-sources.md#判断运行时实际读取哪个来源)。
不要改工程值或放宽业务结果去迁就测试。若失败仅因字段不适用/序列化类型不符，
保留原失败并解释原因；先核对每步回执，纯 `check` 失败且后续未派发时才修正请求继续。
已经点击并得到业务结果的步骤不要为了重做断言再次点击；继续剩余未执行步骤，
只读证据不足的部分明确留为未验收。同一错误请求不得原样重发。

计数或状态看似重复变化时，先核对启动状态、动作回执的 `action.beforeSnapshot`
及动作后观察。beforeSnapshot是紧邻派发前已有状态读取的定向副本，不增加点击；
只含动作目标与同页声明观察的控件。若启动0、动作前6、动作后7，不能直接称本命令回调7次；
若动作前0、动作后7，再结合唯一commandId和事件记录定位重复派发。只有启动和结束两张图时
保留归因不确定性，不让AI用延时、去重、改期望或Lua计数修正掩盖问题。

## 修改后的最小自动验收

用户要求按钮行为、脚本、页面导航、输入/登录界面时，在已授权的可信隔离仿真范围内，
完成修改后默认运行一次受影响的小验收，不仅列出“未验证”。普通文字/配色修改仍按需要
做静态看图，不一律编译运行。先读本次运行的真实状态/控件 ID 和需求，声明预期结果，
优先一次 `hmi_runtime_verify` 合并相关步骤，而不是逐字段多轮对话：

```json
{"runId":"刚才启动返回的ID","steps":[
  {"action":"input","pageId":"home","widgetId":"password","text":"demo1234","expect":{"widgets":[{"widgetId":"password","echoMode":2,"textLength":8}]}},
  {"action":"click","pageId":"home","widgetId":"login","expect":{"widgets":[{"widgetId":"status","text":"演示登录反馈"}]}},
  {"action":"click","pageId":"home","widgetId":"to_details","expect":{"pageId":"details"}},
  {"action":"click","pageId":"details","widgetId":"back","expect":{"pageId":"home"}}
]}
```

这是调用形式，不是默认工程答案；替换为当前真实 ID 和用户要求的预期。
断言控件 ID 取本页源/当前原生状态，不能凭语义另造名称；某控件没有出现在观察中，
不等于它是被省略的复合控件。`valueOmitted`只解释该条回执自身的`widgetId`，不能挪用到缺失 ID。
带时间戳/序号的导出文件名不预先猜定；按命名契约和实际回执定位文件，再独立核对数据。
猜错名称造成的原断言仍记失败，不为得到绿色结果重复导出或放宽已声明的业务预期。
每个 `click/input/operate` 步骤自身都必须有 `pageId/widgetId`；`expect.widgets` 只描述
操作后的观察对象，不代替操作目标。`pageId` 是动作控件所属的可定位页，不是导航目的地；导航目标写在
`expect.pageId`。输入步骤不要附带 choose/nodeId/拖动坐标等无关参数。
如果运行状态中的编辑框发布了 `numericSoftKeyboard`，批量验收的 `input` 步骤传入合法数字文本即可提交该值，`expect.widgets` 中应核对绑定值的实际变化。单独用 `hmi_runtime_input` 时仍显式传 `commit:true` 和 `replace:true`。配方输入框提交数字只更新当前编辑值，保存记录还需单独点配方保存按钮。
参数或范围错误先核对实际请求、发布的工具 schema 和 `hmi_runtime_status`；缺少目标字段
不是授权不足。不要搜索用户目录、安装源码、私有 scope/token/control 文件，也不修改它们
来绕过检查。请求修正后只继续未执行的步骤，已经执行的联锁/导航不无故重放。
新版插件会在整批派发前拒绝缺少单元格坐标或非法 `edit-cell` 文本；原生保护仍检查真实
行列、可见性与页面身份。旧包可能在前几步已执行后才返回 `incomplete/invalid_grid_cell`；
先看每步回执及实际请求，不把这类漏参误判为数据损坏，也不重放已完成步骤。

检查返回的
`verification.outcome` 和每步实际观察值，`ok=true`/事件已发送不等于业务通过。预期失败后
不能改成实际值“凑通过”，也不自动重复不确定的点击；保留失败证据后先定位原因。
`check`只观察，不会选中行或切页，也不继承上一步的观察页；未写`expect.pageId`时默认根页，
检查子页须显式指定它。重填表格后不假定已有选中项，先执行真实`operate/cell`再验证；
不能拿“期待已选中”的check替代尚未做的选择。
PID、周期脚本和异步采集反馈可在操作后追加独立的 `check`，在该步骤顶层设置 `waitMs`（1–5000 毫秒）。
例如周期 500 毫秒时，用 `{"action":"check","waitMs":2000,"expect":{"pageId":"home","widgets":[{"widgetId":"lc3","value":39,"quality":2}]}}`。
工具先检查一帧，再有界轮询同一运行实例。匹配即返回，超时保留最后观测并判失败；回执 `samples` 为观测次数。
未预期的页面错误或运行异常立即判失败。只在 `check` 使用 `waitMs`，前面的输入、点击和手势各派发一次。
工具回执/序列化错误不等于操作未执行：不得再次派发同一输入/点击来重试，应先只读状态。
原生操作结果不确定时，本实例会阻止继续写控件，必要时结束该自有实例再重新验证。

正常验收默认还要求 `runtimeException:false` 且 `pageError:""`，不能只因页码/标签相同就接受
初始化或回调异常。明确测试原生错误分支时，可以在 `expect` 中写准确的 `pageError` 和
`runtimeException`；这是事先声明的负向预期，不是在失败后照抄异常凑通过。工程报警状态位、
业务拒绝提示与 Lua/宿主运行异常是不同对象，仍须分别检查。关闭脚本拒绝离开时，从 `hmi_runtime_status` 取得当前页面的 `closeScriptRejections`，再在 `expect.closeScriptRejections` 写入下一次预期计数。该字段记录本页面实例的关闭拒绝，计数不随周期回调更新 `pageError` 而消失。

这两个状态字段是必要检查，不是所有周期脚本均健康的充分证明。已观察到子页`user_timer`持续报Lua格式化错误时，状态仍为`runtimeException:false/pageError:""`且回读标签停在占位值。此类显示/回调异常先有界读取**本run**的`runtime.log`尾部，按`ui/phase/行号`定位配对Lua，不因空状态便判断服务正常或先扫描驱动/数据库。日志位于本次回执`state.projectPath`所指隔离XDP的同目录；使用真实回执路径，不猜其它实例的日志，也不清空日志消除错误。修后只复测受影响回调及其运行日志，不把静态check/编译代替实际执行。

整组结论以`verification.outcome`为准。`lastDispatchedAction`（旧输出中的`action`）只是一项
原生操作回执；复制点击成功后，后续check仍可能失败，不能报“整组全部通过”。特别是配方服务
Selection与grid候选行不同：未真实选中过行时，不能凭Selection=0就断言selectedCellText为首行。
若预期本身错误，保留原失败并说明依据；不要重放复制/创建去凑新的绿色结果，数据保存可另用
实际记录/只读SQL独立核对，但它不会把该次失败的自动验收改成通过。

批量验收的文本结果只列声明的动作/断言控件（`observationScope:declared-step-targets`），
保留实际总控件数、逐步回执和失败信息，不反复塞入装饰标签、完整树或表格数据。
这不是运行范围被删减；确需其它控件信息时调用 `hmi_runtime_status`，画面仍为真实完整截图。
新版插件的单次click/input/operate也使用`declared-action-targets`摘要，原生事件回执、父子页身份和完整PNG保留；
需要其它控件用status，不把未声明控件未出现在摘要中当作被删除。

密码只输入虚构测试值。Qt `echoMode=2` 是 Password；还应核对实际字符长度和运行图的
掩码显示。普通输入的观察结果也可能显示`text:"<masked>"`；不能仅据这个占位符判断密码模式或修改echoMode。
按实际`echoMode/textLength/textSha256/acceptableInput/validatorClass`和运行图核对已知测试输入。
已发布`expect.widgets[].textSha256`的新版插件支持64位小写十六进制SHA-256断言；应在输入前从已知合成文本计算预期，
而不是失败后抄观察摘要来凑通过。旧插件只有观察字段而未发布该断言键时，不传未知字段，另作只读独立核对。
已经派发的掩码明文断言仍按原failed保留。带执行前检查的插件会以`masked_text_expectation`拒绝尚未派发的错误请求；普通非敏感输入的提示摘要从请求中声明的期望文本计算，不取自实际观察，密码不提供摘要提示。仅在回执明确证明未派发时，修正检查再提交该操作；已送达或不确定的操作不能因此重放。诊断提示不改原预期/结果，也不代表Password模式。
表格选行用`operate/cell`及真实逻辑row/column，不用普通click或choose。新版插件预检发现把已登记的手势控件当按钮时，会以`native_gesture_required`在整组执行前拒绝；已派发的历史批次不改判。`runtime_item_not_visible`表示目标项未处于可见可选区域，`runtime_gesture_not_supported`表示操作与控件类型不符，两者不等于页面身份失效；先核对视口/布局或手势参数，不修改私有scope、页面token或强写属性绕过。
断言字段还须由该控件的实际状态提供：`textLength`不是通用标签字段，普通QLabel用准确的`text/value`；不能对没有该字段的标签猜长度。输入框明文已掩码时则不能改用明文`text`，应按上面的已知合成输入摘要核对。字段缺失导致check失败不等于按钮、读取或PID计算失败，保留失败后只修检查，不重复已经送达的操作。
数值框的`QDoubleValidator`会拒绝字母，不能预期abc必能写入后进入Lua错误分支；保留原值是合法拒绝。
需要测试业务范围检查时用控件允许但超出业务范围的数值，不为测试关闭校验器、改成普通文本或读取用户明文。
演示登录反馈只证明按钮/脚本反馈，不证明真实账号认证；没有后端账号体系、
设备写入或现场条件的部分仍须明确未验证。接口未发布的控件手势、任意系统模态窗口等不能
用直接设置属性或执行函数来假装操作成功。观察接口每实例最多 32 次截图，无后台轮询；
到达上限先结束本次运行，按需要开启新验证，不扩大案例回归。

仿真不是脚本安全沙箱：工程初始化脚本仍是真实执行，可能访问文件/网络等宿主能力。
只在用户要求运行的可信工程中使用；不自动运行来源不明或生产用途工程。测试新链路使用
独立无外联工程，不擅自改业务参数来“过测”。含敏感内容的页面不得未经授权截图。

启动失败先报告实际错误；不换成静态图假装运行成功，不按名称 kill，不重复派发。
受信任的设计器隔离仿真将本地 ICE 数据库服务绑定到 `127.0.0.1` 的系统分配端口，以避开正式运行通常使用的 9001。工程内本地数据库仍可按原接口使用。
若启动返回 `runtime_in_use`，原生单实例规则仍在起作用。构建可继续，仿真需等当前实例关闭或切换到可用的运行主机。
当前运行器/协议缺失、空工程无可观察控件时明确能力缺口。构建成功、窗口可见、模型读图、
按钮交互和真机/PLC 分开报告。只验证新增或受影响内容，不重复旧案例。

## 整工程分批交付与验收

- 大型工程复用设计器自动建立的 DSH 目标。空工程在默认 `core` 调用一次 `hmi_project_create`，用创建回执的 `initialPage.pageId` 开始保存总览、点位、其它页面和脚本。用户要求仅预览时才传 `prepareOnly:true`。按当前阶段用 `core`、`ui` 或 `runtime`，需要其它接口时再切范围。仅排查跨范围的工具可见性时使用 `all`。每轮完成一张页面或一个业务模块，保存后继续用原回执。先保存 Lua，再启用对应定时器或生命周期回调。全部交付项保存且所需验证通过后结束目标。

- 运行点击回执有 `luaCallbackError` 时，按回执的页面、控件、回调和行号定位脚本，经 `hmi_lua_apply` 保存修复，再重新编译运行。状态的 `lastLuaCallbackError` 用命令 ID 关联最近一次已派发点击。[运行验证](dsh-runtime.md)

- 新建项目内 CSV 采样、趋势或导出流程时，调用一次 `hmi_history_csv_install`。直接用回执给出的 `hmiCsvAppend`、`hmiHistoryQuery`、`hmiHistoryPlot`、`hmiCsvExport` 和同一份历史文件。原生趋势先建 `chart` / `historical-line-chart`，再用实际控件 ID 调 `hmiHistoryPlot`。共享文件混有报警事件时，趋势、报表同时筛选采样类型。查询和定时器共用该函数，暂停时跳过定时刷新。导出使用当前筛选返回的记录。[公共模板](../logic/functions.md)

- 大工程先完成总览的布局、绑定、脚本和导航。在 `hmi_change_apply` 填 `completedPageIds`，或在 `hmi_lua_apply` 同时指定 `pageId` 和 `completePage: true`，回执中的 `savedPageIds` 表示可以开始本机验收。对已完成所需行为验证的页面，在 `hmi_runtime_verify` 的 `acceptPageIds` 指定页面，批次须核对实际控件状态或业务值。以 `acceptedPageIds` 确认该版本已受保护。

- 目标中断后从原目标的保存回执继续。保留 `acceptedPages`，复用 `savedPagesPendingAcceptance` 并验证原有控件，按运行回执修复失败项。待确认操作先用原 `operationId` 查询。标记 `requiresSourceReadback` 的操作已确认提交，须定向回读原目标再使用其 ID 或验证业务。

完整工程先分批保存页面、点位、脚本和导航，再用 `hmi_run_project(operationId, interactive=true)` 一次完成构建和本机启动。独立模拟点位按寄存器宽度留出地址，LW 的 REAL32、INT32、UINT32 各占两个字。用 `hmi_runtime_verify` 合并连续步骤，中间批次传 `capture:false`，最后截实际曲线或导出结果。需要清空运行数据时关闭当前实例，复用同一个 `buildId` 启动 `fresh`。修改源码后才重新构建。验收报告依据实际查询数据、页面状态和导出文件。
