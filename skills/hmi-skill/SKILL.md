---
name: hmi-skill
description: 创建和修改 TN HMI 组态工程。直接编辑 .tnp、.tui、设备 JSON 和 Lua，支持按钮、PLC 点表、绑定、图库图片与 value、SVG 多列图表、报警、趋势、配方及权限。普通文件编辑无需 MCP。
---

# TN HMI 工程技能

批量加设备、从仪表手册或点表提取地址、按已有点位生成只读监控页，先读[采集配置助手](references/project/acquisition.md)。只生成待确认的表格或工程计划，禁止猜测站号、地址基准和写权限。

独立 DSH 从工程根目录启动。安装一份完整目录到 `.agents/skills/hmi-skill/` 或 `.dsh/skills/hmi-skill/`，下一层直接是 `SKILL.md` 和配套资源，不要多套一层压缩包名。设计器内使用随附版本。第三方工具首次安装、替换完整包或恢复旧版本，参见[离线安装与回退](references/project/skill-installation.md)。

## 按用户指定的阶段交付

用户明确要求「先完成这一步，等我说继续」时，只执行当前阶段。保存、检查并读回后，简短报告结果和待办，立即结束回复。原需求里提到的「继续」和工具返回的成功都不算新授权。收到用户下一条继续指令后，先查本次历史和工程现状，保留期间的手改，从未完成的步骤接着做。没有指定停顿时，直接完成整项需求。

同一轮已取得的文件内容、目录列表和检查结果可直接复用。相同参数无变化时，不循环查询。缺信息时只补查缺项，保存、版本变化或中断后再核对。工程已保存、检查和读回均符合当前阶段时结束本阶段，用自然语言报告结果。

按钮与交互要验证触发结果。先看[事件绑定](references/logic/lua-events.md)。页面 Lua 自动点击回调是 `onClick` 直接拼控件 ID（`bt1` → `onClickbt1`）。其他函数名须显式注册。用 `ui:set` 更新显示，勿编造 `hmi.setValue`。已有交互动作时避免重复绑定。对已授权的离线模拟，在运行端触发并比较前后读数，再触发一次排除重复执行。若仅保存或预览，说明尚未验证交互。

## 选择当前写入通道

