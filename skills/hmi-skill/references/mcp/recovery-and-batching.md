# 批次、失败和恢复

## prepare/commit 收据

每个写入由宿主创建稳定 operationId。prepare 保存 workspace revision、规范化 patch、planHash、隔离工程副本、before 文件快照、after 文件 hash、tempRef 映射与逐项账本。source 工程没有可见写入。风险至少为 `ordinary_reversible/delete/deployment/live_device_write/external_write/unsupported`；只凭模型或计划文本声明的授权无效。

普通静态配置修改由宿主按已批准的产品策略自动通过。每次 commit 仍需新的 HMAC hostReadyToken，确保工程仍绑定、没有未保存冲突/模态属性页且 hash 未变化。非普通风险另需 HMAC approvalToken。两者必须使用 MCP initialize 时注入的同一子进程密钥，分别声明 `purpose=host_ready/approval`，且精确绑定 workspaceId、operationId、preparationId、planHash、risk 和同一个 checkId；有效期最长 120 秒。范围、版本或参数变化必须重新 prepare 与批准。

设计器提交项目级变更时，会先应用属性面板中的当前输入并保存人工编辑。如果自动保存或用户手动保存更新了工程版本，宿主在 AI 写入前释放过期的准备记录。原生 DSH 基于最新版本重新准备同一操作，保留原操作 ID。设备和点位快捷工具会先重读保存后的设备或点表，再验证原请求。实际保存失败时，读取 `hostBlocker`、`nextAction` 和保存错误，处理后再继续原操作。

提交前先把 `committing` 状态持久化，再核对当前 revision、调用 SourceProjectTransaction 并回读哈希/运行 SourceProjectValidator。重复同一 commit 返回既有回执，不重复创建控件。不同 operationId/hash、工作区 revision 不符或 journal 不明时停止写入。回执含 changedPaths、before/after revision、验证状态和 `uiRefresh=host_refresh_required`。

如果事务返回失败，先调用事务恢复并通过 `hmi_operation_get` 对账。只有当前 revision 等于准备前 revision 才能视为未提交；等于预期 after revision 才能确认已提交；其他值进入 recovery_required。未知操作不是重试许可。

若工程已提交但回执显示 `verificationStatus=pending`，`hmi_operation_get` 只报告状态，不会暗中运行 preview/build/project-check。受信应用必须重新检查宿主状态并取得同一操作、准备、hash、风险和 workspace scope 的新鲜授权 token，然后用原 `operationId`、`preparationId`、`planHash` 调用 trusted-only `hmi_change_commit`。该重复调用仅恢复未完成的提交后检查，返回 `sourceWriteRepeated=false`；项目文件不再次写入。回执字段 `requiresVerificationResume=true` 与 `verificationResumeTool=hmi_change_commit` 是宿主应接管的信号。若 revision 已变化，检查必须停止或失败；不能将旧检查当作当前结果。

## 独立原生构建

工程无修改需要时，不新增临时控件或同值修改来触发构建。先从实际工具列表核对 `hmi_project_build` 已公开安全准备接口，再提交：

```json
{"operationId":"build-current-001","prepareOnly":true,"expectedWorkspaceRevision":"<原样使用本工程当前完整64位revision>","targetPlatform":"configured"}
```

这里revision是说明占位，必须替换为当前回执真实值，不能自行编造。应用保存准备回执，检查当前工程确实打开且无未保存/模态冲突，再以新鲜HMAC进行提交；模型不传准备ID、planHash、token或输出路径。服务从封存快照构建，绑定构建环境指纹并再次核对源码/事务状态；XDP仅写工作区隔离产物目录。待恢复源码事务不能由构建隐式回滚。

`status:built`、artifact URI/hash/正整数bytes、精确源码revision及 `verification.build:passed` 才是构建证据；`sourceWriteAttempted:false`、空changedPaths说明没有修改源文件，`uiRefresh:not_required` 不代表曾执行GUI刷新。runtime/deployment/PLC/hardware保持notTested。相同ID/参数回放既有产物而不重复构建；不同revision、计划或构建环境用新operationId。

错误或响应不确定时先查询同operationId。应用只接受身份/hash严格匹配的durable committed或failed状态；building/preparing/inProgress或recovery_required不是重新构建的许可。明确失败且证明未写源时可以修正原因后继续；无法确认时保留历史与待恢复状态，不伪报成功、不盲重放。

## 大批量与拆分

单次 changes 上限来自底层原生 page patch 限制；当前 MCP 最大 20000 个 typed changes、200 个 page operations、每页 10000 widgets、单页 Lua 4 MiB。模型窗口或传输更小时用 `hmi_plan_stage`：

