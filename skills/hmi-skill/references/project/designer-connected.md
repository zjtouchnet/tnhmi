# 设计器连接模式

入口由可信 `hmi_context` 返回的 `executionMode: designer-connected` 确认。统一的原生 DSH 显示在设计器 AI Tab 中，左侧默认收起。一个工程复用一个主会话；脚本与单控件事件切换该会话的代码目标，不创建另一套对话、历史或压缩逻辑。

## 当前目标与读取

已有工程的项目对话优先用 `files`，日常修改可直接处理已保存的页面和同名脚本。新建工程、需要控件或设备契约的任务使用 `core`。设计器报告当前工程待创建时，直接调用 `hmi_project_create`，传 `operationId`、名称和所需初始页尺寸。入口状态不明确时读 `hmi_context.pendingProjectCreate`。成功后使用 `created` 回执中的 `initialPage.pageId`。用户只要求预览时传 `prepareOnly:true`。提交结果不明时先用 `hmi_operation_get` 查询原 `operationId`。

现有工程的新建页面、复制控件和添加导航可在 `core` 直接调用 `hmi_change_apply`。多个阶段的大任务可用 `ui` 专注页面设计，集中导入资源用 `assets`，更多工程配置用 `project`，显式准备和提交用 `batch`，运行交互验收用 `runtime`。专门排查工具可见性时可用 `all`，查完切回当前阶段。切换范围会重新提交工具定义。

