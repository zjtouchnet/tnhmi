# MCP 方法、参数与权限

契约版本为 `2026-10-04.1`。工具输入使用 JSON 类型；缺字段与 `false`、`0`、空字符串是不同值。所有调用由 MCP 服务独立校验。权限以当前方法注解和准备回执为准，模型声明或历史摘要不能批准写入。

## 查询与取材

设备专用查询的完整输入 schema 在 [device-query-methods.json](../../catalogs/mcp/device-query-methods.json)，设备差量的完整字段在 [device-operations.json](../../catalogs/mcp/device-operations.json)。只在需要配置设备/点位时展开它们，不必每轮重读全部驱动目录。身份筛选仅用于列表查询；`includeConnectionSchema` 只控制列表项是否展开连接schema，精确选择或已有设备查询忽略该显示标志并始终返回完整元数据。

编写 Lua 时优先用 `hmi_context_prepare` 合并读取。`widgetIds` 限定控件，`luaTarget:{pageId,widgetId,eventType,functionNames}` 取目标函数和挂接，其中 `widgetId/eventType` 成对提供。`pointTargets:[{deviceId,pointIds}]` 精确取点位，未命中的 ID 返回在 `missingPointIds`。也可在 `hmi_project_data_query` 的 `device_points` 条目中同时传 `deviceId` 与 `pointIds`。`actionIds` 可取 V2 动作类型或目录 `action.*` 别名的参数和运行条件。