1. **独立文件模式**。可写工作区默认走[文件编辑](references/project/external-file-mode.md)，使用常规文件读写即可。按指定 `.tnp` 的 `paths` 定位工程，不从多个入口中猜 `project.tnp`。空工程从 `assets/starter/` 起步。换副本后重读目标并重建计划。按[定向文件读取](references/project/file-mode-retrieval.md)只取目标片段。改属性、建页、增删复制控件、绑定显示值、建设备或复用点组先用 [objects](references/project/objects.md) 查 ID 与关联，单轮用 workflow prepare --operations-file。跨轮目标优先用 [sequence](references/project/objects.md#跨模块目标一次保存) 隔离预演、一次保存和整轮撤销。新控件用 fromStep 和 tempRef 做 bindRead。自然语言整轮修改、多任务协作或自动纠错先用 [workflow](references/project/workflow.md) 的 prepare 固定目标和版本，协调者用 advance 分派、预检、保存、读回和按需构建。按 state 继续，advance 返回 saved 为真才可报告已保存，失败不盲目重试。需求只说用途、名称或跨页关系时，先用 [focus](references/project/file-mode-retrieval.md#自然语言定位与跨页依赖) 定位候选，复核 plan.status，歧义集中确认。跨文件改动用 `hmi.py impact <工程>` 核对影响范围和版本，`audit` 查断链，点位批量改绑先按[引用迁移](references/project/file-mode-retrieval.md#工程引用审计与点位改绑)执行 `relink` 预检，再整轮保存和复查。单目标可选用 `hmi.py inspect` 定位、`trace` 查按钮的动作与反馈、`refs` 反查引用。工程属性、报警和配方在 `.tnp`，设备与点位在设备 JSON，控件与绑定在 `.tui`，行为在同名 `.lua`。
2. **设计器连接**。从可信 `hmi_context` 核对当前工程、页面、选区或草稿，遵守[宿主目标与权限](references/project/designer-connected.md)。普通项目编辑优先用已发布的 `hmi_source`，单控件、页面、点位或运行按需选宿主实际提供的工具。脚本编辑器或单控件事件目标用 `hmi_code_propose` 提供候选，由用户应用和保存。专题路径已知时用 `hmi_skill_read` 读对应的 `hmi-skill://references/...`，不明时用 `hmi_knowledge_query`，再复用命中的 `readRequest`。
3. **三维草稿**。在设计器里创建或修改三维设备、动作、报警灯或动态标签时，用 `hmi_tool_scope` 选 `scene3d`，按[三维草稿](references/project/scene3d-draft.md)读当前版本、一次编辑并回放。保留同一设备、绑定和手改。操作已保存的实例、GLB、相机或拾取时才查[已保存三维场景](references/project/scene3d-saved.md)。

同一源文件每轮只走一个写入通道。只读咨询保持只读。草稿、只读目标、被拒操作和缺失的宿主能力按实际限制处理，不能改用磁盘或另一个通道绕过。下列 `hmi_*` 工具以宿主实际提供为准。

## 按本轮需求取材

只读当前任务对应的入口，涉及同一行的其它操作时再打开相应资料。

| 需求 | 入口 |
|---|---|
| 局部控件、重复布局、截图复刻 | [界面设计与原生默认](references/pages/ui-design.md)、[属性路由](references/pages/property-semantics.md)，重复与分批看[布局](references/pages/layout-and-groups.md)，截图看[复刻快路径](references/pages/screenshot-replication.md) |
| 建页、首页、整页换目录，新增数值、时间、文本输入 | [页面创建](references/pages/creation-fast-path.md)，只改文本看[文本与翻译](references/pages/text-and-translation.md)，只改输入格式看[输入属性](references/pages/property-input.md) |
| 增删、跨页移动或复制控件以及配套脚本 | [结构编辑](references/pages/structural-file-editing.md#控件和回调一起改)，先核对源页、目标页、绑定和回调 |
| 加点、建页、绑定或改属性需要多步协作 | 按 [跨模块目标](references/project/objects.md#跨模块目标一次保存) 组织 sequence 计划。按用户授权执行 advance，回读 saved 和验证状态。 |
| 工程影响、点位替换和批量改绑 | 查 [objects --impact](references/project/objects.md)，核对读写与未确定引用。全工程替换用独立 points.relink 轮次，检查 changeImpact。局部显示用 bindRead。 |
| 批量同类页面、共享模板和单机例外 | 用 objects 查 inheritance，单独一轮 template.sync 保留本机修改。检查 pending 和实际作用范围，见[共享页面](references/project/shared-page-templates.md)，查看[跨批保存与撤销](references/project/external-file-mode.md#跨批记录与整条需求撤销) |
| 闪烁、位移、按条件显隐、管道与连接 | [原生控件动画](references/pages/animations.md)或[管道](references/pages/pipes.md) |
| 按钮、Lua、现场指令和反馈 | [动作与设备读写速查](references/logic/lua-action-quick-start.md)，挂接看[按钮与脚本](references/logic/script-and-button-workflow.md)，检索看 [Lua API](references/logic/lua-api-lookup.md) |
| 选图、换图、多态图、用户或工程图库、创作素材 | [按需查图库](references/pages/picture-search-fast-path.md)，文件模式看[图库命令](references/pages/picture-search-file-mode.md)，新素材看[设计与入库](references/pages/ai-image-authoring.md) |
| 图片值、点位绑定、仪表、SVG 和多列图表 | [数据绑定](references/pages/picture-data-binding.md)，按需查 [SVG 多列契约](references/logic/svg-json-value.md)和[动态图创作](references/pages/dynamic-svg-authoring.md) |
| 新建设备与点位、仿真、型号与接口 | [元数据驱动创建](references/devices/ai-configuration-authoring.md)，已有设备、点位和变量查[文件契约](references/devices/direct-file-authoring.md)或[工程变量](references/project/variables.md) |
| 配方、PID、报警、历史、趋势、定时器、权限和项目设置 | [业务配置](references/logic/business-config-fast-path.md)，按功能选[逻辑专题](references/logic/index.md) |
| Redis、MES、现场或中心历史数据 | [Lua 数据查询](references/logic/data-query-workflows.md)，TouchNet ICE 看[中心 SQL 与实际端点](references/logic/database-actions.md) |
| 工程复核、点位影响、MCGS、WinCC 或威纶通转换情况 | [工程及原生导入报告复核](references/mcp/methods-and-permissions.md#dsh-工程复核) |
| 单行或多行交互、编译、运行和业务验收 | [运行操作与断言](references/verification/runtime-operation-matrix.md)、[本机运行](references/project/dsh-runtime.md)和[业务验收](references/verification/ai-authoring-regression.md) |
| 其它专题 | [已发布能力](references/project/coverage.md)，连接模式可用[MCP 定向检索](references/mcp/index.md) |

## 修改和验收

- 按用户要求提交差量，保留手改、稳定 ID、真实 JSON 类型、未知字段及未请求内容。`.xdp` 是编译产物。几何属性在控件顶层，其余属性在 `props`，地址保留字符串。普通新增沿用原生默认。采用真实工程的点位、设备、页面和控件 ID，缺现场值时先完成确定部分，再集中确认。
- 按实际关联成批保存控件、绑定和同名脚本。编辑按钮沿用实际注册的回调，新按钮的自动点击使用 `onClick` 拼真实控件 ID，同一副作用只执行一次。现场命令点与独立反馈点分别核对，缺反馈时显示“状态待确认”。
- 图片引用使用登记的原短名或导入回执，完整保留图库状态组和 typed preset。单值、状态帧和多列数据分别按素材契约写 `value` 或 `json-value`，保留结构化值和绑定。保存后检查实际图片和输入变化。
- 并发版本不符时重读差异，保留用户修改并只补未完成项。结果不明时查询原 `operationId` 或原批次，不换编号重发、删锁或重放快照。分批保存、请求撤销及跨端接手按所选通道的回执与历史执行。
- 保存后定向读回受影响的属性、绑定、回调和 `layoutReview` / `luaReview`（如有），再选择相应验证。按钮和联动要触发实际控件事件并检查界面或读回值及写入次数。根据证据分别报告静态检查、构建、本机仿真和实机结果。原生 DSH 管理会话历史、模型设置和压缩，插件保留未发送草稿与附件。候选保持候选状态。回复跟随设计器或用户语言，模型分析按其选择保留。

## 其他业务专题

- [自定义登录、清空、退出](references/logic/custom-login-page.md)及[本地用户、角色与权限](references/logic/security.md)。
- [报警与操作证据对齐](references/logic/operation-records.md)，[视频与视觉推理](references/pages/property-inference-video.md)，[云端范例工程](references/project/cloud-examples.md)。
