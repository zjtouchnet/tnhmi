# MCP 工程操作

设计器连接会话的工程读写必须通过绑定当前 `.tnp` 的 MCP stdio 服务。它不接受模型指定其他工程路径；修改先形成有 workspaceRevision 的类型化计划，再在隔离副本中调用原生序列化和校验。提交后以 operationId 查询真实状态。

设计器连接会话以当前工具列表和 schema 为准。[原生 MCP 契约](../../catalogs/mcp/contracts.json)记录底层方法。[能力清单](../../catalogs/mcp/coverage.json)中的 `designerConnectedMethods` 记录设计器宿主另外提供的入口。

## 先取材

控件类型必须来自当前能力目录，不能把泛称或其它 UI 框架名称当作 `widgetType`。常用起点如下；先取所选类型的精确 schema，再按本轮目的选择，不能机械套同一控件清单。

| 用途 | 原生 widgetType |
| --- | --- |
| 文本标签 | `label` |
| 只读数值显示与 readDevice 读绑定 | 默认 `lcd`，明确要求 BCG 数码管时用 `numeric-indicator` |
| 按钮 | `button` |
| BCG 多造型开关 | `switch-gauge` |
| 横向/纵向管道 | `pipe`，方向用原生属性配置 |
| Common Pic 图片 | `picture` |
| 数据表格 | `grid`，高级行/列配置先核对实际 item schema |

`Text`、`ValueDisplay`、`NumericDisplay`、`StaticText` 不是本产品的这些类型名称。查询失败时应取当前已注册的类型清单或针对这一用途的资料，不能循环猜更多英文别名、重读整个技能库。实际设备点位必须来自绑定工程读取，`hmi_knowledge_query` 返回的是技能知识，不是当前工程的设备 JSON，更不能用示例地址冒充现场配置。

已知动作和系统变量时，用 `actionIds/systemVariableIds` 定向查询 `hmi_context_prepare` 或 `hmi_capability_query`，直接使用返回的 `runtimeContracts`。保留所选动作的完整参数、值源和错误分支，不读取整个配置 JSON。登录流程见[自定义登录页](../logic/custom-login-page.md)。

调用 `hmi_context_prepare` 一次读取当前任务需要的工程片段、控件字段 schema、图库候选、Lua 签名、专题资料和相关工具 schema/hash。工程尚未创建时，服务仍绑定宿主选择的待创建 `.tnp` 路径，并提供 `hmi_project_create`。只有创建后才准备页面修改。

宿主已经提供的基础 schema、默认属性和工程事实直接复用。控件新增仅传必要几何与本轮属性差量，原生默认值由服务完整合并，不手抄整份默认配置。图表只查需要的 `variantKey`；首次上下文通过 hash/keys 引用完整预设，不代表预设或属性被删除。图库选择用 `hmi_picture_query` 的完整 preset，不读取整个图片索引。适合一次提交的类型化小批次直接 `hmi_change_prepare`；确需分片才先算准 `expectedChangeCount` 并用 `hmi_plan_stage`。逐批提交、核对后继续全部目标，不将部分成功或一条 label 冒充整页完成。

普通页面和控件以外的工程配置取材必须调用 `hmi_project_data_query`，不能从知识库示例推断设备点位、报警/历史、配方、变量或 PID 内容。它只接受发布的 section 名称和精确 `deviceId`，不接受路径；设备列表先读 `devices` 摘要，再以 `device_points`/`device_members` 查询目标设备。响应保留 JSON 类型、workspace revision、section/source hash 与分页信息；续页复用首块 `sourceHash`。返回的敏感字段已 redacted 且 `writebackAllowed=false`，它们不可作为写入值来源。

需要阅读安装参考或示例正文时用 `hmi_skill_read` 的 `hmi-skill://` URI 批量分页。允许 `SKILL.md`、`references/`、`catalogs/`、`examples/`、`assets/starter/`、`assets/examples/` 中的 Markdown/JSON/Lua/TUI/TNP 文本；此外可读 `catalogs/source-contracts/` 下的文本源码快照和 `catalogs/devices/*.meta.txt` 原生驱动声明。其它任意 TXT、`scripts/`、隐藏目录、二进制和任意文件路径不开放，读取源码也不会执行。offset/limit 是 UTF-16 code unit；初读和显式分块使用 `files[]`；其中，`offset>0` 必须在 `expectedSourceHash` 字段传首块原始 `sourceHash`，模型应原样拼接 `text`，等到 `complete=true` 才能认为读完。超出单次 `maxBytes` 会整批失败，不能把部分读取当成完整证据。

### 技能正文读取示例

只读取本轮需要的文档。以下为 `hmi_skill_read` 的完整参数：`maxBytes` 位于请求顶层，是整批 UTF-8 字节预算，**不是 `files[]` 项的字段**。`limit` 是单文件 UTF-16 单元上限；此例通常可一次读完类型化差量参考，以实际返回的 `complete` 为准。

```json
{"files":[{"uri":"hmi-skill://references/mcp/typed-changes.md","offset":0,"limit":16384}],"maxBytes":65536}
```

仅当结果不完整时，优先把该结果的 **`nextRequest` 整个对象作为下一次调用的参数**。其中 `cursor` 由服务签发，绑定工程/技能包、URI、UTF-16 位置、limit 和原始源 hash；无需自行复制长哈希或计算偏移。单文件响应在顶层也返回它，多文件在各 `results[]` 中分别返回。`maxBytes` 仍是根字段，允许按预算调整。