| 方法 | 输入与默认 | 输出与边界 |
| --- | --- | --- |
| `hmi_capability_query` | 可选 `domain`、`operation`、`widgetType`、`fieldPaths[]`、`variantKey`、`listWidgetTypes`、`cursor`、`limit`（默认 100，1..500） | 返回方法 schema 或控件 `defaultProperties`、字段类型、Qt 类型、默认值、`controls/*.schema.json`、目录 hash 和分页。`listWidgetTypes=true` 返回 `canonicalWidgetTypes`，按精确 `widgetType` 交叉校验已安装 authoritative index、`fields/<type>.json` 与 `controls/<type>.schema.json`，带 `canonicalWidgetTypesHash/count/HasMore/NextCursor`；不返回别名。有变体的控件先看 `variantKeys`；需要某个变体的完整默认属性时传精确 `variantKey`，得到 `selectedVariant/selectedVariantHash`，不要一次展开全部变体。完整原生收据保留在历史；模型投影的 `variantDefsReference` 给出完整目录 hash、数量和取材参数，原生 schema hash 对应完整原收据而非删去变体后的投影。字段目录注明 scope；没有完整元素 schema 的数组值不会被当作任意对象接受。只读。 |
| `hmi_capability_query` 查询站点设置定义 | 单独传 `siteSettingKeys[]`，1..16 个 `settings.site` 准确字段名 | `siteSettings.fields` 返回已安装设置目录中的定义，`missingKeys` 返回未知字段。项目当前保存值通过 `hmi_project_data_query` 查询。只读。 |
| `hmi_knowledge_query` | `query/topics` 支持中文需求与受控任务别名；可选 `entryMode:any/designer-connected/external-file`、`cursor/limit/maxBytes` | 返回精确 URI、源码 hash 和原文片段。小预算时首片段会围绕命中词缩短，仍保留完整文档 URI；成功的非空续页保证游标前进。片段不是全文，需要更多原文时将该结果的`readRequest`整包原样传给`hmi_skill_read`，它已包含精确offset和expectedSourceHash，不手工重拼遗漏hash。模式仅筛选知识，不授予写权限；设计器宿主固定使用连接模式。 |
| `hmi_context_prepare` | 必填 `task`；可选 `pages[]`、`widgetTypes[]`、`fields[]`、`pictureQueries[]`（精选用途，最多24）、`pictureShortFileNames[]`（精确原生 basename，最多100）、`luaMethods[]`、`topics[]`；`maxBytes` 默认 48000，1024..200000 | 联合返回工程版本、控件 schema、图片、Lua 方法、知识和 `relevantToolNames/schemaRefs/toolSchemas`。精确图片在 `pictures.exactMatches[].preset`；用途查询未命中不表示原生文件不存在，两种查询可合批，精确路径不扩大用途搜索。超预算时写入不可变 artifact 并返回 hash/URI，不截断后谎称完整。待创建工程可成功返回 `workspacePendingCreate:true` 及创建方法。只读。 |
| `hmi_workspace_inspect` | 可选 `pageIds[]`、`widgetIds[]` 或 `widgetDisplayNames[]`、`fields[]`、`includeProperties`、`cursor`、`limit`（默认 100，最多 500）、`maxBytes`（2048..200000） | 按保存的 CID 或准确显示名查控件。省略页面时取首页。给出 `fields` 即可在 `pages[].widgets[].properties` 读回指定属性，例如 `["value","selectedIndex","currentText"]`。要读全部属性，用 `includeProperties:true` 并省略 `fields`。显式 `includeProperties:false` 时仅显示控件摘要。`pageWidgetCount` 是整页控件总数，`matchingWidgetCount` 是分页前命中数，旧键 `widgetCount` 对应命中数。准确显示名未命中时，取消控件筛选以找到真实名称和 CID。结果按完整记录分页，设计器 AI 工具的单次回执上限为 36000 UTF-8 字节。返回 `nextRequest` 时原样续读。工程版本或选择条件变动后重新发起查询。只读。 |
| `hmi_project_data_query` | 必填 `queries[]`（1..16 项）；每项 `section` 必须精确为 `settings/history/events/recipes/variables/pidLoops/commonFunctions/security/devices/device_points/device_members/simulation`；可选 `deviceId`、`offset`（默认 0）、`limit`（默认 100，1..200）、`expectedSourceHash`；`maxBytes` 默认 48000，1024..200000 | 只读当前绑定工程，不接受路径参数。`devices` 返回不含 points/members 的设备摘要；精确 `deviceId` 仅可用于 `device_points/device_members`。数组分页返回 typed `items`、`sectionHash`、`sourceHash/sourceHashKind`、workspace revision 与 nextOffset；续页必须复用首块 sourceHash。设备列表的 sourceHash 是逐设备原始 SHA-256 清单的聚合 hash (`aggregate_device_file_hashes_sha256`)，每个 item 另含自己的 sourcePath/sourceHash；其它 section 使用其原生源文件 hash (`raw_file_sha256`)。秘密字段递归变成 `{redacted:true}`，并返回 `redactedPaths/writebackAllowed=false`；整个批次超预算时显式失败且不返回部分数据。只读。 |
| `hmi_device_meta_query` | 必填已绑定工程的真实 `deviceId`。Local HMI 使用 `"0"`，多地址用 `queries:[{segment,address}, ...]`，单地址用 `segment/address`。可选 `expectedWorkspaceRevision/expectedDeviceSourceSha256`，单地址可用 `expectedSelectedMetaSha256`；`expectedCatalogVersion/pointCandidate` 仅用于外部 TCP/COM 单地址 | 读取原生地址契约和指纹。批量返回共享 `contracts` 与有序 `results`，无效项返回 `queryIndex`。外部查询还返回目录选择、类型、访问、长度、位段和字节序规则。查询不保存点位，不做网络或 PLC I/O。 |
| `hmi_device_catalog_query` | 查找优先传 `driverFile` 原始basename、`protocol:"tcp"/"com"` 或 `query`（驱动/厂商/型号；空白分隔的词需全部匹配），同时 `includeConnectionSchema:false`；`offset/limit`（最多50）针对筛选后的列表。精确取材传 `selectionId`，已有外部设备传 `deviceId`，不要与列表筛选混传；可校验 `expectedWorkspaceRevision/expectedCatalogVersion`；段详情用 `segmentOffset/segmentLimit`（最多100） | 精简列表保留准确型号/协议选择、selectionId、完整元数据 SHA 和目录版本；选中后查询 selectionId 才读取完整连接 schema/defaults、可编辑参数和段列表，不扫描全库。省略新参数仍保留原列表 schema 输出。已有设备另含实际源文件 SHA、原始 `currentConnection` 与原生校验结果。TCP/COM有效字段分别校验，原始串口默认字段不因TCP校验而丢弃。主机名可保存在源工程，但原生只验证字面IP，须报告 `runtimeCompatibility:unknown_non_literal_host`，不能声称连接成功。无插件open、DNS、扫描、串口、网络或设备I/O。 |
| `hmi_skill_read` | 初读传 `files[]`；续读优先把返回的 `nextRequest{cursor,maxBytes}` 整体原样提交。`files` 与 `cursor` 二选一。兼容旧 `nextRead`：放入下一次 `files[]`，保留 `expectedSourceHash`。`maxBytes` 始终在根层 | 只读 allowlist 文本；offset/limit 为 UTF-16，预算为 UTF-8 bytes。续读直至 `complete=true`，源/技能包/工程变化或游标过期时拒绝，不拼接不同版本。 |
| `hmi_picture_query` | `library` 可选 system（默认）、user、project。均可用 `directoryQuery` 找目录、`browse` 浏览、用 `directoryId` 筛选关键词。用户和工程图库最多 12 个关键词、8 个精确短名，或一个 `stateGroupId`。系统库最多 24 个关键词或 100 个精确短名，支持 `usageCategory` | 候选返回原名及对应图库的预览、放置参数。工程图库取当前工程随附素材，用户图库取共享用户素材。系统库的 `kind=any` 可推荐原生控件，排除 Material。 |
| `hmi_picture_preview` | 原样复制 `previewRequest`，或将 1–4 项放入 `requests[]`。每项可指定 `library`。普通素材和系统组用 `shortFileName/stateValue`，用户和工程状态组用 `groupId/stateValue`；尺寸范围 16..1024 | 从指定图库渲染。用户和工程组按逻辑值选帧，省略状态时取默认帧。返回 PNG 哈希和 artifact URI，无需读取或写入画布。 |
| `hmi_picture_details` | 连接设计器时使用。保留已选素材的 `library`。系统图库用 `shortFileName`，必要时追加 `stateGroupId`。工程和用户图库按确切短名查单图，按 `stateGroupId` 查整组，同时给出两项可核对该帧属于此组 | 返回对应图库的原生预设、放置和预览参数。单张 SVG 返回实际数据声明及图表列。完整状态组保留有序帧，查看其中一帧的详情时返回匹配的逻辑状态值。 |
| `hmi_lua_query` | 默认 `mode:"api"`，可传 `owner/name/query`。维护旧工程时用精确 owner/name 和 `includeCompatibility:true`。常用脚本用 `mode:"scripts"`，传自然语言 `query`、分类 ID `category` 或两者，省略筛选返回分类。API 模式默认 20 条，脚本模式默认 6 条，最多取 50 条 | API 签名以原生注册为准，推荐接口精确查询默认附完整帮助示例。兼容查询默认取签名及兼容标记。脚本建议返回摘要和可直接交给 hmi_skill_read 的 readRequest。两个模式的 maxBytes 默认 64000，范围 4096..200000。只读。 |
| `hmi_project_check` | 可选 `expectedWorkspaceRevision`、`strictInteractionActions`（默认 true） | 调用 `SourceProjectValidator`，区分 source passed/failed 与 runtime、PLC、hardware `notTested`。只读。 |
| `hmi_project_review` | 体检省略目标 ID。整台外部设备只传 `deviceId`，点位影响同时传 `deviceId`、`pointId`。可选 `limit`（1..32，默认 12），续页直接传 `nextRequest`。 | 只读保存版本。设备影响返回设备 `sourceHash` 与删除检查使用的配置和 Lua 引用位置。点位影响复用原生地址与点位 ID 检查，区分精确绑定和需人工复核的引用。动态 Lua 需单独核对。 |
| `hmi_ui_preview` | 必填 `pageId`；可选 `expectedWorkspaceRevision` | 以隔离输出目录调用现有 headless `--export-ui-image`，再次核对源 revision 后返回 PNG hash、尺寸和 artifact URI。附带 `layoutReview` 的完整控件占位警告（信息控件互叠、管道压住信息控件、越出页面），最多512候选、4096比较、32警告；`truncated:true` 表示未完整检查。可见且静态 `text` 为非空字符串的 label 也参与筛查，包括可见但禁用的状态标签；空 label 背景、设备图与装饰容器不参与。警告是只读 advisory，不自动修改或拒绝；`basis:geometry_only`、`visualAssessment:not_assessed`，不是图像理解或视觉合格证明。过期 PNG 不作为本轮验证。 |
| `hmi_project_build` | 模型只传 `operationId`、`prepareOnly:true`、当前完整 `expectedWorkspaceRevision`；可选 `targetPlatform:"configured"` | 原生校验后封存源码快照及构建环境指纹，返回准备身份/hash；应用检查确有打开当前工程、dirty/modal并持HMAC提交。隔离生成XDP，返回artifact URI/hash/bytes；不改源工程、不部署。相同参数同ID回放回执，参数、源码或构建环境变化不得复用旧计划。旧版本若工具未向模型公开，不能自行调用隐藏handler。 |

