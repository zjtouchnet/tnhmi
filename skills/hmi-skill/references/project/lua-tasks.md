# Lua 优先：任务模板、工程摘要与跨文件修改

入口为 `scripts/hmi_tasks.py`；任务语义在 `scripts/lua/task_core.lua` 和
`task_templates.lua`，Python 只负责 UTF-8/JSON、路径、hash 和文件提交。
随包 `../tools/hmi_skill_lua.exe` 是复用现有 Lua 5.1 的静态命令行宿主，执行后退出，
不加载 Qt、不启动设计器、不另装 Lua 或 DLL。DSH 已带 Python；不要求用户另装。
源码目录使用时，可在子命令前传 `--lua <宿主绝对路径>`，或设置 `TN_HMI_LUA_PATH`。

## 选择最短任务路径

| 本轮任务 | 路径 |
|---|---|
| 只改已知同页控件属性 | 继续用 `page_builder.py inspect/update`，无需先做工程摘要 |
| 多页、脚本和设备共同修改 | 选定页面的 `summary` → 按需读取目标旧值 → 一份 `plan` → 一次 `apply` |
| 设备结构、批量点位、控件读写绑定 | [设备联动流程](../devices/device-point-binding-workflow.md)：`device-inspect → device-plan → device-apply`；专用 Lua 负责 ID/地址/引用，不拆成标量 set |
| 新增按钮行为 | 先按[按钮与脚本分工](../logic/script-and-button-workflow.md)直接配置原生功能；确需Lua且已有模板适用时才取template，合并现有入口 |
| 文件保存或撤销中断 | 用 `hmi.py recover` 检查实际输出回执对应的记录，按[中断处理步骤](external-file-mode.md#保存或撤销中断)核对后再决定是否修复 |
| 普通批次或运行结果不完整 | `hmi_tasks.py recovery` 整理已有回执，重读当前状态，只继续未执行部分 |

摘要不是全工程扫描，也不是设计器语义校验；任务输入/计划均不是新工程格式。
普通静态文字、导航和原生actions能表达的行为不增添Lua；持续采集用绑定，设备/点位仍用原生配置，不能生成Lua协议客户端替代。Lua模板是可选的代码起点，不是按钮编写的前置工具；AI可以直接增量编辑实际`.lua`。

## 工程摘要：小范围、可追溯

```text
python scripts/hmi_tasks.py summary --project <工程根或唯一.tnp> --pages home details --devices --limit-controls 40
```

省略 `--pages` 仅选首页；嵌套页面可传工程相对 `.tui` 路径。最多20页，单页返回1–100个控件；
所选源文件合计最多8 MiB。配对 Lua 自动带入；`--devices` 才读取指定设备目录直属 JSON。
输出源文件 SHA-256、页面几何、控件 ID/类型/属性键、有限显示文本、绑定地址、生命周期开关、
所选页面之间的 tab 父宿主及 Lua 具名函数候选。截断有标记；父宿主关系仍扫描所选页全部控件。
设备只返回身份、启停、驱动/接口和点数等摘要，不输出连接凭据或输入框初始值。
回调名是词法候选，不证明已绑定或实际执行；未选页面、动态绑定及运行状态仍未知。

只在需要的文件/字段缺失时读取对应目标片段。摘要未列某属性不代表它不存在；不要据摘要重建旧文件。
`authoring_context.py` 解决“契约怎么写”，本命令解决“当前选定工程有什么”，不要来回重复查询。

## Lua 任务模板：生成代码，不代替运行验收

```text
python scripts/hmi_tasks.py template --name write-number
python scripts/hmi_tasks.py template --name write-number --params <参数.json>
```

不传参数时返回必填项；传参数返回配对页面 Lua 代码、入口函数及需合并的生命周期调用。

| 名称 | 参数与行为 |
|---|---|
| `write-number` | buttonId/inputId/feedbackId/deviceId/segment/address/dataType/integer/language；可选 min/max/tolerance。校验参数、写一次、回读同一地址。只能确认参数读回一致。 |
| `command-feedback` | 设备操作用[命令与独立反馈](#命令与独立反馈)。按已登记点 ID 写一次，页面定时器检查另一个反馈点，区分未下发、等待、失败、超时和迟到。 |
| `navigate-page` | buttonId/targetPageId/feedbackId/language；原生 replace 导航，返回接受不代表页面已抵达 |
| `refresh-number` | functionName/labelId/deviceId/segment/address/dataType；可选 precision(0–9)/unit；失败显示 `--`，不把错误变成0 |
| `cycle-picture-state` | buttonId/pictureId/feedbackId/values/language；values为完整preset的真实状态值字符串列表（2–32条），用现有ui:get/ui:set切换并读回，不改图片配置 |
| `refresh-picture-value` | functionName/pictureId/pointId；可选 buttonId、factor、offset、min、max。读取单个已登记点并刷新已声明 `value` 的 SVG。 |
| `refresh-picture-table` | functionName/pictureId/columns/rows；可选 buttonId。对于分类加数值系列的图库模板，生成 `CSelectHelp` 并调用 `ui:setHelpValue`。 |
| `query-grid` | functionName/gridId/fetchFunction/keyFields；可选 pageSize、onStateFunction、renderFunction。用工程传入的查询适配器管理分页和选中行键。见[查询表格框架](../logic/query-grid.md)。 |

表格模板的 `columns` 按真实模板写 `label` 和 1–13 个数值列，每行提供 `label` 以及等宽的 `values` 或按列排列的 `pointIds`。例如：

```json
{"functionName":"refresh_pressure_chart","pictureId":"实际图表CID","columns":["label","实测","设定"],"rows":[{"label":"起始","values":[2,4]},{"label":"当前","pointIds":["实际实测点ID","实际设定点ID"]}]}
```

两个图片模板会返回所需的 `requiredNativeApis`，接入前按实际装机查询。传入 `buttonId` 时会生成准确的 `buttonCallback`。已有事件用入口函数合入原事件，按需选择初始化、按钮或业务定时器。使用表格模板时读取失败会返回错误并保留原图。其他表结构按[原生图种规则](../logic/svg-json-value.md)编写脚本。

ID、地址和 dataType 均用真实字符串；`integer` 必须按点位类型显式给布尔值。
`language` 取 `hmi_project_context.replyLanguage`，支持 zh/en 反馈；其它语言显式给已翻译的 `messages`：
write-number 使用 invalid/writeFailed/readFailed/success，navigate-page 使用 navigationFailed。
cycle-picture-state 使用 stateUnknown/stateFailed/stateConfirmed。完整状态列表中不存在的当前值、重复状态、单态或图片文件名会被拒绝，
不补造/截短状态组，不推断PLC含义；大于模板上限的实际组需专用脚本，不能为适配模板删除状态。
模板只做 Lua 语法检查，调用的是实际 `ui:` 实例接口；读值为字符串，写值为 bool，紧接着取得 `ui:luaError()`。
模板最后参数 `length=1` 表示单元素读取/写入，不普遍解释为字节/寄存器数。
大于 Lua 数字精度的完整标识/64位整数不要套 numeric 模板，沿用准确字符串和专用类型接口。

### 命令与独立反馈

用户要求发命令后确认动作，先用 `hmi.py refs <工程> --point <点位ID>` 分别查两点。确认命令可写、反馈可读，核对设备、段、地址、类型、长度和位范围，排除同一地址的别名。缺独立反馈时只报告命令提交或参数回读，集中确认缺失项。不要从按钮状态、同地址回显或写入返回值推断设备已动作。

```text
python scripts/hmi_tasks.py template --name command-feedback
python scripts/hmi_tasks.py template --name command-feedback --params <参数.json>
```

| 参数 | 取值依据 |
|---|---|
| `buttonId`、`statusId` | 同一页面的命令按钮及独立状态文本控件。状态文本显示本次请求结果，当前设备状态另绑反馈点。 |
| `commandPointId`、`feedbackPointId` | 两个不同的工程登记 ID。生成器无法验证不同 ID 是否使用了相同物理地址，须提前核实。 |
| `commandValue`、`expectedValue` | 已核实的命令写入字符串、独立反馈目标字符串。按原始读值精确匹配，不能猜测 0、1 或布尔值的含义。 |
| `failureValue` | 可选。仅在设备明确提供独立失败码时填写。普通非目标值继续等待。 |
| `timeoutMs` | 根据实际节拍、采样周期和设备约定指定正整数毫秒。缺失时先确认。 |
| `language`、`messages` | 内置 zh、en。其他语言提供 unavailable、already、writeFailed、waiting、readFailed、timeout、confirmed、late、clock 文案，有失败码时另给 failed。 |

把生成的 Lua 合入配对页面。按钮使用返回的 `buttonCallback`，避免现有动作或其他脚本二次写入。把 `lifecycleCalls.userTimer` 合入[页面生命周期](../pages/lifecycle.md)，启用页面定时器，轮询间隔小于超时且与采样节拍匹配。不要把轮询调用放到点击函数里循环执行。

下发前先读反馈。不可用或已在目标值时不写入。提交后只读独立反馈，等待中重复点击不会重复下发。首次观察到目标值时若已到超时边界，单列迟到。超时后继续观察，禁止自动重发。页面关闭后内存中的等待状态不会保留，重开先核对设备记录。没有回执序号和质量时，读值匹配无法证明因果关系或采样新鲜度。轮询结果也不能代替原生报警确认和历史记录。

自动按钮函数名精确为 `onClick`+widgetId，必须是合法 Lua 标识符。
先检查已有显式事件和回调；有事件时合并它实际调用的函数，不再注册第二条执行链。
refresh 的 init/userTimer 调用是增量，保留原 `.tui.lifecycle` 开关、间隔和脚本，不能覆盖整段。
格式化先处理数值，再拼接单位，单位 `%` 不进入格式串。具体契约见
[Lua 返回值与错误](../logic/lua-values-and-errors.md)和[生命周期](../pages/lifecycle.md)。

## 一份跨文件计划

```json
{
  "files": [
    {
      "path": "pages/home.tui",
      "expectedSha256": "从当前源文件读取的64位SHA256",
      "changes": [
        {"path":["widgets",2,"props","text"],"expected":"旧文字","value":"新文字"},
        {"path":["widgets",2,"props","bcg.commandKey"],"expectAbsent":true,"value":"apply"}
      ]
    },
    {
      "path": "pages/home.lua",
      "expectedSha256": "从配对Lua读取的64位SHA256",
      "replacements": [{"old":"return 1","new":"return 2"}]
    }
  ]
}
```

路径用工程相对 `/`；JSON 路径数组下标从0开始，带点属性键保持一个字符串。
每项都需真实 hash 与 expected 旧值；新增标量用 expectAbsent:true，缺父对象则拒绝。
只允许已有 `.tnp`、simulation.json、页面 `.tui/.lua`、设备 JSON；最多32文件。
只支持标量 set，拒绝改稳定 ID、改值类型、替换数组/对象或重复路径。
完整控件、图片 preset、数组继续用原有 typed 助手，不能拆掉其字段来迁就此标量工具。
设备和点结构使用独立 `device-*` 命令；普通 `plan/apply` 不处理身份迁移或引用重构。

Lua replacements 的 old 必须唯一且不超过8192 UTF-8字节，不做正则全局替换。
追加可用 `append` 加 `functionsAbsent:["onClickapply"]`（最多32768字节），拒绝已有同名函数/赋值；
这只是词法保护，仍须检查显式事件和动态注册。保留其它回调、注释、BOM、现有换行；混合追加应沿用文件换行。
Lua 语法不合法则整份计划失败，代码不执行。

```text
python scripts/hmi_tasks.py plan --project <工程> --spec <差量.json> --output <新计划.json>
python scripts/hmi_tasks.py apply --project <同一工程> --plan <计划.json> --plan-sha256 <plan返回SHA256> --receipt <工程外私有目录>/batch.receipt.json
```

计划命令返回变更摘要与计划 hash，完整新内容在指定文件。按本轮授权核对差异后再 apply，不要求重复确认已授权修改。

- 普通 `plan` 自动记录 `projectKey`、`projectId` 和 `manifestSha256`。`apply` 要指向原来的 `.tnp`，多入口目录须明确文件名。旧计划缺少标识、切换工程副本或入口内容发生变化时，重新读取工程并生成计划，勿手工补标识或替换哈希。
- `plan` 和 `device-plan` 的 `--output` 可以放在工程外或工程内已有的 `.tn-ai/`。计划可能包含完整源文件，优先使用工程外的私有目录。
- `apply` 和 `device-apply` 的 `--receipt` 必须位于工程和技能目录之外。禁止写入工程内的 `.tn-ai/`。记录实际输出路径，回执旁的临时恢复记录可能含原文，应一并保护。
- 计划和回执均要求父目录已存在，使用新文件名，禁止覆盖已有输出或写进技能包。

提交前重新核对计划、源文件和生成内容，先暂存，再逐个写入并读回。助手和设计器保存时互查写入锁，其他编辑器仍可能并发修改文件。遇到冲突不要删除锁或重放旧计划。

## 错误处理与继续工作

输出统一 `ok:false/error.code/error.message`；失败不自动重试、不自动改工程绕过问题。

| 结果 | 下一步 |
|---|---|
| stale_source / old_value_mismatch | 只读冲突文件当前差异，以新 hash/旧值重算计划 |
| identity_protected / type_change_blocked / container_replacement_blocked | 保留原类型/身份，选择适用原生助手，不能关闭保护 |
| callback_exists / ambiguous_lua_patch | 读已有处理函数，按唯一上下文合并，不重复追加 |
| commit_rolled_back | 已写文件恢复原字节；先检查 cause，再按当前状态拟新计划 |
| partial_commit | 保留并发修改。核对回执的 retained、restored 和恢复资料，设备删除还要保留 retainedDeletionBackups。回执写入失败时查看错误中的 recovery |
| project_busy / lua_host_missing / encoding_required | 检查锁所属任务、随包宿主或明确原编码；不下载依赖、不猜编码 |

### 检查中断的写入

确认原进程已退出，先执行只读检查。传入当时指定的实际输出回执路径，即使它尚未生成也使用同一路径。不要传计划文件或旁边的 `.recovery.json`。

```text
python scripts/hmi.py recover <工程> --receipt <实际输出回执>
```

核对工程与文件状态且 `repairable=true` 后，才可在同一命令末尾加 `--repair`。`pendingRollback` 会恢复中断前的文件，`committed` 会保留已确认的写入并完成清理。`blocked` 时保留现场并核对原因。详见[保存或撤销中断](external-file-mode.md#保存或撤销中断)。

### 查看已有回执摘要

```text
python scripts/hmi_tasks.py recovery --receipt <普通批次或运行验证回执.json>
```

该命令只整理已有证据，不检查中断日志、不回滚文件。设备任务直接查阅 `hmi-device-commit` 或 `hmi-device-recovery` 原回执。保护原回执，不在对话中复制源文件或凭据。
运行步骤区分已观察通过、已派发、派发前拒绝和未知；已派发/未知不能自动重放。
文件提交成功不等于按钮、通信或持久化成功；按用户本轮范围使用
[DSH 运行工具](dsh-runtime.md)继续验收。用户暂停案例时只交付工具/结构校验结果。
