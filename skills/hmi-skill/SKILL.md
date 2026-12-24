---
name: hmi-skill
description: 创建和修改 TN HMI 组态工程。直接编辑 .tnp、.tui、设备 JSON 和 Lua，支持按钮、PLC 点表、绑定、图库图片与 value、SVG 多列图表、报警、趋势、配方及权限。按通讯手册优先配置内置协议，未覆盖时编写 custom_lua 脚本并配置。普通文件编辑无需 MCP。
---

# TN HMI 工程技能

**从零创建多页工程**。先读[多页最短路径](references/pages/creation-fast-path.md)前 15 行，立即落盘工程骨架。先决定各页职责和切页路径，确定共享点表、统一计时入口和页面局部状态。切页再回来应保持累计量、报警和趋势，不重复初始化或重复推进；见[页面生命周期](references/pages/lifecycle.md)。先落盘，再按需查单个控件。DSH 的 PowerShell 直接执行 Python 命令，避免管道、2>&1 或重定向触发命名管道拒绝；在 Python 内筛选后只打印摘要。

**内置 DSH 成组读数**。只需在空白区域新增多项只读数值时，先用 hmi_context 核对当前页。用户已确认完整读取地址时直接复用，缺少才用 hmi_source 查点。单独调用 `hmi_tool_scope {"mode":"pages"}`，等工具切换后用一次 `hmi_change_apply` 提交 operationId、changes:[] 和 metricGrid，按行填入每项的 ref、title 和 binding。无需切 assets、读示例、写脚本或再绑一次。已有控件和特殊布局按原需求编辑。

**新建页面先设计，再查控件**。除用户明确要求复刻、沿用模板或指定布局外，示例只说明控件用法。即使任务和示例同名，也从空的 widgets 列表建立新页。先根据使用者要判断和操作的内容，列出设备、工艺连接、关键读数与动作。比较两种布置，选工艺路径清晰、遮挡更少的一种，确定主视区、读数区、操作区和独立配色。保留已有工程的人工修改、公共导航以及现场指定的工艺和位置。

**新建二维组态页**先按本工程梳理设备、流向、读数、反馈和动作，见[自动布局和局部组合](references/pages/page-compose.md)。文件模式多台设备先用 `python scripts/picture_lookup.py candidates 设备词1 设备词2` 一次查短名和用途。优先用 `page_builder.py create --compose` 的 design 按工艺关系排布。离散工序用 stages，流体配管用 rows，精确布局用 parts 和 routes。内置 DSH 混合控件可按已公布的 autoLayout 在空区域按权重排布。内置 DSH 若已提供 `hmi_change_apply.metricGrid`，成组数值用它和已核实的读取参数。由本地生成标签、文本 LCD、原生管段、弯头与只读反馈。通用控件继续用 widgets，旧页保持原更新方式。按本轮输出余量分段，选型只运行一次 `python scripts/catalog.py controls show-many label button lcd --brief`，生成器直接从技能根目录按 defaultsFile 读取完整默认值，失败只修有问题的局部。

1. 有文件编辑权限时先落盘小型生成脚本，按骨架、设备、管线、交互分段写入。复杂页用函数复用原生属性，由本地脚本序列化，禁止一次手写整页 JSON。续作只补缺失文件和段落，已有点表、Lua、图库核验结果直接复用。
2. 只按控件查用法，`python scripts/example_brief.py 目录名 页名 --id 控件ID --pattern`。可取单个控件的原生属性、图库短名、接管方向和必要函数。禁止以范例页面为底稿、复制整个 widgets 数组或批量沿用原坐标和连接表。
3. 图库查询用 `python scripts/picture_lookup.py search "循环泵" --kind picture --limit 2 --brief`（上限 5）。已有系统图库短名时直接用工程 check 核验，缺图再查。不要为同一控件反复枚举参考页或图库。
4. 工艺图先按当前业务规划主设备和支路落位，按 `--pattern` 返回的 localGeometry 等比换算设备管口和液位窗（[计算规则](references/pages/pipes.md)），再独立计算每段 pipe、弯头、三通及双向连接。只复用元件规格和局部接头做法。不靠平移缩放、换色改标题、调换标签制造差异，也不要为了不同而虚构设备或改变真实流向。
5. 从零生成的工程交付前必须运行 `python scripts/hmi.py check 工程目录 --new-design`。有 rectFillReview 时检查矩形 fill.color 与文字对比度。出现 layoutReview 时重新设计主体并复查。有 joinReview 时纠正隔空连接，不跨阀门或设备直连。有 portReview 时逐个对照运行图处理管口，不能仅以 success 为准。已指定模板、已有工程修改使用普通 check，保留用户布局。

**复用控件**。先从[控件用途目录](references/pages/control-uses.md)按需取例。复用前从当前工程点表列出“用途 → 点名 → 实际读地址”，写完反查保存的每个 readDevice 和 Lua 地址。负载、启停请求、运行反馈要分别核对。仅新增页面时移除例页导航与高亮，核对 target.ref 为空。运行时用命令与反馈不同、各读数不相同的两组数据验收，检查遮挡、单位与无样本提示。