`hmi_skill_read` 的不完整文件回执优先提供 `nextRequest{cursor,maxBytes}`，作为下一次完整参数，不与 `files` 混传。旧客户端仍可把 `nextRead{uri,offset,limit,expectedSourceHash}` 原样放入下一次 `files[]`；这不会改变严格 hash、UTF-16 边界、路径 allowlist 或整批预算校验。

### 外部设备的精确地址查询

先从已有设备查询取得真实 `deviceId` 和本轮源/目录指纹，再对所选协议的真实段和地址调用 `hmi_device_meta_query`。一基 Modbus 地址传设计器显示值：例如已确认的一基 `4x` 地址显示为 `1` 时，回执可同时给出存储偏移 `0` 和元数据校验坐标 `40001`；其它驱动或地址基准不能机械套用此例。以回执的 `selectedAddress` 为准，不把三个坐标混用。

外部 `pointCandidate` 必填 `dataType`、整数 `length` 和 `accessMode`（`read/write/readWrite`）；可选 `bitStart`、`byteOrder`。先看 `selectedMeta.typeAccessRules[].accessRules`、`selectedMeta.bitStartRule` 和每个类型的原生字节序选项：不选位段时省略输入 `bitStart`，回执中的 `-1` 仅表示未启用；选位段时长度表示位宽，必须满足存储类型的范围。普通非 String/Raw 标量长度为 `1`；变量长度受精确地址和传输限制约束。不能从 schema 外层的 `999999` 推断该地址允许此长度。未知字段、错误类型、失配哈希与不合法组合均拒绝且不写工程。

