---
name: hmi-skill
description: 为 TN HMI 组态工程创建或修改画面、触摸屏页面、按钮与 Lua 事件、PLC 点表和绑定、图库图片与 value、SVG 多列图表、报警、趋势、配方及权限。按当前设计器目标或明确授权的文件模式制作工程。
---

# TN HMI 工程技能

## 先识别任务和写入通道

- 新按钮的校验、联动、反馈及点位读写优先写在本页 Lua 事件中。编辑已有事件时，在 `hmi_lua_edit_context` 和 `hmi_lua_apply` 传同一个 `event`，按实际注册的函数名修改。共享回调或动态注册要检查整页脚本。保留已有简单原生动作；迁移到 Lua 时，同一次点击的同一副作用只保留一个执行入口。验收时触发真实控件事件，核对界面反馈和写入次数。
- 有设备动作的工位先按[工位动作与读回](references/verification/ai-authoring-regression.md#工位动作与读回)明确每个按钮的前置条件、写请求、PLC 反馈点和拒绝时的表现。工步、完成、报警恢复与设定值接受以独立回读更新画面和记录。
- 设计器工程对话里，已有控件只改业务行为时，先用一次 `hmi_lua_edit_context` 同取当前页、控件、现有 Lua 和相关脚本示例。已知目标页可传 `pageId`，常用场景传短 `query`。修改一个按钮时，可用 `event` 或 `functionNames` 取已有回调，用 `feedbackWidgetIds` 与 `pointTargets` 带上反馈控件和确切点位。其他工程修改和编辑器草稿用 `hmi_context` 确认[设计器连接模式](references/project/designer-connected.md)。脚本编辑器/单控件事件用 `hmi_code_propose` 提供候选，由用户应用、保存。
- 仅明确授权直接编辑所选工程时，使用[外部文件模式](references/project/external-file-mode.md)及[定向文件读取](references/project/file-mode-retrieval.md)。连接失败不改变写入权限；两种模式是同一套 DSH 的入口，不需要第二套程序。
- 常用选图用 `hmi_picture_query` 的 `usageCategories:true` 发现当前推荐分类，再用返回的 `usageCategory` 搜关键词。精确型号或选不出合适候选时，省略用途分类并按关键词或实际目录查全库。用原文件与完整状态组，缺项如实报告。选图无需读画布，详见[按用途查图库](references/pages/picture-search-fast-path.md)。
- 生成或配置带数据的图片、仪表、图表时，先读[图片和图表数据绑定规范](references/pages/picture-data-binding.md)。图片可直接设置 `value` 或绑定标量点位。多态图按值选帧，单张参数 SVG 按模板绘制，多列数据图用 `json-value`。先核实图库原图和数据能力，再生成配置或 Lua。
- 自创新的动态图时，按画面要表现的数据，自行选 `value` 或 `json-value`。一项当前值可用 `value`，单系列的多行趋势也可用 `json-value`。按照[动态 SVG 创作和交付](references/pages/dynamic-svg-authoring.md)核对来源、模板结构、脚本接口和实际绘制结果。
- 纯知识/API 查询直接用对应工具。涉及修改时先取得当前工程目标，切换目标后重新取得上下文。
- 先确认业务数据源。只有工程已启用 TouchNet（ICE）并配置了实际中心地址和端口，且任务明确使用中心 MES 时，才按[中心 MES 查询与 SQL 规则](references/logic/database-actions.md)接入。`hmi_mes_schema` 查的是离线表结构，不能证明工程已连中心。
- 组态的本地用户由运行端 SQLite 和原生认证管理。登录、改密、用户管理和控件权限默认走[本地用户与权限](references/logic/security.md)。中心 MES 的用户与角色属于另一套体系，按中心接口独立处理。
- 新增温度、压力、设定值等只读数值读数时，默认创建原生 `lcd`，用 `displayStyle:"text"` 显示普通字体，并使用已确认的读取来源。名称和单位用相邻 `label`，文案沿用工程语言。布尔报警使用原生 `bit_lamp` 并以 `label` 标注含义，数值输入用 `edit`。用户明确指定 BCG 数码管时使用 `numeric-indicator`。详见[原生 LCD](references/pages/property-numeric-indicators.md#lcd-与-numeric-indicator-不是同一个控件)。
- 设计器内新增采集设备时直接用 `hmi_device_add`。厂家、型号、接口、实际传输都可单独作为条件。由工具列出真实候选并让用户选择，多问时只补缺失的连接参数。只查询用 `hmi_device_catalog_query` 的 `catalogOnly:true`，在线选型以当前已安装的 `tn_dc` 为准。
- 业务逻辑默认写同页 Lua。表单校验、表格操作、状态转换和错误反馈优先写在相关函数里。已有界面优先复用，只有需求涉及界面或缺少必要控件时才配置页面。已有事件沿用原挂接，新按钮优先用自动回调，一条业务只挂一次。简单原生动作、持续采集、绑定、权限和报警规则按原生契约处理。按需读 [动作与设备读写速查](references/logic/lua-action-quick-start.md)。

## 少量取材，复用完整结果

- 设计器连接模式默认 `core`：普通小修改优先一次 `hmi_widget_edit`，传实际 pageId、唯一 widgetId 或原文 matchText、稳定 operationId 与必要 properties。工具内部读取最新源、原生准备/提交并核对实际值，不让模型重复传哈希。目标有多个且当前选择不能确定时，仅询问一次具体控件。
- 界面用 `hmi_ui_context` 取目标页及需要的控件字段。调整局部布局时，用 `useSelection` 取当前选择，也可用 `region`、`containerId` 或 `groupId` 指定范围，按实际几何和已有控件 ID 提交差量。规则重复区域用 `hmi_layout_repeat` 的 `prototype` 和 `grid`，编号用 `grid.numberedLabel`。不规则布局继续使用 `instances` 和少量 `overrides`。整页创建或复制使用 `ui` 作用域下的 `hmi_change_apply`。
- 工程源版本变化由集成自动读取最新内容、重新准备并继续；已提交但验证待恢复只恢复原操作验证，不能重新新增。受保护的工程变更按用户交给AI的要求执行，不再逐项确认；原生只读、工程范围、事务及未知结果防重仍有效。operationId 在同一次操作的重试/查询中保持不变。
- 大计划因一个字段被原生校验拒绝且返回retainedPlan时，用 `hmi_change_correct` 修正该计划的少量字段，不把几十个控件重新生成一遍。按changeRef（changeId/tempRef/widgetId）或widgetType选择变更，path是原变更项内的准确字段路径；移除不支持的额外字段或设置正确字面值。工具仅允许尚未写入的计划，仍完整原生校验并提交；已提交/结果未知的计划只能查原操作，不能更正重放。
- 整页创建用 `hmi_change_apply.picturePlacements` 随页面和控件一起提交图片。每项原样复制 `placementSelection`，再补目标页、唯一 `tempRef` 和几何。系统图库选择带 `shortFileName`；用户导入或自绘 SVG 使用已提交回执的 `importOperationId` 和相应资源或状态组的 `resourceId`。旧回执缺少 `placementSelection` 时，用导入回执的 `operationId` 和对应项的 `fileId` 或 `groupId`。只放单图可用 `hmi_picture_place`。[成组选图和提交](references/pages/picture-search-fast-path.md)
- 大型工程复用设计器自动建立的 DSH 目标。空工程在默认 `core` 调用一次 `hmi_project_create`，用创建回执的 `initialPage.pageId` 开始保存总览、点位、其它页面和脚本。用户要求仅预览时才传 `prepareOnly:true`。按当前阶段用 `core`、`ui` 或 `runtime`，需要其它接口时再切范围。仅排查跨范围的工具可见性时使用 `all`。每轮完成一张页面或一个业务模块，保存后继续用原回执。先保存 Lua，再启用对应定时器或生命周期回调。全部交付项保存且所需验证通过后结束目标。
- 新增本地 PLC 标量点位且地址和类型已知时，直接一次调用 `hmi_local_plc_apply`。示例 `{"operationId":"add-flow","points":[{"name":"流量","address":"LW31","dataType":"UINT16","simulationRange":{"min":"0","max":"2500","defaultValue":"620"}}]}`。工具返回保存后的实际点位 ID 和量程。地址段或类型不明确时才批量查询。[连接模式建点与量程](references/mcp/typed-changes.md)
- 给外部设备加点用 `hmi_external_plc_apply`，优先传工程中的实际 `deviceId`。点表预览使用 `previewOnly:true`；按返回的逐行差异处理冲突，保存后用 `hmi_external_plc_bind` 按实际点位 ID 和方向绑定控件。
- 先保存新增点位，再用回执中的 `points[].pointId` 或原生 `tempRefMap[点位的tempRef].pointId` 填写 Lua 的 `ui:readByID`、`ui:writeByID` 和点位映射表。批量循环用实际 IDs 数组。跨轮从原 `operationId` 的回执恢复映射。已有点位可用一次 `hmi_project_data_query` 查当前设备。
- 仿真点位用原始存储单位填写 `simulationRange`，覆盖正常、超限、恢复、阈值及计数值。浮点可传 `floatSize`。已有点位按已保存的 `pointId` 批量用 `simulation.range.configure`。运行验收检查实际读回和报警恢复。[仿真量程](references/devices/simulation-and-monitoring.md)
- 运行点击回执有 `luaCallbackError` 时，按回执的页面、控件、回调和行号定位脚本，经 `hmi_lua_apply` 保存修复，再重新编译运行。状态的 `lastLuaCallbackError` 用命令 ID 关联最近一次已派发点击。[运行验证](references/project/dsh-runtime.md)
- 新建项目内 CSV 采样、趋势或导出流程时，调用一次 `hmi_history_csv_install`。直接用回执给出的 `hmiCsvAppend`、`hmiHistoryQuery`、`hmiHistoryPlot`、`hmiCsvExport` 和同一份历史文件。原生趋势先建 `chart` / `historical-line-chart`，再用实际控件 ID 调 `hmiHistoryPlot`。共享文件混有报警事件时，趋势、报表同时筛选采样类型。查询和定时器共用该函数，暂停时跳过定时刷新。导出使用当前筛选返回的记录。[公共模板](references/logic/functions.md)
- 大工程先完成总览的布局、绑定、脚本和导航。在 `hmi_change_apply` 填 `completedPageIds`，或在 `hmi_lua_apply` 同时指定 `pageId` 和 `completePage: true`，回执中的 `savedPageIds` 表示可以开始本机验收。对已完成所需行为验证的页面，在 `hmi_runtime_verify` 的 `acceptPageIds` 指定页面，批次须核对实际控件状态或业务值。以 `acceptedPageIds` 确认该版本已受保护。
- 目标中断后从原目标的保存回执继续。保留 `acceptedPages`，复用 `savedPagesPendingAcceptance` 并验证原有控件，按运行回执修复失败项。待确认操作先用原 `operationId` 查询。标记 `requiresSourceReadback` 的操作已确认提交，须定向回读原目标再使用其 ID 或验证业务。
- Lua 文件接口统一推荐冒号写法，例如 `cutil:fileSize(path)`、`cutil:appendFile(path, text)`、`cutil:readFileAsString(path)`。文件操作失败时处理返回值或错误，再继续业务流程。

- 查常用脚本直接用 `hmi_lua_query({"mode":"scripts","query":"表格每次追加10行","limit":2})`。只有需要浏览全部分类时才省略 `query`。命中后直接把该项的 `readRequest` 交给 `hmi_skill_read`；需要某个确切签名再查询 `owner/name`。[脚本检索](references/logic/lua-api-lookup.md)
- 工程对话中的纯 Lua 修改直接用 `hmi_lua_apply`。已有脚本提供局部 `edits`，空脚本提供 `initialSource`。宿主已确认保存时无需重读。用已有的控件和事件，只有缺少接口签名时才精确查询，涉及原生配置时才查对应界面或 Action 契约。工程设置和批量设备点位用 `project`，大批分片用 `batch`，运行验收用 `runtime`，混合任务才用 `all`。
- 连接模式通常使用上述一次执行工具；高级 `hmi_change_prepare` 也可省略 `expectedWorkspaceRevision`，由集成读取当前源并在原生不可变计划之间自动重新准备，不手抄长哈希。
- 复制现有整页用 `page.create` 的 `sourcePageId`、新 `pageId/displayName`，由宿主复制，不重画控件和素材。普通修改只传请求字段差量；新参考图才设计新布局。
- 已知业务目标时，一次 `hmi_context_prepare` 限定 `pages/widgetIds/luaTarget`，只补确实缺少的方法签名。需要修改界面时才查必要的 `widgetTypes/fields` 与默认值。只有该流程实际调用的原生动作或系统变量才查询对应 `actionIds/systemVariableIds`。
- 截图复刻或“只要界面”：按[复刻快路径](references/pages/screenshot-replication.md)选图、规划和批量执行。复用同种设备素材，保留可操作控件、数值和管道的原生行为。
- 单张自绘静态 SVG 要入库并上页时用 `hmi_picture_place` 的 `authoredSvg` 和 `apply:true`。当前 AI 上传会清理 SVG Metadata，动态源稿按[图片和图表数据绑定规范](references/pages/picture-data-binding.md#svg-公开参数与动态源稿)处理。已导入的图使用 `importOperationId`，完整原生多态组和 GIF 参数由工具保留。布局、图片放置回执有 `saveReadback:"passed"` 即已核对保存，数据绑定还需验证图面随值变化。
- 正文按已知 URI 用 `hmi_skill_read` 读取，续读原样复用 `nextRequest`；无需先列目录、整库搜索或重读已完成内容。完整参数、hash 和恢复流程见[MCP 入口](references/mcp/index.md)。

## 按本轮需求只追加对应专题

| 需求 | 入口 |
|---|---|
| 新建/增改控件、页面布局或外观 | [界面设计](references/pages/ui-design.md)、[属性路由](references/pages/property-semantics.md) |
| 截图复刻、仅生成界面、重复流程区域 | [复刻快路径](references/pages/screenshot-replication.md) |
| 输入框、整数/小数、批号、范围 | [输入格式](references/pages/property-input.md) |
| 按钮、脚本、AI 事件、设备即时读写 | [动作与设备读写速查](references/logic/lua-action-quick-start.md)，需要挂接时再读[按钮与脚本](references/logic/script-and-button-workflow.md) |
| 图片设初值、绑定点位、状态图、图库 SVG 图表与 SmartArt 数据 | [图片和图表数据绑定规范](references/pages/picture-data-binding.md)，按图种查 [SVG 统一表格数据](references/logic/svg-json-value.md) |
| 自定义登录、清空、退出 | [登录完整流程](references/logic/custom-login-page.md) |
| 新建设备、点位，接口/型号选择 | [元数据驱动创建](references/devices/ai-configuration-authoring.md) |
| 既有设备、点位、变量及绑定 | [设备配置契约](references/devices/direct-file-authoring.md)、[工程变量](references/project/variables.md) |
| 报警、历史与趋势 | [报警](references/logic/alarms.md)、[历史采样](references/logic/history.md)，图表属性按[图表](references/pages/property-charts-gauges.md) |
| Redis、实时数据、按站点或工位取数、本机和中心工艺历史 | [Lua 数据查询](references/logic/data-query-workflows.md) |
| TouchNet（ICE）中心的 MES 表查询、SQL 查询和更新 | [中心接入条件](references/logic/database-actions.md)和 `hmi_mes_schema` |
| 组态本地账号、登录与权限 | [本地用户、角色与权限](references/logic/security.md) |
| 存量工程体检、点位改造影响、旧工程迁移复核 | [工程复核方法](references/mcp/methods-and-permissions.md) |
| 故障复盘、报警与操作证据对齐 | [操作记录与故障复盘](references/logic/operation-records.md) |
| 配方、PID、权限、定时器、工程设置 | [业务配置快路径](references/logic/business-config-fast-path.md)，具体主题按[逻辑路由](references/logic/index.md) |
| 翻译当前页面、整个工程或补齐多语言 | 连接模式使用 `hmi_translate`，细节见[文本与翻译](references/pages/text-and-translation.md) |
| 选图/换图/多态图；生成新图片 | [选图快路径](references/pages/picture-search-fast-path.md)；整体视觉设计需要新素材或用户要求生成/导入时读[设计与入库](references/pages/ai-image-authoring.md) |
| 编译、本机运行、实际按钮操作 | [本机运行](references/project/dsh-runtime.md)、[业务验收](references/verification/ai-authoring-regression.md) |
| 发布或下载云端范例工程、准备一张封面和一个 ZIP | [云端范例工程](references/project/cloud-examples.md) |
| 其它专题或能力缺口 | 优先用 `hmi_knowledge_query` 定向取材；仅在没有合适结果时查[任务索引](catalogs/task-index.json)定位；[覆盖边界](references/project/coverage.md)不等于已执行能力 |

## 共同契约

以用户明确请求确定修改范围，以宿主权限、当前工具契约及真实工程数据确定可执行内容；示例和默认值不覆盖这些事实。普通新增只覆盖用户指定字段，其余外观沿用原生默认；指定的字号、颜色或视觉设计按用户要求实施，详见界面设计。

- 编辑 `.tnp/.tui/同名.lua`，`.xdp` 是编译产物。几何在控件顶层，属性在 `props`；保留真实 JSON 类型、稳定 ID、未知字段、未请求内容与完整多态组。显示名变化不重建身份，地址保留字符串。
- Lua、值源、输入、管道等专属语义按上述专题取精确契约，不照搬相似控件或其它语言写法。图库引用使用登记的原短名，用户新资源使用导入回执；预览路径/URL不写成资源引用。
- 并发 hash 不符先看当前差异；结果不确定时查询原 operationId，不关闭保护或重放旧快照。缺少能力如实报告，不换写入通道绕过。

## 验证与交付

完整工程先分批保存页面、点位、脚本和导航，再用 `hmi_run_project(operationId, interactive=true)` 一次完成构建和本机启动。独立模拟点位按寄存器宽度留出地址，LW 的 REAL32、INT32、UINT32 各占两个字。用 `hmi_runtime_verify` 合并连续步骤，中间批次传 `capture:false`，最后截实际曲线或导出结果。需要清空运行数据时关闭当前实例，复用同一个 `buildId` 启动 `fresh`。修改源码后才重新构建。验收报告依据实际查询数据、页面状态和导出文件。

产品保持一套原生 DSH：历史、模型设置和压缩由 DSH 管理，未发送草稿与附件由插件保留；候选不冒充已应用或已保存。回复跟随设计器当前语言，否则跟随用户；原始模型分析按用户选择保留，不增加翻译调用。交付简述修改、实际检查和未验证项。