**设备与管路**。设备名放在图片外的留白区，按控件矩形核对底座、管线、标注和文字间距。独立单泵 LOCAL 演示参考 [压差动态脚本](assets/examples/control-pages/pages/fieldalarm.lua) 的 `updateDemoDP`，按反馈升压，手停或跳闸后逐步卸压，复位保持停机。验证启动、停泵、恢复、重启的连续读数。实测点只读，静压和并联管网另按实际工况处理。

**现场报警**。先查 `controls search "现场报警"`。现场报警条自带消音、翻页、确认和报警中心，查命中示例的事件片段及设备关联即可，不用遍历 Lua API、图库或所有工程页。列表另查“报警列表”。组合需求分控件短语查询。

**按控件查例**。在用户当前工程内按需组合[独立页面中的控件](assets/examples/control-pages/README.md)，不为查例另建工程，不复制示例点表、初始化写入和测试操作。用户说的是任务时先看[按数据和操作选图](references/pages/visual-selection.md)，文件模式可运行 `python scripts/catalog.py controls search "水泵能耗排名"`。命中 exampleRef 时按 example、page、id 读取单个控件，例如 `python scripts/example_brief.py control-pages quality --id rank --pattern`。每页突出主控件，默认仅移植所需图、读写及必要操作，不复制整屏导航、汇总或装饰。设计稿只作参考，最终用运行截图核对。

**文件模式复用示例**。先在技能目录运行 `python scripts/example_brief.py svg-selector physical_4 --id selector` 或 `python scripts/example_brief.py energy-share share --type pie-chart pie3d-chart`。不知控件 ID 时用 `python scripts/example_brief.py process-trends-dark detail --pattern` 查询类型和代表 ID，再加 --type 或 --id 取用法。按需用 `--offset` 续取 nextOffset。只把摘要送入对话，在本地按 widgetId 取单个控件的属性、图组，独立设置位置、ID、点位和事件。多页先保存骨架和导航，再逐页补逻辑。避免打印整页、长数组或 Base64。

**跨页检查**。原生按钮的跳页属性是 `props["target.type"]="page"`、`props["target.ref"]=目标页ID`、`props["target.openMode"]="replace"`（替换打开时）。复用时覆盖原有扁平键，不能另加嵌套的 `props.target`。只改确认用于跳页的按钮，不要把其他控件的空引用补成当前页。逐个核对真实目标，文件模式运行 `python scripts/hmi.py audit <工程目录>` 排查断链。构建成功后还要测切页返回、读数保持、操作后点位与图形一致。页面整体移动时同步检查 Lua 内的绝对坐标。复用仪表时同时核对 SVG 的 tn-text、单位与绑定。按[值与异常](references/logic/lua-values-and-errors.md)解析 BOOL 回读，区分零档与停机，手动和自动模式均需实测启停并独立核对反馈。

**内置 DSH 查选型和示例**。仅需查选型、图库或文档时用 `hmi_tool_scope` 选 `assets`（已有工具则跳过），用 `hmi_skill_read` 读文档，例如 `{"files":[{"uri":"hmi-skill://references/pages/control-choices.md"}]}`。同样可读 `assets/examples/` 下的 README、.tui 和 .lua。纯选型无需读当前工程。不要把技能路径传给 `hmi_source`，也不要请求 PNG、脚本目录或 `assets/ui-style/` 索引。按说明中的短名用 `hmi_picture_query` 确认图库。

**开关与反馈分开选**。切换式开关直接用内置 `switch-gauge`，不搜图片。实体按钮、机械选择器与拨码优先查[多状态 SVG 选型](references/pages/control-choices.md)。先分控制与只读反馈，再按结构、平面或实体、档位或独立位数选。指示灯、信号塔、限位和急停反馈默认只读，不绑定控制动作。见[分档工程](assets/examples/svg-selector/README.md)。

**图表与背景成套选**。密集趋势优先 BCG，少量概览可用图库 SVG。平面和三维饼图都用 BCG，默认在扇区内用无底框小字标注名称与数值。查[图表配色](references/pages/chart-styles.md)和[同页饼图示例](assets/examples/energy-share/README.md)。仅生成用户所需图种，示例的内置主题不作为目标色。