`catalogSelectedMetaSha256` 是已有设备型号/协议选择的指纹，`selectedMetaSha256` 是本次精确地址契约的指纹，两者不是同一个值。此查询不执行点位创建、采集、字节序解码、发现或部署；这些仍按当前能力目录和独立验收结果处理。

## 工程创建、修改和回退

### 上传图片与可编辑界面复刻

`hmi_resource_import` 创建或导入图片素材，不创建页面。模型传 `operationId,prepareOnly:true,pictures[]`，每项含 `semanticName`，可选 `keywords[]/sourceUrl/license`，来源三选一：

- 自绘 SVG：`svgContent` 是完整自包含 SVG 文本；不传来源路径，由宿主计算 SHA-256。最多262144字符且UTF-8不超过512KiB；可选的 `expectedSha256` 若提供必须真实匹配。不能含脚本、外链、嵌入位图或外部字体。
- 已生成或已上传图片：`artifactUri` 加必填 `expectedSha256`；URI是当前会话的 `hmi-upload://sha256/<hash>` 或本工作区的 `hmi-artifact://sha256/<hash>`。不能把URI放到 sourceFile/sourceUrl。
- 已下载文件：`sourceFile` 加必填 `expectedSha256`，路径须位于宿主绑定工程内且是安全相对路径。不能传绝对路径、file URI或网络URL；sourceUrl仅记录来源，不触发下载。

