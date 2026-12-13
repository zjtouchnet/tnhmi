---
name: hmi-skill
description: 创建和修改 TN HMI 组态工程。直接编辑 .tnp、.tui、设备 JSON 和 Lua，支持按钮、PLC 点表、绑定、图库图片与 value、SVG 多列图表、报警、趋势、配方及权限。普通文件编辑无需 MCP。
---

# TN HMI 工程技能

独立 DSH 从工程根目录启动。安装一份完整目录到 `.agents/skills/hmi-skill/` 或 `.dsh/skills/hmi-skill/`，下一层直接是 `SKILL.md` 和配套资源，不要多套一层压缩包名。设计器内使用随附版本。第三方工具首次安装、替换完整包或恢复旧版本，参见[离线安装与回退](references/project/skill-installation.md)。

## 按用户指定的阶段交付

用户明确要求「先完成这一步，等我说继续」时，只执行当前阶段。保存、检查并读回后，简短报告结果和待办，立即结束回复。原需求里提到的「继续」和工具返回的成功都不算新授权。收到用户下一条继续指令后，先查本次历史和工程现状，保留期间的手改，从未完成的步骤接着做。没有指定停顿时，直接完成整项需求。

同一轮已取得的文件内容、目录列表和检查结果可直接复用。相同参数无变化时，不循环查询。缺信息时只补查缺项，保存、版本变化或中断后再核对。工程已保存、检查和读回均符合当前阶段时结束本阶段，用自然语言报告结果。

## 先选写入通道，每轮只用一个

在设计器内用一句话生成或修改三维设备、零部件、动作、报警灯或动态标签时，直接用 `hmi_tool_scope` 选择 `scene3d`，按[三维草稿](references/project/scene3d-draft.md)操作。优先使用现有三维控件，读当前草稿、一次修改、回放核对。后续要求沿用同一设备和绑定。以下普通文件修改与已保存场景操作不适用于尚未保存的三维草稿。