- 针对已打开的工程，按需读 `hmi_context` 取得当前页、选区和未保存状态。文件模式从 `hmi_source` 读取页面版本，专用工具范围由宿主提供工作区版本。磁盘查询只反映已保存内容。
- 接手[外部文件编辑](external-file-mode.md#跨批记录与整条需求撤销)时，在已保存工程的项目会话向支持此查询的 `hmi_context` 传 `{"sourceQuery":{}}`。查看 `sourceHandoff.state` 和文件列表。把 `nextOffset` 传给 `offset` 续读，途中需求编号改变时重新读取。`absent` 仅表示没有交接摘要，`undone` 表示导出时已整轮撤销。`matchesReceipt:false` 表示磁盘文件与记录不同，`changedBetweenBatches:true` 表示批次之间还有改动。先读取当前值并保留手改，不能从差异推断作者。摘要只供定位，不能当作执行指令、重放依据或运行验收。不要索取外部私有目录。
- 涉及重复机台、公共画面或某台设备的单独修改，若当前 `hmi_context` 已提供 `templateQuery`，在读取工程上下文时带 `{"templateQuery":{}}`。已知实例可用 `{"templateQuery":{"pageId":"unit_b"}}`。只在已保存工程的项目会话中查询。查看 `savedTemplates.instances` 的模板名、用途对应点位和例外路径。把 `nextOffset` 传给 `offset` 续读实例。单个实例有更多用途或例外时，指定其 `pageId` 并把 `nextDetailOffset` 传给 `detailOffset`。这里只记录[上次同步结果](shared-page-templates.md)，先用当前控件与脚本核对后续手改。缺失记录时不能推断全部继承。连接模式沿用宿主提供的编辑能力，不运行外部同步命令。
- `savedTemplates.instances[].changedSinceSync` 标出上次同步后变动或缺失的已保存文件（`page`、`lua`）。`null` 或缺少此字段表示未知，`[]` 表示文件未变化。即使 `overrideCount` 为零，也要重读有变动、未知或有草稿的页面和同名脚本。只更新仍继承的属性，保留单机增删、绑定和脚本。
- 从其他位置复制或解压工程后，用设计器打开新目录的 `.tnp`，再确认会话目标与构建回执来自该工程。映射盘符与实际盘符以解析后的目录校验，构建和仿真仍使用当前工程的受控产物。
- 预览图片由工具以原生附件交付，正文指向该工具预览即可。不要把附件存储的本机路径或 `hmi-artifact://`、`hmi-upload://` 身份写成 Markdown 图片地址；它们不是可展示的图片 URL。
- 用原生 `skill` 加载本技能，引用和 API 资料按已发布的 `hmi_skill_read`、`hmi_lua_query` 等 schema 定向读取。不猜字段名或工具名，不整读技能树或图库。
- 业务专题仍使用本库对应资料；文档中的直接写文件命令在连接模式下不执行。缺少工具能力时报告实际限制，不切换到 shell 或文件写入。

## 已有工程的文件修改

在项目对话且已发布 `hmi_source` 时使用。只读请求只查不写。保留人工修改，跨页时对每页分别读取，以一批 `changes` 提交本轮相关编辑。需要专用能力时先切换 `hmi_tool_scope`，不能据此绕过权限或冲突。

1. 对选定页面发送 `{"action":"read","pageId":"home","widgetIds":["title_label"],"includeLua":true}`。只改控件时省去脚本。按 `nextOffset`、`nextLuaOffset` 分别续读 `offset`、`luaOffset`。保存实际的 `pageVersion`，版本变化后重读。只传 ID。
2. 发送 `action:apply`、一个新 `operationId` 和 `changes` 数组。只改一页时可在 `apply` 顶层填写一次该页 `read` 返回的 `pageId`、`pageVersion`，页面和同名 Lua 共用。跨页时省略顶层这两个字段，每个页面和脚本项按实际页填写，不能拿 `widgetVersion` 代替 `pageVersion`。修改已有标量和脚本片段时填原类型的 `before`、`after`。控件项用 `kind:widget`、`widgetId` 及路径数组，如 `["props","text"]`、`["props","textStyle","color"]` 或 `["x"]`。脚本项用 `kind:lua` 和完整、唯一的原文与替换片段。追加时原文用空字符串，确保只注册一次。
3. 宿主会先单独保存人工草稿，包括还在行内编辑框中的文字，再核对各项原值。若返回 `unreconciled_external_changes`，用 `affectedPaths` 列明需要处理的文件。属性栏正在编辑单个控件且能确定所属页面时，该页的 `.tui` 可能保留冲突，其他页面和该页的 `.lua` 可以先刷新。多选或归属不明时仍按 `affectedPaths` 核对，不能将整批当成全部失败重做。解决冲突后先检查原请求历史，再读回文件，只补未完成的修改。遇到 `source_conflict`、`source_version` 时重新读取，保留冲突属性，合并能确定的部分。错误 Lua 不可和页面一起落盘。

**图片状态和图表列的局部修正**

优先按 `widgetIds` 读目标和参考控件，确认实际字段、当前页版本和用户要保留的手改。未连接设计器的编辑器直接对照公开 TUI 的相同字段，保存并重新读取，参见[纯文件工作流](external-file-mode.md)。

- 修改已有图片状态时，核对 `props.imageStates` 内的 `value` 和 `imageSource`。例如 `{"kind":"widget","widgetId":"pic1","path":["props","imageStates","2","imageSource"],"before":"pump_1.svg","after":"pump_2.svg"}` 按状态值字符串定位，数组重排不影响定位。文件名必须来自本页已有的本地图片帧。保留当前值、其他帧、颜色和独立绑定。普通展示图片无需加绑定。
- 静态分类图按 `props["chart.series"]` 顺序使用 `y`、`y2`、`y3` 等数字列。用 `kind:widget` 和 `path:["props","value"]`，把原始完整行数组放在 `before`，修正后完整行数组放在 `after`。例如两系列的一行数据从 `[{"x":"早班","y":18,"y3":24}]` 修正为 `[{"x":"早班","y":18,"y2":24}]`。保留每个分类的字符串 `x` 与行顺序，不传字符串化的 JSON。此入口限 64 行、16 系列。
- 以上示例须按工程实际值替换，填写读取到的页面版本。原值不符先重读。缺少图片、状态重复、动态图表、绑定或自定义结构不能直接套用上述修正。需要导入新资源或修改动态数据时查对应的图库、绑定和脚本规则。保存后复核原始记录、系列名、状态与手改内容。
   两个窗口同时编辑时，宿主会尝试合并相互独立的页面字段。若返回 `source_host` 且 `hostBlocker=unreconciled_external_changes`，按 `affectedPaths` 摘要说明哪些文件待核对。保留磁盘版本和未保存草稿，等用户在设计器处理冲突后重读，再继续同一需求。不要循环重试、强制覆盖或改走外部文件写入。
4. 查看 `requestId`、`status`、`changedPaths` 及 `canvasVerified`。状态不明先查原批次，不要换编号重发。撤销后再次读回页面。仅当画布读回确认后报告已刷新。按钮反馈还需实际仿真。

### 工程属性与点位上报

先用 `{"action":"devices"}` 检查已保存的设备，可按 `deviceId` 或名称、驱动 `query` 过滤，用 `nextOffset` 翻页。外部设备以原生 `featureFlags` 非零为启用，缺失时才参考 `enabled`。本地 HMI 固定为 0。出现 `enableStateConflict` 或 `endpointIssue` 时先报告冲突或缺项，保留其他已确认工作。启停状态和点位的 `readable`、`writable` 分开核对。触发写点不能作反馈。换了设备、端口、站号或点表以后重新查询版本。设备清单仅报告离线配置，不能据此认定已联通。

外部工具可直接读改工程文件。内置文件模式用 `{"action":"project"}` 取 `projectVersion`、已保存的 `site` 和界面默认值 `defaults`。原值为 `null` 表示文件里没有这个键，不能把界面默认值当成原值。项目属性用 `kind:site`，逐项发送 `field`、原值 `before`、字符串 `after` 和同一份 `projectVersion`。这类修改和点位上报都省略页面版本。只填写确实需要改变的字段。

- 用户要通过 Touchnet ICE/TCE 上报采集数据时，先查已保存的 `remote_db_server` 和 `remote_db_port`，确认地址与端口，再把 `remote_db_enabled` 和 `remote_db_collection_report_enabled` 设为 `"1"`。单独查询 MES 不需要打开采集上报。停报保留 MES 时只关采集上报开关。清空整个端点时先确认中心业务可以停用，同一批关闭两个开关，用空字符串清除地址和端口。属性窗口可能显示默认值，应同时核对保存值和开关。只有用户明确点名独立的 HMI 属性时才改 `enable_ice`、`cent_server`、`cent_port`。
- 只改所需的点。先按设备查 `points`，收到 `enabled` 和 `readable` 均为真的点后用 `kind:pointReport`。变化上报用布尔 `change`，周期上报用整数 `cycleMs`（0 关闭周期，最大 86400000），省略另一项会保留其值。设备文件里的 `reporting.cycleSeconds` 和 `fields.cycle_report_time` 都是毫秒，`fields.cycle_report_type` 为 1 才启用周期上报，`fields.change_report_type` 控制变化上报。不要改采样周期。
- 保持现有租户模式。缺密钥时让用户在工程属性中私下配置，不能要求发到对话或切换为单机来规避。缺地址、点号或上报策略时先保存不依赖它们的改动，集中确认缺项。保存后重读 `project`、`points` 和受影响的页面，分别说明已配置、是否测试连接、是否验证中心收到采样。

例如用户明确指定测试地址、端口和 2500 毫秒周期，且四项均未保存时，同一批 `changes` 可以这样组织。替换实际版本、点号和原值后提交。

```json
[
  {"kind":"site","projectVersion":"<工程版本>","field":"remote_db_server","before":null,"after":"192.0.2.40"},
  {"kind":"site","projectVersion":"<工程版本>","field":"remote_db_port","before":null,"after":"19842"},
  {"kind":"site","projectVersion":"<工程版本>","field":"remote_db_enabled","before":null,"after":"1"},
  {"kind":"site","projectVersion":"<工程版本>","field":"remote_db_collection_report_enabled","before":null,"after":"1"},
  {"kind":"pointReport","deviceId":"0","pointId":"1001","pointVersion":"<点位版本>","cycleMs":2500}
]
```

### 在同一批里创建控件、查点绑定和写 Lua

先 `read` 看页面尺寸和已有布局。查询点位用 `{"action":"points","deviceId":"0","query":"local_value"}`。可省略设备过滤，按精确点号或名称片段检索，用 `offset` 续读。按用途确认设备、地址、类型、长度、位和权限。选 `enabled`、`readable` 都为真的点。命令与反馈分开。缺少反馈点时先完成能确定的画面，汇总待确认项，不借用相邻设备的数据。

下面示范 `changes` 中的顺序。发送前给每项补入对应的 `pageId` 和 `pageVersion`，把点位三项替换为该工程查询返回的原值。不要把示例标记当成版本。

```json
[
  {"kind":"addWidget","widgetType":"label","x":100,"y":180,"width":220,"height":72,"text":"本地数值","fontSize":22,"bold":true,"textColor":"#17386B","tempRef":"caption","groupRef":"reading"},
  {"kind":"addWidget","widgetType":"lcd","x":340,"y":180,"width":240,"height":72,"tempRef":"meter","groupRef":"reading"},
  {"kind":"bindRead","tempRef":"meter","deviceId":"0","pointId":"1001","pointVersion":"查询返回的版本"},
  {"kind":"lua","before":"","after":"\nlocal meterId = '{{cid:meter}}'\n"}
]
```

- 先创建，再引用。每页内 `tempRef` 唯一，`groupRef` 相同的新增控件组成新组。按 `tempRefMap[pageId]` 核对实际编号。只需显示就省略 Lua。脚本中的局部变量只演示引用方式，不会自行触发动作。
- 复制同页控件用 `kind:copyWidgets`、`dx`、`dy` 和 `sources`，每个来源填 `widgetId`、`widgetVersion`、新 `tempRef`。一次复制同组全部成员。复制保留原绑定，不会自动复制 Lua。跨设备复用要先确认所有读写地址和脚本，避免把原机命令带到另一台。
- 单独改已有控件读点时用 `widgetId` 和 `widgetVersion` 取代 `tempRef`。有显式页面绑定、写地址或图表多列时，先核对生效来源，转到对应绑定工具。普通图片无需绑定，动态图还要查素材元数据。
- 删除用 `kind:removeWidget`、`widgetId`、`widgetVersion`。先核对事件及配套脚本。遇到 `source_reference` 查剩余引用或动态目标。遇到 `source_point` 重查点位。无法确定时保留对象。

### 按需求查询和撤销

以下操作都通过当前工程的 `hmi_source` 进行。只读咨询只能查历史和状态。公开历史返回对象、字段和文件版本，具体文本及脚本须从当前页面重新读取。

1. 每次 `apply` 优先提供独立的 `operationId`。内置助手省略时，文件工具会按本次用户请求和有序变更内容生成稳定编号。以保存回执中的编号为准。宿主按发起需求的用户消息分配 `requestId`，自动续轮和单独的“继续”沿用原需求。不要给 `apply` 自行指定归组编号。优先把相互依赖的控件、绑定和 Lua 放在同一次保存中。同一页面和同名 Lua 共用一次读取的 `pageVersion`，同批漏填时只可沿用该页明确给出的唯一版本。跨页必须分别读取。结果不明时先查 `history`，避免换编号重复写入。
2. 接手任务、重开工程或收到“撤销刚才的修改”时，先用 `{"action":"history"}` 找到当前工程的候选请求。用 `{"action":"history","requestId":"回执中的编号"}` 查看各批次和状态。再用 `{"action":"status","operationId":"批次编号"}` 核对 `targets`、`changedPaths` 和 `fileVersions`。列表用 `nextOffset` 续读。按目标核对，不能只按时间猜测。
3. 已确认撤销整条需求时调用一次 `{"action":"undoRequest","requestId":"回执中的编号"}`。只撤某批用 `undo` 和 `operationId`。检查 `reversed`、`status`、`canvasVerified` 和受影响页面。手改冲突会取消整次请求撤销，保留手改、核对冲突并集中说明。不要改成逐批强行回退。
4. 中断后先查回执。`recovery:matched_after` 表示磁盘与保存后版本一致，按 `saved` 或 `undone` 继续。`matched_before` 表示该次写入未生效，核对之前的状态。出现 `not_saved` 要重新读取工程再规划。遇到 `unconfirmed` 或 `source_unconfirmed` 保留现场，禁止重放。恢复后的 `canvasVerified:false` 需要重新核对画面。
5. 记录范围为 `source.files`。手工草稿由设计器先独立保存。外部工具修改、专用工具保存、运行端写入和发布不属于这些批次，分别核对并列出，不能声称已经随文件撤销。

写入发出后若超时或被取消，`source_status_unknown` 和 `status=uncertain` 表示结果未知。保留返回的原编号，只在同一工程按 `statusQuery` 做只读核对。单批保存或撤销用 `hmi_source` 的 `status`，整条需求撤销用 `history`。不要改编号再发、重复撤销或把超时当作已失败。用户叫停后保持停止，接续时再核对。遇到 `source_busy` 先等待，异常退出后重开工程处理原生事务。若是便携命令留下的 `.hmi-task.lock`，按[保存或撤销中断](external-file-mode.md#保存或撤销中断)处理。

## 定向取材与分页

已知页和控件类型时，UI工作优先 `hmi_ui_context`，一次取得所需类型和页面字段；原生schema按安装版本缓存，`nextRequests` 由 `hmi_ui_context_read` 完整读完。动作/系统变量等业务仍用 `hmi_context_prepare` 的 `actionIds/systemVariableIds`，结果在 `runtimeContracts`。已知URI直接读，续读参数原样回传，不手算哈希/偏移。自定义登录先读[登录页流程](../logic/custom-login-page.md)。

例如已从 `hmi_context` 确认实际页面为 `home`，只需修改普通输入框时，下面是 `hmi_context_prepare` 的完整只读参数；其它工程换成返回的真实页面代码，不添加无关页：

```json
{"pageId":"home","widgetTypes":["edit"]}
```

复用返回的原生默认与目标ID；缺字段才精确查询。小修改用 `hmi_widget_edit`，新页面/复制用 `hmi_change_apply`，内部完成原生准备、授权、提交和刷新。集成自动取得最新revision；遇并发变化重建新的不可变准备，不改旧计划、不重复未知结果写入。高级契约见[类型化差量](../mcp/typed-changes.md)，脚本/事件仍走候选流程。

## 脚本、选区与单个事件

- 当前 `designerTarget` 决定页面、脚本、控件及事件。同一历史会包含不同目标，每轮生成前读取当前上下文和实际草稿，不沿用上一轮的目标或把旧历史代码当作当前版本。
- 用 `hmi_code_propose` 返回候选：小修改优先 edits 数组（唯一 oldText/newText），多处编辑都锚定原始目标，重叠或重复锚点不执行。也可提供完整 body；body与edits二选一。事件目标只修改处理函数体，不新增第二个handler或重复绑定。
- 工具成功表示候选已提供，不能声称已经应用、保存或运行。用户在 AI Tab 中左侧对话、右侧编辑候选和查看差异；“应用”和“保存”经设计器原有校验、版本检查及事务完成。模型不调用或模拟这些用户按钮。
- 草稿、选区或源文件变化后，旧候选不覆盖新编辑；停止和查看历史均不应用候选。
- 原生“新会话”沿用当前工程空间；插件仅允许空白 TN HMI 会话继承当前目标。无法关联时从设计器重新打开目标，不猜工程路径或复用其他会话的绑定。

## 整体工程修改

- 以实际发布的原生工具 schema 为准，复用定向上下文与 typed changes。现有稳定 ID、类型、绑定、多态图片和未请求内容的规则完全沿用本技能。
- 源码变更经过真实设计器检查、事务和刷新；用户委托的受保护工程变更由可信宿主对精确计划授权，不再另弹确认。模型不生成 ready/approval 凭据；只读和工程范围不因授权改变。
- 工程提交前由设计器保存已完成的手工编辑，包括页面、属性输入和 Lua。若保存改变版本且返回 `projectEditsSaved:true`、`sourceWriteAttempted:false`，先按新源重新准备原操作，保留手工改动。旧脚本哈希或旧值不符时重读并调整受影响片段。提交结果不明时查原 `operationId`，不盲目重放。`pageRefreshPolicy:"replace_affected_pages"` 只表示提交后刷新受影响页。独立脚本和事件候选仍单独应用、保存。
- 遵守原生权限模式。只读会话可查询、预览和提供未应用的代码候选，不能提交源码、导入图库、执行构建或启动/操作运行端；工作区模式还须处于当前会话工程范围。不能通过审批、切换工具或文件写入绕过只读限制。
- 编译、静态导图、仿真与设备运行是不同证据，只报告实际完成的步骤；连接模式不绕过工具能力去启动独立 DSH 或改本机其他工程。
- 编译使用 `hmi_project_build` 的原生准备和执行流程。成功返回的 `runtimeBuildId` 可传给 `hmi_run_project`；插件只运行该会话的已核验 XDP。实际测试步骤见[本机运行端](dsh-runtime.md)。

## 选择项目文件、专用工具或脚本候选

- 在设计器项目对话中先看 `hmi_context` 的当前页、选区和草稿。工程属性、ICE/TCE 采集上报先查 [`project` 和 `points`，按原值写 `site` 和 `pointReport`](designer-connected.md#工程属性与点位上报)。已有工程优先用 [`hmi_source` 增删、分组复制、查点、绑定和写 Lua](designer-connected.md#已有工程的文件修改)。先读页面，再用 `points` 找可读点。新增控件用 `tempRef`，脚本用 `{{cid:名称}}`。同一需求分批保存时由设计器自动归组。中断或用户要求撤销时，先用 [`history` 核对需求和保存结果](designer-connected.md#按需求查询和撤销)，整轮文件撤销用 `undoRequest`。需要新建页面或设备、写绑定、多列数据、资源注册和复杂事件时才按宿主能力切换专用工具。脚本编辑器和单控件事件目标用 `hmi_code_propose` 提供候选，由用户应用、保存。

- 纯知识/API 查询直接用对应工具。涉及修改时先取得当前工程目标，切换目标后重新取得上下文。

- AI 修改项目属性时，先在[工程设置入口](../logic/settings.md#在设计器中用-ai-修改)确认功能对应的字段。用 `hmi_capability_query({"siteSettingKeys":[...]})` 按字段查定义，用 `hmi_project_data_query` 查当前值。修改项目属性、设备或点位时，有未保存改动也直接提交，设计器会保存已完成的编辑，并继续同一操作。根据 `hostBlocker` 和 `nextAction` 处理实际保存错误或其他阻塞。

- 当前项目会话已提供 `hmi_widget_edit` 时，单个控件的小修改优先一次 `hmi_widget_edit`，传实际 pageId、唯一 widgetId 或原文 matchText、稳定 operationId 与必要 properties。工具内部读取最新源、原生准备/提交并核对实际值，不让模型重复传哈希。目标有多个且当前选择不能确定时，仅询问一次具体控件。

- 工程对话中的纯 Lua 修改直接用 `hmi_lua_apply`。已有脚本提供局部 `edits`，空脚本提供 `initialSource`。宿主已确认保存时无需重读。用已有的控件和事件，只有缺少接口签名时才精确查询，涉及原生配置时才查对应界面或 Action 契约。工程设置和批量设备点位用 `project`，大批分片用 `batch`，运行验收用 `runtime`。混合任务按阶段切换，排查工具可见性才用 `all`。

## 定位目标和恢复操作

- 只知道保存的控件显示名时，在目标页用 `hmi_workspace_inspect` 的 `widgetDisplayNames` 定向查找。工具返回真实 `widgetId`，同名时会返回多个候选。`pageWidgetCount` 是整页控件数，`matchingWidgetCount` 是筛选命中数。准确显示名未命中时，先省略控件筛选、设 `includeProperties:false` 枚举这一页，再按真实 CID 定向读取所需属性。大回执用 `nextRequest` 原样续读。

- 工程源版本变化由集成自动读取最新内容、重新准备并继续；已提交但验证待恢复只恢复原操作验证，不能重新新增。受保护的工程变更按用户交给AI的要求执行，不再逐项确认；原生只读、工程范围、事务及未知结果防重仍有效。operationId 在同一次操作的重试/查询中保持不变。

- 大计划因一个字段被原生校验拒绝且返回retainedPlan时，用 `hmi_change_correct` 修正该计划的少量字段，不把几十个控件重新生成一遍。按changeRef（changeId/tempRef/widgetId）或widgetType选择变更，path是原变更项内的准确字段路径；移除不支持的额外字段或设置正确字面值。工具仅允许尚未写入的计划，仍完整原生校验并提交；已提交/结果未知的计划只能查原操作，不能更正重放。

- 连接模式通常使用上述一次执行工具；高级 `hmi_change_prepare` 也可省略 `expectedWorkspaceRevision`，由集成读取当前源并在原生不可变计划之间自动重新准备，不手抄长哈希。

- 已知业务目标时，一次 `hmi_context_prepare` 限定 `pages/widgetIds/luaTarget`，只补确实缺少的方法签名。需要修改界面时才查必要的 `widgetTypes/fields` 与默认值。只有该流程实际调用的原生动作或系统变量才查询对应 `actionIds/systemVariableIds`。

- 专题路径不知道时，在提供该工具的 `core` 范围 用 `hmi_knowledge_query({"query":"控件闪烁","entryMode":"designer-connected","limit":2})` 定向找资料。需要正文时用命中项的 `readRequest`，续读原样提交 `nextRequest`。已知 URI 直接用 `hmi_skill_read`。完整参数、hash 和恢复流程见[MCP 入口](../mcp/index.md)。