固定写入第二个独立用户图库 `hmi_picture_user.db` 的用户自定义/AI上传（`hmi_user_custom/hmi_user_ai_upload`），不写入内置系统图库 `hmi_picture.db`，不能指定其它分类。一次1..16张，原始及规范化后合计各不超过64MiB，单张20MiB/40MP；SVG不能依赖外部文件；GIF和支持的动态WebP保留原编码、多帧、延时和文件循环，使用回执的完整播放preset。prepare封存源快照、hash及语义搜索元数据；trusted host自动检查并提交，模型不填令牌。写入整批事务且不覆盖原图库文件；同分类相同内容复用，其他分类相同内容不能冒充AI上传结果。将实际回执 `resources[].widgetImageSource` 原样写入 picture 的 `imageStates[].imageSource`；它包含原生用户图库前缀 `@`。`fileName` 和兼容字段 `imageSource` 仍是裸图库文件名，不直接作为控件引用；旧回执没有新字段时，只在原文件名前加一个 `@`。不得猜测文件名、路径或URL，也不能给已有 `@` 引用重复添加前缀。

上传截图复刻：按图片结构批量生成可编辑文字、按钮、表格、数值和仪表，开关用原生BCG、管道用pipe。现有图库先搜索，只将真正需要的独立图片素材导入；整张截图背景不能算完成。用户未另指页面时沿用当前打开页；不从图片臆造设备地址、动作或Lua。提交后核对源页与渲染预览，再根据实际结果连续修改。

导入失败或回执不确定时查询相同 `operationId`，不得盲目重复写。已提交回执保持历史不可变，`currentAvailability`仅表示图片目前是否还在；以后用户删图不会把原Committed操作改成Failed。页面、运行端、PLC验证与图库内容验证分开报告。