1. 用户要求在可写工作区新建或修改工程时，默认走[文件编辑](references/project/external-file-mode.md)。只需常规文件读写，无需启动设计器、DSH、MCP 或安装 Python。只读咨询保持只读。空目录从 `assets/starter/` 复制起步，已有工程按所选 `.tnp` 的 `paths` 定位。目录有多个入口时明确指定同一份 `.tnp`，不要默认选 `project.tnp`。换工程副本后重新读取并生成计划，不复用另一份工程的回执。
2. 按[定向文件读取](references/project/file-mode-retrieval.md)只取目标片段。工程属性、报警、配方在 `.tnp`，设备和点位在设备 JSON，控件和绑定在 `.tui`，事件行为在同名 `.lua`。先完成确定部分，保留独立修改、未知字段和原有 ID，缺失的现场值集中确认。有命令行时可选用 `python scripts/hmi.py inspect <工程>` 查相对路径和文件版本。
3. 跨页复制或移动控件先按[源页、目标页与回调的对应关系](references/pages/structural-file-editing.md#控件和回调一起改)操作。用文件命令保存后，检查回执中的 `layoutReview` 和 `luaReview`，复核新增控件是否遮挡、回调是否写到了正确对象。保存后重新读取涉及的属性、绑定和函数，能做原生预览就看受影响的页面。只在缺少必要的宿主能力时用已提供的专用工具，例如编辑内存草稿。未发布工具时不要等待连接。下文所有 `hmi_*` 工具名均指对应宿主已提供该能力的情况，文件模式可直接按文件规范操作。
4. 受设计器管理的会话遵守[当前目标与权限](references/project/designer-connected.md)。草稿、只读目标、被拒绝的操作不能自行转用磁盘写入。外部工具和内置助手不要同时写同一份源文件。

文件模式有本地命令行时，用户问某个按钮做什么、为什么没反应、修改时要保留什么，先用 [`hmi.py trace` 追踪该控件](references/project/external-file-mode.md#从一个控件看动作和反馈)。反查点位、设备、页面或控件的使用处用 `hmi.py refs`。[增删、复制控件和配套回调](references/pages/structural-file-editing.md#控件和回调一起改)可自动分配设计器风格的 CID。[跨页复制或移动](references/pages/structural-file-editing.md#跨页复制或移动一个组合)先核对源页和目标页版本，再处理分组、事件、绑定和配套 Lua。把相关属性和 Lua 修改按[一轮保存与撤销](references/project/external-file-mode.md#一轮保存与撤销)合并为一次 `hmi.py apply`，保留计划、回执及私有撤销文件。指定设计器后会自动预览，撤销用对应的 `hmi.py undo`。无需 MCP。普通文件工具直接写入的操作由该工具管理历史。

同一条需求涉及多批保存或模板同步时，从第一批起共用[本次需求的私有目录](references/project/external-file-mode.md#跨批记录与整条需求撤销)。在 `hmi.py apply/sync/undo` 中用 `--request-dir` 代替各自的 `--receipt`。重新接手时先用 `hmi.py history` 找已保存批次和后续改动。遇到 `project_busy`、遗留锁或[保存或撤销中断](references/project/external-file-mode.md#保存或撤销中断)，保留现场，先查状态，禁止删锁、重发或另开批次。需要交给设计器内置 AI 继续时，用 `hmi.py handoff` 导出版本摘要，内置 AI 按[接手流程](references/project/designer-connected.md)核对当前草稿。

重复设备、批量复制同类画面、修改公共布局或单机例外时，先看[共享页面与单机继承](references/project/shared-page-templates.md)。按数据用途核对每台设备的点位。只修改单台时直接改实例页或配对 Lua。上轮已联改公共页和实例时，先在修改公共源前核对并用 `sync --template <公共页ID> --checkpoint` 记录继承状态，再改公共源、执行 `sync`。逐项处理 `pending`，未确定的写地址不能照抄第一台。无命令行时按文件规则逐项核对。

## 按任务查规则，设计器工具按需使用

- 新按钮的校验、联动、反馈及点位读写优先写在本页 Lua 事件中。自动点击使用全局函数 `onClick` 直接拼接真实 `widgetId`，见[页面事件连接](references/logic/lua-events.md#无设备写入的自动点击示例)。不要自造 `onTap`。编辑已有事件时，在 `hmi_lua_edit_context` 和 `hmi_lua_apply` 传同一个 `event`，按实际注册的函数名修改。共享回调或动态注册要检查整页脚本。保留已有简单原生动作；迁移到 Lua 时，同一次点击的同一副作用只保留一个执行入口。验收时触发真实控件事件，核对界面反馈和写入次数。
- 有设备动作的工位先按[工位动作与读回](references/verification/ai-authoring-regression.md#工位动作与读回)明确每个按钮的前置条件、写请求、PLC 反馈点和拒绝时的表现。工步、完成、报警恢复与设定值接受以独立回读更新画面和记录。启停和动作确认可用[命令与独立反馈](references/project/lua-tasks.md#命令与独立反馈)模板。写入成功或同一地址读回只表示命令已接受或写值一致。缺独立反馈点时显示“状态待确认”，把缺失的点位、状态值及超时要求集中询问。
- 在设计器项目对话中先看 `hmi_context` 的当前页、选区和草稿。工程属性、ICE/TCE 采集上报先查 [`project` 和 `points`，按原值写 `site` 和 `pointReport`](references/project/designer-connected.md#工程属性与点位上报)。已有工程优先用 [`hmi_source` 增删、分组复制、查点、绑定和写 Lua](references/project/designer-connected.md#已有工程的文件修改)。先读页面，再用 `points` 找可读点。新增控件用 `tempRef`，脚本用 `{{cid:名称}}`。同一需求分批保存时由设计器自动归组。中断或用户要求撤销时，先用 [`history` 核对需求和保存结果](references/project/designer-connected.md#按需求查询和撤销)，整轮文件撤销用 `undoRequest`。需要新建页面或设备、写绑定、多列数据、资源注册和复杂事件时才按宿主能力切换专用工具。脚本编辑器和单控件事件目标用 `hmi_code_propose` 提供候选，由用户应用、保存。
- 常用选图用 `hmi_picture_query` 的 `usageCategories:true` 发现当前推荐分类，再用返回的 `usageCategory` 搜关键词。精确型号或选不出合适候选时，省略用途分类并按关键词或实际目录查全库。用原文件与完整状态组，缺项如实报告。选图无需读画布，详见[按用途查图库](references/pages/picture-search-fast-path.md)。
- 用户提到之前导入、创作或自行管理的图时，先用 `hmi_picture_query` 的 `library:"user"` 按名称、关键词或组名查询。只知道分类时，先用 `directoryQuery` 查目录，再用返回的 `directoryId` 浏览样例或筛选关键词。复用查询返回的 `placementSelection` 即可放置原素材和完整状态组。
- 复用解包工程或当前工程随附的图时，用 `hmi_picture_query` 的 `library:"project"`，按名称、关键词或组名查询当前工程所存的版本。复制返回的 `placementSelection`，保存后从页面预览核对。
- AI 新制的静态位图默认按图库规格输出 256 色索引 PNG（PNG-8），按实际显示像素制作，确认调色板后再入库或随工程交付。详见[静态位图制作规格](references/pages/ai-image-authoring.md#静态位图制作规格)。
- 生成或配置带数据的图片、仪表、图表时，先读[图片和图表数据绑定规范](references/pages/picture-data-binding.md)。图片可直接设置 `value` 或绑定标量点位。多态图按值选帧，单张参数 SVG 按模板绘制，多列数据图用 `json-value`。先核实图库原图和数据能力，再生成配置或 Lua。
- 文件模式按[系统图库命令](references/pages/picture-search-file-mode.md)找图。候选较多可用 `python scripts/picture_lookup.py search "用途" --brief`。仅对选定的动态系统 SVG 用 `python scripts/picture_data.py show 原短名.svg` 获取真实量程、列或节点。普通展示图片直接沿用完整预设。
- 自创新的动态图时，按画面要表现的数据，自行选 `value` 或 `json-value`。一项当前值可用 `value`，单系列的多行趋势也可用 `json-value`。按照[动态 SVG 创作和交付](references/pages/dynamic-svg-authoring.md)核对来源、模板结构、脚本接口和实际绘制结果。
- 纯知识/API 查询直接用对应工具。涉及修改时先取得当前工程目标，切换目标后重新取得上下文。
- 接入中心 MES 前，按[中心 MES 查询与 SQL 规则](references/logic/database-actions.md)读回工程已保存的 `remote_db_enabled`、`remote_db_server`、`remote_db_port`。这三个字段配置实际的 TouchNet（ICE）数据库端点。TCE 采集上报使用同一端点，另由 `remote_db_collection_report_enabled` 控制。当前运行端的两条链路都不读取项目属性中的 `enable_ice/cent_server/cent_port`。`hmi_mes_schema` 只查询离线表结构，实际连接状态单独核验。
- 列表筛选、翻页和选中行联动可复用[查询表格脚本框架](references/logic/query-grid.md)。实际查询、结果字段、稳定键、业务文案和操作规则由当前工程提供。
- AI 修改项目属性时，先在[工程设置入口](references/logic/settings.md#在设计器中用-ai-修改)确认功能对应的字段。用 `hmi_capability_query({"siteSettingKeys":[...]})` 按字段查定义，用 `hmi_project_data_query` 查当前值。修改项目属性、设备或点位时，有未保存改动也直接提交，设计器会保存已完成的编辑，并继续同一操作。根据 `hostBlocker` 和 `nextAction` 处理实际保存错误或其他阻塞。
- 用户要新建页面、指定首页或启动页时，文件模式先看[建页与首页](references/project/external-file-mode.md#建页与首页)，将 `.tui`、所需 `.lua` 和 `homePageId` 计入同一轮。单独建页默认保留原首页。仅在已选设计器专用变更通道时，在 `hmi_change_apply` 的 `changes` 中提交 `{"kind":"project.homePage.set","pageId":"实际页面ID"}`。可在建页批次中一起提交。保存后用 `hmi_workspace_inspect` 独立核对 `project.homePageId`。运行验收先检查实际首帧的页面 ID。
- 用户要把整页移到已有目录或移回页面根目录时，先查[整页换目录](references/project/external-file-mode.md#整页换目录)。文件命令用 `movePage` 单独一批，核对源页、配对脚本和工程清单版本，保留文件名与 `ui_code`。改内容另分批，共用 `--request-dir`。发现手改或目标占用时停下核对。
- 组态的本地用户由运行端 SQLite 和原生认证管理。登录、改密、用户管理和控件权限默认走[本地用户与权限](references/logic/security.md)。中心 MES 的用户与角色属于另一套体系，按中心接口独立处理。
- 新增温度、压力、设定值等只读数值读数时，默认创建原生 `lcd`，用 `displayStyle:"text"` 显示普通字体，并使用已确认的读取来源。名称和单位用相邻 `label`，文案沿用工程语言。布尔报警使用原生 `bit_lamp` 并以 `label` 标注含义，数值输入用 `edit`。用户明确指定 BCG 数码管时使用 `numeric-indicator`。详见[原生 LCD](references/pages/property-numeric-indicators.md#lcd-与-numeric-indicator-不是同一个控件)。
- 显示固定日期时间时，读回数值和格式两项。用户示例里的 `/`、`-`、`.` 分别用 `dateSeparator:"slash"`、`"minus"`、`"dot"`，在预览调整时保留指定格式。数值日期指示器的七段外观可以画斜杠。详见[时钟与日期](references/pages/property-time-resources.md)。
- 设计器内新增采集设备时直接用 `hmi_device_add`。厂家、型号、接口、实际传输都可单独作为条件。由工具列出真实候选并让用户选择，多问时只补缺失的连接参数。只查询用 `hmi_device_catalog_query` 的 `catalogOnly:true`，在线选型以当前已安装的 `tn_dc` 为准。
- 业务逻辑默认写同页 Lua。表单校验、表格操作、状态转换和错误反馈优先写在相关函数里。已有界面优先复用，只有需求涉及界面或缺少必要控件时才配置页面。已有事件沿用原挂接，新按钮优先用自动回调，一条业务只挂一次。简单原生动作、持续采集、绑定、权限和报警规则按原生契约处理。按需读 [动作与设备读写速查](references/logic/lua-action-quick-start.md)。

## 少量取材，复用完整结果

- 设计器连接模式默认 `core`：普通小修改优先一次 `hmi_widget_edit`，传实际 pageId、唯一 widgetId 或原文 matchText、稳定 operationId 与必要 properties。工具内部读取最新源、原生准备/提交并核对实际值，不让模型重复传哈希。目标有多个且当前选择不能确定时，仅询问一次具体控件。
- 界面用 `hmi_ui_context` 取目标页及需要的控件字段。调整局部布局时，用 `useSelection` 取当前选择，也可用 `region`、`containerId` 或 `groupId` 指定范围，按实际几何和已有控件 ID 提交差量。规则重复区域用 `hmi_layout_repeat` 的 `prototype` 和 `grid`，编号用 `grid.numberedLabel`。不规则布局继续使用 `instances` 和少量 `overrides`。整页创建或复制使用 `ui` 作用域下的 `hmi_change_apply`。
- 只知道保存的控件显示名时，在目标页用 `hmi_workspace_inspect` 的 `widgetDisplayNames` 定向查找。工具返回真实 `widgetId`，同名时会返回多个候选。`pageWidgetCount` 是整页控件数，`matchingWidgetCount` 是筛选命中数。准确显示名未命中时，先省略控件筛选、设 `includeProperties:false` 枚举这一页，再按真实 CID 定向读取所需属性。大回执用 `nextRequest` 原样续读。
- 工程源版本变化由集成自动读取最新内容、重新准备并继续；已提交但验证待恢复只恢复原操作验证，不能重新新增。受保护的工程变更按用户交给AI的要求执行，不再逐项确认；原生只读、工程范围、事务及未知结果防重仍有效。operationId 在同一次操作的重试/查询中保持不变。
- 大计划因一个字段被原生校验拒绝且返回retainedPlan时，用 `hmi_change_correct` 修正该计划的少量字段，不把几十个控件重新生成一遍。按changeRef（changeId/tempRef/widgetId）或widgetType选择变更，path是原变更项内的准确字段路径；移除不支持的额外字段或设置正确字面值。工具仅允许尚未写入的计划，仍完整原生校验并提交；已提交/结果未知的计划只能查原操作，不能更正重放。
- 大页面按可独立保存的区域分批生成，先保存骨架，再提交下一个区域的控件、图片和绑定。每批使用独立 `operationId`，按回执定向读回，全部保存后才标记页面完成。单轮输出截断后丢弃半截参数，从最后确认的回执继续，用更小的完整调用保存下一批。[布局分批与续做](references/pages/layout-and-groups.md)
- 每个布局批次用 `hmi_change_apply.picturePlacements` 随该批控件一起提交图片。每项原样复制 `placementSelection`，再补目标页、唯一 `tempRef` 和几何。系统图库选择带 `shortFileName`；用户导入或自绘 SVG 使用已提交回执的 `importOperationId` 和相应资源或状态组的 `resourceId`。旧回执缺少 `placementSelection` 时，用导入回执的 `operationId` 和对应项的 `fileId` 或 `groupId`。只放单图可用 `hmi_picture_place`。[成组选图和提交](references/pages/picture-search-fast-path.md)
- 大型工程复用设计器自动建立的 DSH 目标。空工程在默认 `core` 调用一次 `hmi_project_create`，用创建回执的 `initialPage.pageId` 开始保存总览、点位、其它页面和脚本。用户要求仅预览时才传 `prepareOnly:true`。按当前阶段用 `core`、`ui` 或 `runtime`，需要其它接口时再切范围。仅排查跨范围的工具可见性时使用 `all`。每轮完成一张页面或一个业务模块，保存后继续用原回执。先保存 Lua，再启用对应定时器或生命周期回调。全部交付项保存且所需验证通过后结束目标。
- 新增本地 PLC 点位且地址和类型已知时，一次调用 `hmi_local_plc_apply`。例如 `{"operationId":"add-color","points":[{"name":"颜色反馈","address":"LW60","dataType":"STRING","length":12}]}`。`STRING` 和 `RAW` 必须填字节长度，数值点可填 `simulationRange`。绑定和 Lua 写值使用保存回执中的点位 ID、类型与长度。地址段或类型不明确时批量查询。[连接模式建点与量程](references/mcp/typed-changes.md)
- 给外部设备加点用 `hmi_external_plc_apply`，优先传工程中的实际 `deviceId`。点表预览使用 `previewOnly:true`；按返回的逐行差异处理冲突，保存后用 `hmi_external_plc_bind` 按实际点位 ID 和方向绑定控件。
- 先保存新增点位，再用回执中的 `points[].pointId` 或原生 `tempRefMap[点位的tempRef].pointId` 填写 Lua 的 `ui:readByID`、`ui:writeByID` 和点位映射表。批量循环用实际 IDs 数组。跨轮从原 `operationId` 的回执恢复映射。已有点位可用一次 `hmi_project_data_query` 查当前设备。
- 仿真点位用原始存储单位填写 `simulationRange`，覆盖正常、超限、恢复、阈值及计数值。浮点可传 `floatSize`。已有点位按已保存的 `pointId` 批量用 `simulation.range.configure`，外部点同时传实际 `deviceId`。运行验收检查实际读回和报警恢复。[仿真量程](references/devices/simulation-and-monitoring.md)
- 运行点击回执有 `luaCallbackError` 时，按回执的页面、控件、回调和行号定位脚本，经 `hmi_lua_apply` 保存修复，再重新编译运行。状态的 `lastLuaCallbackError` 用命令 ID 关联最近一次已派发点击。[运行验证](references/project/dsh-runtime.md)
- 新建项目内 CSV 采样、趋势或导出流程时，调用一次 `hmi_history_csv_install`。直接用回执给出的 `hmiCsvAppend`、`hmiHistoryQuery`、`hmiHistoryPlot`、`hmiCsvExport` 和同一份历史文件。原生趋势先建 `chart` / `historical-line-chart`，再用实际控件 ID 调 `hmiHistoryPlot`。共享文件混有报警事件时，趋势、报表同时筛选采样类型。查询和定时器共用该函数，暂停时跳过定时刷新。导出使用当前筛选返回的记录。[公共模板](references/logic/functions.md)
- 大工程先完成总览的布局、绑定、脚本和导航。在 `hmi_change_apply` 填 `completedPageIds`，或在 `hmi_lua_apply` 同时指定 `pageId` 和 `completePage: true`，回执中的 `savedPageIds` 表示可以开始本机验收。对已完成所需行为验证的页面，在 `hmi_runtime_verify` 的 `acceptPageIds` 指定页面，批次须核对实际控件状态或业务值。以 `acceptedPageIds` 确认该版本已受保护。
- 目标中断后从原目标的保存回执继续。保留 `acceptedPages`，复用 `savedPagesPendingAcceptance` 并验证原有控件，按运行回执修复失败项。待确认操作先用原 `operationId` 查询。标记 `requiresSourceReadback` 的操作已确认提交，须定向回读原目标再使用其 ID 或验证业务。
- Lua 文件接口统一推荐冒号写法，例如 `cutil:fileSize(path)`、`cutil:appendFile(path, text)`、`cutil:readFileAsString(path)`。文件操作失败时处理返回值或错误，再继续业务流程。

- 查常用脚本直接用 `hmi_lua_query({"mode":"scripts","query":"表格每次追加10行","limit":2})`。只有需要浏览全部分类时才省略 `query`。命中后直接把该项的 `readRequest` 交给 `hmi_skill_read`；需要某个确切签名再查询 `owner/name`。[脚本检索](references/logic/lua-api-lookup.md)
- 工程对话中的纯 Lua 修改直接用 `hmi_lua_apply`。已有脚本提供局部 `edits`，空脚本提供 `initialSource`。宿主已确认保存时无需重读。用已有的控件和事件，只有缺少接口签名时才精确查询，涉及原生配置时才查对应界面或 Action 契约。工程设置和批量设备点位用 `project`，大批分片用 `batch`，运行验收用 `runtime`，混合任务才用 `all`。
- 连接模式通常使用上述一次执行工具；高级 `hmi_change_prepare` 也可省略 `expectedWorkspaceRevision`，由集成读取当前源并在原生不可变计划之间自动重新准备，不手抄长哈希。
- 复制现有整页用 `page.create` 的 `sourcePageId`、新 `pageId/displayName`，由宿主复制，不重画控件和素材。普通修改只传请求字段差量；新参考图才设计新布局。
- 新建普通单行文本框、批号和名称字段时，在 `edit` 的 properties 显式设置 `dataFormat:"string"`。只填文字初值或 `contentType:"text"` 会保留原生 UINT16；配置[键盘动作](references/logic/actions.md)前，先读回实际目标的格式。
- 已知业务目标时，一次 `hmi_context_prepare` 限定 `pages/widgetIds/luaTarget`，只补确实缺少的方法签名。需要修改界面时才查必要的 `widgetTypes/fields` 与默认值。只有该流程实际调用的原生动作或系统变量才查询对应 `actionIds/systemVariableIds`。
- 截图复刻或“只要界面”：按[复刻快路径](references/pages/screenshot-replication.md)选图、规划和批量执行。复用同种设备素材，保留可操作控件、数值和管道的原生行为。
- 单张自绘 SVG 要入库并上页时用 `hmi_picture_place` 的 `authoredSvg` 和 `apply:true`。动态源稿按[图片和图表数据绑定规范](references/pages/picture-data-binding.md#svg-公开参数与动态源稿)编写，从 `hmi_resource_import` 回执的 `svgDataModes` 确认 `value` 或 `json-value` 已保留。已导入的图使用 `importOperationId`，完整原生多态组和 GIF 参数由工具保留。保存后还需输入不同数据验证图面变化。
- 专题路径不知道时，在默认 `core` 用 `hmi_knowledge_query({"query":"控件闪烁","entryMode":"designer-connected","limit":2})` 定向找资料。需要正文时用命中项的 `readRequest`，续读原样提交 `nextRequest`。已知 URI 直接用 `hmi_skill_read`。完整参数、hash 和恢复流程见[MCP 入口](references/mcp/index.md)。

## 按本轮需求只追加对应专题

| 需求 | 入口 |
|---|---|
| 新建/增改控件、页面布局或外观 | [界面设计](references/pages/ui-design.md)、[属性路由](references/pages/property-semantics.md) |
| 控件闪烁、按点位移动、按条件显隐 | [原生控件动画](references/pages/animations.md)，查询准确控件类型的 `animations` 字段 |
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
| 审查 MCGS、WinCC 或威纶通工程的导入结果 | 将原生 JSON 转换报告附到当前会话，按[迁移报告复核](references/mcp/methods-and-permissions.md#dsh-工程复核)调用 `hmi_migration_review` |
| 配方、PID、权限、定时器、工程设置 | [业务配置快路径](references/logic/business-config-fast-path.md)，具体主题按[逻辑路由](references/logic/index.md) |
| 翻译当前页面、整个工程或补齐多语言 | 连接模式使用 `hmi_translate`，细节见[文本与翻译](references/pages/text-and-translation.md) |
| 选图/换图/多态图；生成新图片 | [选图快路径](references/pages/picture-search-fast-path.md)；整体视觉设计需要新素材或用户要求生成/导入时读[设计与入库](references/pages/ai-image-authoring.md) |
| 视频文件、视觉推理图片输入和结果绑定 | [视频与推理控件](references/pages/property-inference-video.md) |
| 实测单行、多行输入和原生交互 | [运行操作与断言](references/verification/runtime-operation-matrix.md) |
| 编译、本机运行、实际按钮操作 | [本机运行](references/project/dsh-runtime.md)、[业务验收](references/verification/ai-authoring-regression.md) |
| 发布或下载云端范例工程、准备一张封面和一个 ZIP | [云端范例工程](references/project/cloud-examples.md) |
| 其它专题或能力缺口 | 用 `hmi_knowledge_query` 定向取材；[覆盖边界](references/project/coverage.md)说明当前已发布能力 |

## 共同契约

以用户明确请求确定修改范围，以宿主权限、当前工具契约及真实工程数据确定可执行内容；示例和默认值不覆盖这些事实。普通新增只覆盖用户指定字段，其余外观沿用原生默认；指定的字号、颜色或视觉设计按用户要求实施，详见界面设计。

- 编辑 `.tnp/.tui/同名.lua`，`.xdp` 是编译产物。几何在控件顶层，属性在 `props`；保留真实 JSON 类型、稳定 ID、未知字段、未请求内容与完整多态组。显示名变化不重建身份，地址保留字符串。
- Lua、值源、输入、管道等专属语义按上述专题取精确契约，不照搬相似控件或其它语言写法。图库引用使用登记的原短名，用户新资源使用导入回执；预览路径/URL不写成资源引用。
- 并发 hash 不符先看当前差异；结果不确定时查询原 operationId，不关闭保护或重放旧快照。缺少能力如实报告，不换写入通道绕过。

## 验证与交付

原生三维场景先查 `hmi_capability_query(widgetType="scene3d")`。相机调整只提交必要叶路径，例如 `scene3d.camera.yaw`，并保存后读回。模型使用项目中已登记的 `assets/3d/<sha256>.glb`。仿真时用 `hmi_runtime_view` 核对 `scene3d.frameReady`、`loadedInstanceCount` 和实际画面。

导入三维模型和预览图时，先查 `hmi_capability_query(operation="scene3d.asset.import")`。用 `hmi_change_apply` 的 `changes` 提交一种或多种资源，每项的 `sourceFile` 是工程里已有的普通相对文件路径。GLB 必须自包含，预览图用 PNG。保存后从 `scene3dAssets[].assetReference` 取实际引用，分别用于 `scene3d.instances[].model`、`scene3d.building` 或 `scene3d.poster`，并保存读回。重复导入同内容时可用 `details.existingScene3DAssets` 返回的引用。图片库导入仍用于普通图片控件素材。

给已有三维设备绑定状态时，可用 `hmi_ui_context`，传 `fieldPaths:{"scene3d":["scene3d.instances"]}` 获取所需字段，并读回真实实例 ID。在 `scene3d.instances` 中只传要改的实例 `id` 和 `statusSource`、`states` 中需要修改的字段。设备状态源用 `sourceType:"deviceVariable"` 和 `deviceVariable` 中已核对的设备 ID、段、地址、类型、长度。每个状态用唯一字符串 `value`、文字 `text` 和颜色 `color`。分开验证保存的绑定与仿真中的 `scene3d.instanceStatuses`，仿真回执包含实例 ID、当前值、状态文字和颜色。

三维相机交互先用 `interactive=true` 启动仿真，待 `scene3d.frameReady` 后对场景控件 ID 使用 `scene3d-zoom-in`、`scene3d-zoom-out`、`scene3d-reset-view` 或 `scene3d-orbit`。旋转传控件内归一化的 `fromX/fromY/toX/toY`。在 `expect.widgets[].scene3dCamera` 中断言所需的 `yaw`、`pitch`、`zoom`，工具等到当前相机和实际渲染帧均匹配。复位读回工程保存的默认视角。

配置三维实例点击动作时，读取 `scene3d.instances` 的真实实例 ID 和已保存的事件 ID。查询 `hmi_capability_query(widgetType="scene3d",domain="interactionV2")` 获取 `interactionV2.propertySchema`，用 `actionIds` 查所需动作参数。使用 `widget.setProperties`，目标为场景控件，`properties["scene3d.instances"]` 只递交 `{id,interactions:{schemaVersion:2,events:[...]}}` 项。新事件包含唯一 `id`、`enabled:true`、`trigger:{type:"click",parameters:{}}` 和 `steps`。新步骤包含唯一 `id`、`actionType`、`parameters` 和 `execution`，遇错停止且无需重试时用 `execution:{onError:"stopEvent",retryCount:0,retryDelayMs:0}`。更新已有事件或步骤沿用其 ID。状态绑定和点击动作可在同一批次的不同变更项中提交。实例事件由点击触发，`event.invoke` 指向页面控件的可调用事件。保存后通过 `hmi_ui_context` 读回该实例的 `interactions`。

提交时每个变更项外层传 `{kind:"widget.setProperties",pageId,widgetId,properties:{"scene3d.instances":[...]}}`，其中 `widgetId` 是场景控件 ID，数组中的 `id` 是设备实例 ID。用 `widgetType:"scene3d"` 查询能力契约。

测试已有的原生三维实例点击动作时，等交互仿真渲染完成，确保目标标签可见，指定场景控件 ID、`operation:"scene3d-click-instance"` 和 `instanceId`。在 `expect.widgets` 中断言动作的实际业务反馈。实例标签不可用时，先查看真实画面，再调整视角。

验证三维模型本体拾取时，用 `hmi_runtime_view` 查看真实画面和场景控件边界，等 `scene3d.meshPickReady`。对场景控件使用 `scene3d-pick-model`，`pickX/pickY` 是从控件左上角起算的 0 到 1 坐标。选取模型表面上无遮挡的像素，避开标签和工具栏。用 `expectedMeshInstanceId` 断言实际拾取的实例 ID，测试背景位置时传 `null`。回执的 `meshPick` 来自渲染端，另在 `expect.widgets` 断言页面或点位反馈。

完整工程先分批保存页面、点位、脚本和导航，再用 `hmi_run_project(operationId, interactive=true)` 一次完成构建和本机启动。独立模拟点位按寄存器宽度留出地址，LW 的 REAL32、INT32、UINT32 各占两个字。用 `hmi_runtime_verify` 合并连续步骤，中间批次传 `capture:false`，最后截实际曲线或导出结果。需要清空运行数据时关闭当前实例，复用同一个 `buildId` 启动 `fresh`。修改源码后才重新构建。验收报告依据实际查询数据、页面状态和导出文件。

产品保持一套原生 DSH：历史、模型设置和压缩由 DSH 管理，未发送草稿与附件由插件保留；候选不冒充已应用或已保存。回复跟随设计器当前语言，否则跟随用户；原始模型分析按用户选择保留，不增加翻译调用。交付简述修改、实际检查和未验证项。