**新建显示控件**。仪表盘优先系统图库 `00_常用/06_仪表盘` 的动态 SVG，用 `picture` 绑定真实读数，先核对单位和量程。见[可运行的三表示例](assets/examples/svg-gauge-panel/README.md)。新建罐、釜、料斗优先系统图库 `03_容器` 中支持 `value` 的金属或剖面 SVG，按[14 款优先构型与液位选型](references/pages/picture-data-binding.md#容器液位选型)查短名并核实图形变化。普通读数用 `lcd` 的 `displayStyle:"text"`，底色随面板，标题与单位清晰可读。运行、报警位用 `bit_lamp` 配状态文字，输入用 `edit`。保留用户明确指定的控件和已有样式。

**内置 DSH 实作**。授权生成多页工程时，先确认工程可写并保存第一批页面或本地点，按当前页逐步补齐。选型先读短说明，避免连续翻读多个完整 .tui（含大量默认属性和样本）。BCG、SVG 曲线、饼图的精简字段见[图表配色](references/pages/chart-styles.md)。需要逻辑时只读对应 .lua。续读仅传返回的 cursor，不混传 files，不编造哈希。若宿主明确判为只读，停止写入，说明原因并请用户用肯定句明确要求“创建并保存工程”；不重复尝试写入。

先定向查缺项，再做最小差量。只读当前任务对应的章节，复用同版本结果。查多种控件优先 `python scripts/authoring_context.py --tasks add-control --controls switch-gauge thermo edit`，只补查要写的属性。结果有 `paged:true` 时按需用原参数加 `--cursor <nextCursor>` 续读，不能把一页当全量。

**大任务和中断**。点表、模板和 Base64 在本地处理。逐个写短模块或小批操作，写完检查并记录进度，不一次生成整套脚本。遇到 `max_output_tokens`、压缩或“继续”，先核对上一次写入。生成器用 `draft_parts.py`，工程文件流程用 `hmi.py resume <工程> --work-dir <原目录>`，宿主查原操作回执。只补未完成项，反复超限就缩小分片。大批量用 sequence 或 workflow 的 `--brief` 精简回执，保留写入风险和复核项。见[分批与恢复](references/project/bounded-io.md)。

收到仪器通讯手册、协议或报文时，[先核对内置驱动](references/devices/custom-lua.md)（任务 `write-custom-lua`）。已支持的协议直接配置标准设备、接口和点表，不写 Lua。仅在标准驱动不覆盖时生成 custom_lua 并配置。新设备停用，默认只读。不连接设备、不执行采集、不下发命令、不部署。

批量加设备、从手册提取地址或生成只读监控页先看[采集助手](references/project/acquisition.md)。只生成待确认清单或计划，不猜站号、地址基准和写权限。

独立 DSH 从工程根目录启动，完整技能放在 `.agents/skills/hmi-skill/` 或 `.dsh/skills/hmi-skill/`，下一层直接是 `SKILL.md`。设计器用内置版。见[离线安装与回退](references/project/skill-installation.md)。

## 按用户指定的阶段交付

明确要求分阶段时，当前阶段保存、检查、读回后简报并停止，等用户新指令。原需求里的“继续”和工具成功不算授权。未要求停顿时按授权连续完成。中断、版本变化和保存后重查受影响项。

按钮查[事件绑定](references/logic/lua-events.md)。自动点击用 `onClick` 拼真实 ID（`bt1` → `onClickbt1`），其他函数名显式注册。用 `ui:set` 更新显示。授权离线模拟时触发两次检查反馈和有无重复执行。

## 选择当前写入通道

一句话建三维场景、按照片精修单件、布局图配 Excel 或分区生成，先看[三维场景生成](references/project/scene-generation.md)。少量多角度照片需要分件编辑时，用该文档的 freeform 观察记录和 `--reconstruct --components`，从侧面核对重复件。扫描顶面缺失时仅在有闭合证据的区段使用 `--closed-top`。同一设备有连续环拍时按该文档的摄影测量流程加 `--scan 设备目录`，检查实际采纳与退回原因。新建时默认用 `scene-create --reconstruct`，按编号复用 CAD 导出件或图库，缺少模型时做本地深度融合并逐台择优。已有逐轮任务或用户明确要求视觉模型分轮复选时才用 `scene-iteration`。普通快速生成用 `scene-create`。单件用 `scene-photo`，已有模型映射用 `scene-sources` 和 `scene-compose`，比较改动用 `scene-review`。重建历史动作时用 [scene-replay --timeline](references/project/scene-replay.md)。

1. **独立文件**。按指定 `.tnp` 的 `paths` 定位，空工程从 `assets/starter/` 起步，换副本重建计划。需求模糊先用 [focus](references/project/file-mode-retrieval.md#自然语言定位与跨页依赖) 查候选与 plan.status。用 [objects](references/project/objects.md) 查 ID 和可写字段，单轮走 `workflow prepare --operations-file`，跨轮用 [sequence](references/project/objects.md#跨模块目标一次保存) 预演、保存与整轮撤销。自然语言目标或多人协作用 [workflow](references/project/workflow.md) 固定版本，协调者执行 advance，核对 state 与 saved。跨文件先 impact、audit，批量改绑先 [relink 预检](references/project/file-mode-retrieval.md#工程引用审计与点位改绑)。见[文件编辑](references/project/external-file-mode.md)。
2. **设计器连接**。用 `hmi_context` 核对[目标和权限](references/project/designer-connected.md)。一般工程编辑优先 `hmi_source`。脚本编辑器和单控件事件用 `hmi_code_propose` 提交候选，由用户应用。已知路径用 `hmi_skill_read`，否则用 `hmi_knowledge_query` 返回的 readRequest。
3. **三维草稿**。用 `hmi_tool_scope` 选 `scene3d`，按[三维草稿](references/project/scene3d-draft.md)读取、编辑、回放，保留绑定和手改。操作已保存实例、GLB、相机或拾取才查[已保存三维场景](references/project/scene3d-saved.md)。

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