| 方法 | 必填输入 | 安全语义 |
| --- | --- | --- |
| `hmi_project_create` | prepare：`operationId`、`prepareOnly=true`、`name`，可选 `projectId`、`displayName`、初始页宽高（默认 1920x1080）；commit：只传相同 `operationId`、回执中的 `preparationId/planHash` 与宿主令牌 | 只作用于宿主绑定的待创建 `.tnp` 路径。prepare 用 `SourceProjectStorage` 在隔离副本创建和验证；commit 复核目标仍空、stage revision/hash 与 HMAC hostReadyToken，再经 `SourceProjectTransaction` 发布。回执的 preparationId/hash 必须原样提交；相同 operationId/参数幂等。风险 `ordinary_reversible`。 |
| `hmi_change_prepare` | `operationId`、64 位 hex `expectedWorkspaceRevision`，以及 `changes[]` 或 `stagedPlanId` 二选一；可选验证选项 | 把控件、页面、绑定、Lua 和项目 schema 差量写入隔离快照，经 `SourceProjectPatchService`、原生序列化、validator 和事务服务校验。返回固定 `preparationId/planHash`、风险、路径差异、tempRefMap、诊断和数量账本。仅当整批都只是现存页面的 `widget.add/setProperties/setGeometry` 或 `binding.set` 时，MCP 会在隔离 stage 恢复原始 `.tnp` 与 `simulation.json` 字节/缺失状态，再跑原生 validator，并拒绝目标 `.tui` 之外的差量；页面生命周期、删除、项目数据或混合计划不走此窄规则。未应用工程源文件，但会保存 operation/stage 数据。 |
| `hmi_change_commit` | `operationId`、`preparationId`、`planHash`、新鲜 `hostReadyToken`；危险计划另要 `approvalToken` | trusted application-only。核对精确计划、revision、host 检查和授权后，用 `SourceProjectTransaction` 写入准备好的文件字节。重复调用返回同一回执；不同 hash 拒绝。提交回执含刷新待办，不把提交说成 UI/运行验收。若已提交但 requested post-commit checks 仍为 `pending`，trusted host 可在重新执行 host check、取得新鲜同 scope HMAC 后以相同 ID/hash 调用此方法；该重复提交路径只续跑未完成的检查并标 `sourceWriteRepeated=false`，不会重新写项目文件。回执中的 `taskCompleted` 仅表示所请求的 MCP 提交后验证项均通过，不替代宿主 UI 刷新 ACK，也不证明 runtime、PLC 或真实设备已验收。 |
| `hmi_batch_execute` | 和 commit 相同；可选 `verification` 必须与 prepare 封存的 `validation` 完全一致 | trusted application-only，委托相同 commit/验证流水线，不增加、修改或重复执行已封存的检查。请求不一致在写工程前拒绝。已提交但检查失败返回 `ok=true,status=committed_verification_failed,taskCompleted=false`，表示源文件已落盘而不是完整任务通过；不会因失败盲目再次写入。 |
| `hmi_operation_get` | `operationId` | 返回 durable 状态与回执；对 `committing/recovery_required` 先做 `SourceProjectTransaction::recover` 和 before/after revision 对账。未知状态不许可盲目重试。只读查询可能持久化恢复结论。提交后检查尚未完成时，返回 `verificationStatus=pending`、`requiresVerificationResume=true` 和 `verificationResumeTool=hmi_change_commit`；查询本身不运行检查。只有 trusted host 在新鲜 host/approval gate 后以原操作标识重新调用 commit 才会续跑。 |
| `hmi_change_undo` | 设计器连接模式只传原保存回执的 `operationId` | 用户请求撤销时由宿主查原提交快照、校验当前工程版本和授权，再恢复该提交修改的文件。已有后续修改时返回 `undo_conflict`。以 `status:"rolledBack"` 和宿主刷新确认结果，重复调用可返回原恢复回执。 |
| `hmi_plan_stage` | `action=begin/append/finalize/get`；begin 填 operationId、expectedWorkspaceRevision、partCount、expectedChangeCount；append 填 stageId、partIndex、changes；finalize/get 填 stageId | 分片序号从 0 开始。服务计算并返回 `partHash`，模型无需提供；可选 supplied partHash 不匹配仍拒绝。重复同内容片段幂等；同序号异内容、缺片、计数不符、依赖错误、revision 变化均阻止 finalize/prepare。finalize 服务封存原生 patch、tempRefMap 和 planHash，不要求模型计算 expectedPlanHash。分片回执不等于已提交工程。 |

新增页面的窄范围保护、配对 Lua 自动创建及同批虚拟脚本 hash 规则见 [类型化工程差量](typed-changes.md)。准备回执中的 `mutationScope=page_create` 只适用于新增页及其本批修改，不允许据此忽略混合计划中的旧页或项目数据差异。

