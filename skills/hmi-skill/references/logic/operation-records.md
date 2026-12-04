# 操作记录

存储位置 `.tnp.settings.operationRecord`。运行端操作记录与报警日志、采集历史独立。

故障复盘时，在项目对话的 `core` 或 `project` 范围使用 `hmi_incident_review`。按附件原名提供 `files`，格式可用 `records-json`（数组或带 `records` 的对象）和 `tn-alarm-csv`（TN 示例采用的无表头三列 `时间,事件,详情`）。CSV 需要实际站点 UTC 偏移，例如 `+08:00`，中文原文件按实际编码可选择 `gb18030`。JSON 或直接提供的 `records` 使用唯一 `id`、带时区的 ISO 8601 `timestamp`、`stream`（alarm、operation、communication、sample、revision）、`summary`，保留 `source` 和已知 `quality`（good、uncertain、bad、unknown）。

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

`targets` 精确标识页面+控件。重命名页面/控件后同步更新；既有同名控件可存在不同页面，不能只凭 controlId 匹配。`autoNewControls` 用于新控件自动纳入策略，明确受记录的现有控件仍宜写 targets。

`fullPolicy` 支持 `deleteOldest` 和 `stop`。当前设置界面的 `externalTarget` 仅支持 `none`，不要凭字段名称生成未实现的云上传目标。JSON enabled 字段是 boolean，计数/天数为整数。

编译器写入 `runtime_operation_config`，其中 targets 作为 JSON 数组存入数据库。运行端调度器基于实际发生的交互/Lua 回调/兼容动作记录操作；仅设置 enabled 并不等于已经存在审计记录。验证应真实触发目标控件并查询操作记录系统页。

源码依据：`src/workspace/OperationRecordSettingsDialog.cpp` 配置读取/保存；`SourceProjectDataCompiler.cpp::compileOperationRecordConfiguration`；运行端 `../tn_ai_app/src/runtime/runtime_action_dispatcher.cpp` 操作记录 dispatch 与 `runtime_operation_record_smoke_test.cpp`。
