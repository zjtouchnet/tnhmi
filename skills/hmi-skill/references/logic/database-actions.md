# 远端数据库查询与修改

先读 [外部接口](external-services.md) 设置连接。工程作者可根据客户提供的表定义离线生成配置；编辑器的在线数据库元数据加载是辅助输入，不是源格式的必要依赖。

普通 SQL 查询 `remote.database.query.parameters.config`：

```json
{
  "sql":"select batch_id, target_temperature from production_batch",
  "parameters":[],"start":0,"count":100,
  "fillGrid":true,"gridTarget":"batch_grid","writeTargets":false,"outputs":[]
}
```

`gridTarget` 必须为当前作用域真实 grid ID。普通 update/delete config 仅含 `sql/parameters`，不要向其添加查询分页/结果字段。参数行保留 `field/source` 和该 source 所需的数据：`source:"input"` 用 `input` 字符串；控件/设备来源按包内 `RemoteDatabaseActionEditorWidget.cpp::parameterRow` 及源选择写入逻辑构造。结果行含 `field/targetType` 及对应目的控制/地址内容，不能只给 targetType。

可视化查询 `remote.database.visual_query.parameters.config` 为：

```json
{
  "schemaVersion":2,"database_type":"<客户数据库类型>",
  "tables":[],"results":[],"conditions":{"type":"group","logic":"and","children":[]},
  "joins":[],"sorts":[],"groups":[],"distinct":false,
  "start":0,"count":100,"fillGrid":false,"gridTarget":"","writeTargets":false
}
```

这是字段结构骨架，实际生成需要填客户的表/列，不能把空 tables 当成已完成查询。table 使用 `table_name` 与 `fields`，其中列元数据为 `field_name/is_pk/data_type/otl_type`，可带 `position_x/position_y` 图形布局。结果列、连接和条件节点见 `GraphicalQueryActionEditorWidget.cpp::config/resultRow/joinRow/conditionNode` 与 `GraphicalQuerySqlBuilder.cpp`，保留实际字段名和数据库类型。

可视化 update/insert/delete 是**另一格式** `schemaVersion:1`、`operation`、`database_type`、`table`。非 delete 有 `assignments`；非 insert 有 `conditions:{type:"group",logic:"and",children:[...]}`。赋值字段项包含字段元数据和 `valueSource`，可带 `output`；条件项包含 `type:"condition"/operator:"=="/valueSource` 及字段元数据。不要把 schemaVersion 2 查询结构改个 actionType 当更新语句。

客户数据库表结构不在产品控件目录中，必须来自需求/随工程提供的 DDL/现有查询。无法确定列名时记录待填字段，不用猜测表列名声称可运行。生成条件时防止意外扩大更新/删除范围；事务与操作错误通过步骤错误分支或明确 Lua 处理。

源码依据：`src/workspace/RemoteDatabaseActionEditorWidget.cpp::value/parameterRow/outputRow`、`GraphicalQueryActionEditorWidget.cpp::config`、`GraphicalQuerySqlBuilder.cpp`、`GraphicalMutationActionEditorWidget.cpp::collect/validate`。这些文件在包内 source-contracts 可离线查阅。