当前原生版本另有现存widget的`setProperties/setMetadata`加`script.patch`窄范围（`page_widget_lua`），精确目标/字段/原编码和未请求文件保护见同一差量参考。并非全部混合计划都有此保护；以本次回执与文件差异为准。控件事件能力从对应`widgetType`的`interactionV2`查询，支持状态、触发器、原生schema与动作目录必须一起核对；完整示例见[控件事件配置](typed-changes.md#控件事件配置)。

`project.set` 现在允许 `section:"pidLoops"` 的字段差量或 `path:[]` 整数组配置，精确参数见 [PID 配置](typed-changes.md#pid-配置)。所有 PID 修改都需 `external_write` 的宿主审批；这不执行 PLC 写入，也不能以配置保存回执声称控制器已经运行。新增循环默认禁用，必须核对原生设备地址、读/写方向、类型和长度。

工程公共 Lua 已通过 `project.set(section="commonFunctions")` 的原生 typed 数组开放；缺省模块查询返回空数组。准备会执行模块结构、Lua 语法、已发布 API 与风险检查；调用页脚本/生命周期也携带真实模块源码上下文，不能用 wrapper 隐藏设备写风险。保存或构建不证明函数已运行，跨页复用仍需实际运行验证。说明见[工程公共 Lua 模块](../logic/functions.md#工程公共-lua-模块)。

## 仿真、导出与外部操作

`hmi_project_transfer` 在 Windows 设计器导出指定已保存版本的本地源工程 ZIP。它返回该版本、工程入口、大小和 SHA-256，连接设计器时还返回本地 ZIP 路径。详见[交付](../project/delivery.md)。

设计器连接会话用 `hmi_run_project` 启动本机仿真，`hmi_runtime_status` 查询实际运行状态，`hmi_runtime_view` 获取运行画面，`hmi_stop_project` 关闭当前实例。原生 MCP 的 `hmi_simulation_control`、`hmi_device_discover`、`hmi_deploy_execute` 和 `hmi_external_service` 返回 `capability_unavailable`。静态点位绑定和实际运行时写入须分别验收。

输入 schema、风险注解、处理状态和方法版本以 [contracts.json](../../catalogs/mcp/contracts.json) 与 [coverage.json](../../catalogs/mcp/coverage.json) 为准。失败代码和恢复边界见 [recovery-and-batching.md](recovery-and-batching.md)。

MCP initialize 必须由可信宿主提供固定 workspace UUID 和当前服务子进程专用的 32 字节 HMAC 密钥。授权令牌只由宿主的 host check/approve 流程签发，绑定 workspace、operation、preparation、plan hash、risk、checkId 和最长 120 秒有效期；UTF-8 compact JSON 的 Base64URL+HMAC 编码令牌长度上限是 4096 个字符。模型不提供令牌字段。内部 tool registry 可供宿主发现，但 `hmi_context_prepare` 和技能工具资源只返回 model-visible 工具及去除授权字段后的 schema。

连接设计器时，普通 `hmi_project_build` 传 `operationId` 即可。宿主保存当前待保存的工程变更，再读取新版本并生成构建快照。回执 `projectEditsSaved:true` 表示已保存待办编辑。外部更改冲突或保存失败要先解决，避免用无关改动触发保存。显式 `prepareOnly:true` 和指定版本的构建继续以选定的已保存版本为准。`preparationId/planHash/hostReadyToken` 的提交由受信应用管理。源码修改批次仍可封存 `validation.projectCheck/uiPreviewPageId/build`，由同一授权提交流水线执行。构建回执证明该源码快照生成了隔离产物。运行端和设备另外验收。连接设计器时，`hmi_change_undo` 由宿主按原保存回执处理，原生 CLI 的授权字段仍由受信应用管理。

提交后验证结果包含 `requested`、逐项 `checks{requested,performed,status,result}`、`performed`、`notRun`、`failures` 和 `allRequestedPassed`。未请求项不运行；失败或 revision 漂移不能报告通过。构建使用独立派生操作 ID 和隔离 artifact store，并核对提交后的原生 revision。只有实际回执的构建项通过才可以报告构建成功；产物不表示已部署、目标运行或 PLC 验收。

### 原始契约与设计器受控契约

本表的宿主 token 参数描述原始 MCP registry。设计器项目会话发布的同名受控 `hmi_change_commit/hmi_batch_execute` 隐去私有字段，由 DesignerHmiExecutionHost 在核对准备回执、源版本、界面状态与风险审批后补齐；模型只传当前发布 schema 中的字段。两种代码会话不开放项目提交。

### DSH 工程复核

- 存量工程体检用 `hmi_project_review`。控件直连的段、地址和位偏移唯一匹配登记点时，核对读写权限、类型和长度。写地址复用时按实际读地址核对，包含旧版 `writeEnabled`。数值输入还检查启用后的空写入换算，以及同地址下简单乘除倍率的往返差异。警告保留页面、控件和属性，类型、长度及权限警告另带设备和点位 ID。复杂 Lua 换算、自由文本单位和地址别名按工艺说明复核。打开工程和普通构建仍使用原有校验。
- `hmi_incident_review` 使用当前会话上传的证据。参数和现场时间要求见 [操作记录](../logic/operation-records.md)。
- 使用设计器原生威纶通转换工具生成独立工程和 JSON 报告，命令行选项为 `--weintek-import-source`、`--weintek-import-target`、`--weintek-import-report`。将报告上传到项目对话，在 `core` 或 `project` 调用 `hmi_migration_review`，以 `name` 选择附件，续页直接传 `nextRequest`。按原窗口、对象序号和诊断代码复核遗漏，检查启动页和底层窗口关系。打开已转换的项目，用 `hmi_project_review` 检查源文件，再按业务验证画面、操作、写点、报警和宏脚本。分别报告转换、静态检查和实际运行结果。
- 威纶通诊断按窗口汇总时，使用 `sourceWindowFindingCounts` 的原生计数。每项统计整份报告中同一个 `sourceWindowId`、`code` 和 `nativeType` 的诊断条数。同组出现于不同分页时只使用一次，具体对象位置取自 `findings` 的原始记录序号。
- 在 MCGS 导入结果窗口选择「保存转换报告」，把导出的原生 JSON 附到当前对话。`hmi_migration_review({"name":"报告文件.json","limit":4})` 返回阻塞项、待迁移行为和画面差异的全报告计数。统计直接使用 `categoryCounts`、`counts` 和 `fidelityGroups`。只需举例时，用 `category` 定向读一小页 `issues`、`deferredBehavior` 或 `fidelityNotes`，找到所需证据即可。需要更多逐条诊断时，将 `nextRequest` 整体原样提交，包括 `expectedAttachmentId`。`categoryCounts` 的 `null` 表示原报告缺少该类内容。画面导入完成后的工程体检用 `hmi_project_review`，配方、动作和数据绑定仍按迁移诊断逐项验收。
- WinCC 的结果窗口同样可以保存 JSON。用 `projectCreated` 判断是否生成工程，用 `category="issues"` 查看阻塞位置、控件和原因。整份报告的 ActiveX 跳过、源动作和动态表达式数量在 `counts`。即使报告提供了全部页面的诊断，也要以 `projectCreated` 和 `visualComplete` 判断实际导入状态。
- WinCC `counts.savedIoOutputCount` 统计保留了保存时显示文字的只读输出域记录，可通过 `fidelityNotes` 中的 `kind="saved-io-output"` 和 `sourceConversion` 追到具体控件。源格式计算、动态绑定、运行时变化须独立验收。整套模板嵌入同一子画面时，同一源控件可能对应多条诊断。
- WinCC `counts.textListOutputCount` 统计已保留的只读文本列表实例。`kind="text-list-output"` 返回原变量 `sourceTag`、保存时的 `sourceOutputValue`、条数和前八项文案摘要。用 `hmi_workspace_inspect` 核对目标控件的实际 CID、`value`、完整 `imageStates` 和 `readDevice`。原变量名是重绑依据，只有确认当前工程中的实际设备和点位后，才能给目标 `value` 建立读绑定。源语言快照保存在原始报告，运行端的点值切换另行验收。
- WinCC `kind="wincc-application-runtime-required"` 表示源窗口依赖原厂运行时，保持导入阻塞。`sourceApplicationKind="global-script-diagnostics"` 识别 GSC Diagnostics，`sourceDefaultVisible` 记录作者保存的初始显隐。初始隐藏的窗口仍需要考虑运行时触发和诊断用途。
- WinCC 主题底色记录 `kind="themed-page-background"` 提供源主题色索引、填充字段及实际规划的 `backgroundColor`。垂直裁切记录 `kind="picture-window-vertical-crop"` 给出窗口和源子画面的高度。若要核对导入后的当前工程，再用 `hmi_workspace_inspect` 查保存的背景值和父窗口位置、大小及 `clipHostedPage`。裁切不增加滚动条或导航行为。
