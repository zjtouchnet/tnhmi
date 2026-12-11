# 操作记录

存储位置 `.tnp.settings.operationRecord`。运行端操作记录与报警日志、采集历史独立。

在设计器对话中先查询页面和实际控件 ID。用 `hmi_change_apply` 提交 `kind:"project.set"`、`section:"settings"`、`path:["operationRecord"]`，`value` 为下文配置对象。局部修改可用 `path:["operationRecord","enabled"]` 等路径。保存后用 `hmi_project_data_query` 读回 `settings`。从 `catalogs/project-schemas/tnp-project-data.schema.json` 的 `properties.settings` 和 `$defs.operationRecord` 取得字段类型和范围。

故障复盘时，在项目对话的 `core` 或 `project` 范围使用 `hmi_incident_review`。按附件原名提供 `files`。「操作记录 → 导出 CSV」用 `tn-operation-csv`，原生「报警导出」动作生成的九列 CSV 用 `tn-alarm-export-csv`。直接读取 UTF-8 原文件，保留证据单元格中的逗号、引号和换行。无表头三列 `时间,事件,详情` 的报警台账用 `tn-alarm-csv`，按文件编码选择 UTF-8 或 `gb18030`。无时区时间需要提供实际站点 UTC 偏移，例如 `+08:00`。已写入时区的时间保留原始偏移。

JSON 用 `records-json`（数组或带 `records` 的对象）。JSON 或直接提供的 `records` 使用唯一 `id`、带时区的 ISO 8601 `timestamp`、`stream`（alarm、operation、communication、sample、revision）、`summary`，保留 `source` 和已知 `quality`（good、uncertain、bad、unknown）。

以实际报警或停机记录的 `anchorId` 对齐时间。首次可以省略该字段查看近期候选 ID，然后以相同文件顺序复查。输出给出相对时间、引用行号、质量和缺少证据的类别。引用附件名和记录 ID，保留同一记录时间内的顺序不确定性。仅凭时间先后无法确认原因。只读分析使用当前对话上传的文件和显式记录。

```json
{
  "schemaVersion":1,
  "enabled":true,"autoNewControls":false,
  "maxRecords":10000,"retentionDays":90,
  "fullPolicy":"deleteOldest","externalTarget":"none",
  "targets":[{"pageId":"manual","controlId":"start","enabled":true}]
}
```

`targets` 按真实页面 ID 和控件 ID 定位。同一组合只写一项。重命名页面或控件后同步更新。`autoNewControls` 决定所有未显式列出的控件是否纳入。指定只记录一组控件时将它设为 `false`，并为目标控件写 `enabled:true`。

设计器「系统操作」分组使用固定页面标识 `__system__`，对应的 `controlId` 为 `userSession`（登录和退出）、`password`（密码变更）、`eventHandling`（报警确认和忽略）、`recipe`（配方操作）、`dataTransfer`（导入和导出）、`systemSettings`（系统设置）。在 `targets` 中添加 `{"pageId":"__system__","controlId":"userSession","enabled":true}` 可记录登录、手动退出和空闲自动退出。自动退出记录使用 `actionType:"user.logout"`、`triggerType:"timeout"`，保留退出前的本地账号和权限等级。提交新增项目时保留原来的目标项。

操作记录的控件名称取设计器的 `displayName`。新建纳入记录的按钮时，用 `widget.add` 顶层 `displayName` 赋予可识别的操作名称。已有按钮只有类型名时，通过 `widget.setMetadata.metadata.displayName` 更新名称，保留 CID 和按钮文字。

`fullPolicy` 支持 `deleteOldest` 和 `stop`。当前设置界面的 `externalTarget` 仅支持 `none`，不要凭字段名称生成未实现的云上传目标。JSON enabled 字段是 boolean，计数/天数为整数。

编译器写入 `runtime_operation_config`，其中 targets 作为 JSON 数组存入数据库。使用 `hmi_capability_query` 查询 `action.system_dialog.operation_records`，按返回的原生 `window.open` 和目标 `system.operation.records` 打开查询窗口。以真实目标按钮触发一次操作，并操作一个未纳入的按钮作为对照。核对记录中的页面、控件、触发类型和结果。要验证指定操作员的账号，先在测试运行端真实登录再触发。

源码依据：`src/workspace/OperationRecordSettingsDialog.cpp` 配置读取/保存；`SourceProjectDataCompiler.cpp::compileOperationRecordConfiguration`；运行端 `../tn_ai_app/src/runtime/runtime_action_dispatcher.cpp` 操作记录 dispatch 与 `runtime_operation_record_smoke_test.cpp`。