旧客户端可将 `nextRead` 原样放进下一次 `files[]`，保留 `expectedSourceHash`。游标与 `files` 不能混传。源修改、技能包变化、工程不匹配、过期或进程重启后旧游标失败；只重读当前必要文档，不关闭校验。设计器仅会从同会话成功回执修复遗漏哈希的精确续读，修复后仍由服务校验已固定的源版本；没有回执或版本不唯一时不修复。多个独立文档可合批，已读完的文档不重读。

缺少精确控件名称时，`hmi_capability_query(listWidgetTypes=true)` 返回 canonical `widgetType` 清单、列表 hash 和 cursor；清单只包含 authoritative index、精确字段目录和原生控件 schema 三者一致的类型。该清单没有 UI 别名，也不替代选定类型的完整 schema 查询。

目标页与控件范围明确时调用 `hmi_workspace_inspect`，保留返回的 workspaceRevision、pageSha256 和 luaSha256。大型结果使用 cursor 或 `hmi://` / `hmi-artifact://` 引用，不把分页遗漏解释为完整。

页面 Lua 局部修改先用 `hmi_context_prepare.luaTarget` 合并读取现有函数和事件挂接，再用 `script.patch.edits` 按唯一文本锚点提交。API 签名用 `hmi_lua_query` 或在同一次上下文查询中传 `luaMethods`。只有整份替换既有脚本才用 `hmi_script_read` 分页读到 `complete=true`，并将原字节 `sourceHash` 用于续页及 `script.patch.expectedSourceHash`。完整流程见 [类型化变更](typed-changes.md)。


## 修改流程

1. 从 `hmi_capability_query` 读取准确的控件、属性或 project-schemas 契约。
2. `hmi_change_prepare` 提交 `operationId`、预期 workspaceRevision 和类型化 changes；大计划先通过 `hmi_plan_stage` 分片、校验 hash 并 finalize。
3. 复核返回的 preparationId、planHash、risk、diff、tempRefMap、逐项结果与 expected/generated/prepared 数量。
4. trusted Agent/宿主检查未保存内容和范围。普通可撤销修改按产品策略自动批准；delete、deployment、live_device_write、external_write 需要绑定相同 operationId/preparationId/planHash 的明确批准。
5. **先区分当前入口**：原始 MCP CLI 的 `hmi_change_commit` 是宿主专用，token 字段不交给模型；设计器项目会话会发布同名的受控工具，模型传准备回执中的 operationId/preparationId/planHash，宿主核对 revision、界面状态及必要审批后注入新鲜 token。模型不填写 hostReadyToken/approvalToken。脚本和单控件事件会话仅能读及用 `hmi_code_propose` 提供候选，不提交项目。prepare 中封存的 `validation.projectCheck/uiPreviewPageId/build` 在提交后执行并记录实际状态；`hmi_batch_execute` 只能委托同一流水线，不能增加检查或重做成功项。
6. 刷新设计器、目标页 PNG、运行端和 PLC 是不同证据。文件提交回执不代表界面刷新、运行器、设备或生产验收。

完整步骤和可执行 JSON 见 [typed-changes.md](typed-changes.md) 与 [recovery-and-batching.md](recovery-and-batching.md)。

## 当前边界

页面／工程多语言使用 Designer 宿主发布的 `hmi_translate`，不是把文案逐条改写为另一种语言。它复用原生页面翻译后端和 `lang_tr`，按页准备、保存、刷新，默认保留已有译文；部分完成、恢复和语言设置见[文本与翻译](../pages/text-and-translation.md#设计器连接模式直接翻译页面工程)。`hmi_translation_read` 只读提取，`hmi_translation_prepare` 是底层准备接口；一般不需要模型分别编排这些底层步骤。CLI 的原始 tools/list 没有宿主合成的 `hmi_translate`；以当前连接会话实际发布的 schema 为准。

设计器连接会话中，下面的工具按当前项目范围执行。分别用本次原生回执验证保存、构建、运行和文件交付。

| 任务 | 工具与完成证据 |
|---|---|
| 生成 XDP | `hmi_project_build({operationId})`。核对实际产物的来源版本和哈希。 |
| 本机仿真 | `hmi_run_project`。用 `hmi_runtime_status` 或 `hmi_runtime_view` 查看实际运行端，最后用 `hmi_stop_project` 核对关闭。详见[运行验收](../project/dsh-runtime.md)。 |
| 导出可编辑工程 ZIP | Windows 使用 `hmi_project_transfer`，传已保存版本的 `expectedWorkspaceRevision` 和 `scope:"project"`。以导出回执的本地路径、大小和 SHA-256 为准。详见[工程交付](../project/delivery.md)。 |
| 撤销某次 AI 保存 | 用户要求撤销时，以原保存的 `operationId` 调用 `hmi_change_undo`，核对 `rolledBack` 和当前工程内容。后续修改可能触发版本冲突。 |

原生 `hmi_simulation_control`、`hmi_device_discover`、`hmi_deploy_execute`、`hmi_external_service` 返回未提供能力。设备静态配置有独立的原生工具。现场下发、外部服务调用和云端发布分别核验。