1. `begin` 固定 `operationId`、base revision、`partCount` 与 `expectedChangeCount`。
2. `append` 发送 `stageId`、0 起始 `partIndex` 和类型化 `changes[]`；**无需发送 `partHash`**。服务规范化内容、计算 SHA-256，并在首次及相同片段的重发回执中返回 `partHash`。同号相同内容幂等，同号不同内容拒绝。若已有可信计算的 hash，可选传 `partHash` 做额外一致性检查；AI 不计算、不猜、不伪造 hash。
3. `finalize` 逐片复算 hash、检查无缺片和 expectedChangeCount 相等，再校验 tempRef、依赖图、字段、schema 和冲突。
4. `finalize` 返回服务封存的 `planHash`；不必传 `expectedPlanHash`。随后用同一 `operationId`、base revision 和 `hmi_change_prepare(stagedPlanId=...)` 生成隔离 after snapshot 与准备回执。提交只原样使用该准备回执中的 `preparationId/planHash`，不要拿分片 hash 代替准备 hash。

例如两项修改拆为两片：`begin{operationId,expectedWorkspaceRevision,partCount:2,expectedChangeCount:2}` → `append{stageId,partIndex:0,changes:[第一项]}` → `append{stageId,partIndex:1,changes:[第二项]}` → `finalize{stageId}` → `hmi_change_prepare{operationId,expectedWorkspaceRevision,stagedPlanId:stageId}`。字段值来自真实取材/回执；片段只保存计划，不直接写工程，宿主仍按准备后的授权和验证流程提交。

`expectedChangeCount` 是用户目标账本的一部分，不能改成当前已生成数。批次结果分别列出 expected、generated、prepared、committed、verified、failed、notStarted。若 expected=100 而 prepared=30，剩余 70 必须保持未完成。独立批次已成功后，后续失败只修正失败项，不重放成功项。

属性/数组元素校验失败时，按诊断中的精确控件类型、路径及 variant 查询合同，修正真实字段名和类型；不要逐次猜相近字段，也不要删除系列、列、行或量程来让空默认控件过检查。不同计划不能复用已绑定的 caller operationId；保留旧失败记录，新计划使用新标识，同内容重发才使用原标识。已提交项通过收据对账保持不动。

## 验证、回退与边界

默认一个已准备批次 all-or-nothing；静态预校验失败时不向工程应用任何项。native transaction 不是跨进程/磁盘的天然原子事务，恢复依据 durable journal 和文件哈希。校验失败后的提交状态会明确区分 `committed_unverified` 或 `recovery_required`，绝不把模型的“已完成”文字当收据。

连接设计器时，用户要求撤销已提交的源文件变更，可以调用 `hmi_change_undo` 并传目标提交回执的 `operationId`。设计器按原操作的预备标识、计划哈希和提交后的版本授权撤销。含交互参数等受限内容的原回执可以保持隐藏，宿主仍可按这些标识恢复快照。后续人工或外部修改造成版本变化时，保留新改动并返回冲突。成功后核对 `rolledBack`、设计器刷新结果与受影响控件的读回。原生独立 MCP 会话仍须由受信宿主提供授权。

`hmi_project_check` 只证明 native source validation；`hmi_ui_preview` 证明该源 hash 对应的页面图片渲染。独立构建使用上述prepare-only接口；已有修改仍可封存 `validation.build=true`，由受信提交流水线构建隔离产物。只有实际构建回执通过才证明构建成功。以上均不证明宿主 UI 刷新、配对运行端、实时 PLC、设备、部署或生产行为。未请求检查明确 not_requested；未验收的运行端/PLC 保持 notTested。

页面生成/重新布局必须结合最新源 revision 的预览实际检查，而不是只读成功JSON：保留用户旧内容、图表类型和数据符合本轮目标、表格有正确列/内容、文本可读且没有非装饰遮挡。背景、组框与前景的有意层叠合法，不机械把所有矩形交叉判错。预览缺失、未送入视觉模型或布局仍有问题时，这部分仍未验收；回复应说明已保存的草稿与剩余问题，不能把源检查的 passed 扩大成完整界面验收。

调用取消通知不能中断已经进入同步文件事务的操作。先用 `hmi_operation_get` 核对状态，再按用户意图处理。撤销已提交变更时使用原 `operationId`，重发同一撤销会返回已有回执。

设计器中的恢复提交仍走受控工具和新的宿主检查/审批。模型使用当前准备身份和操作回执，不读取、构造或复用私有 token；原始 CLI 中隐藏的宿主工具不因恢复而变成通用模型写入口。
