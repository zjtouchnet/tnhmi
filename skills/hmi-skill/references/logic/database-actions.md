# 远端数据库查询与修改

## TouchNet（ICE）中心 MES 的接入条件

1. 先看任务是否明确需要中心 MES 数据。在当前工程已保存的 `.tnp.settings.site` 核对 `remote_db_enabled:"1"`、`remote_db_server` 为已配置的实际中心地址，以及 `remote_db_port` 为有效端口。默认地址和示例地址不算现场配置。未配置时保留待接入状态，待用户提供实际地址再启用远端查询或认证。连接状态按运行回执单独验收。
2. 确认要接中心后，优先用 `hmi_mes_schema({"query":"工单"})` 找表，再用 `hmi_mes_schema({"table":"plan_wo"})` 核对字段、类型、主键和索引。工具读取随包的 `tn-mes-schema` 离线索引和表说明。明确只查表结构时，允许离线查询并据此准备方案。
3. 中心 MES 的账号、角色和业务权限使用该中心已发布的接口和规则。HMI 登录、改密、操作权限使用[组态本地 SQLite 用户](security.md)，两边的账号、密码、角色和有效会话各自管理。其他业务库以各自的连接和真实表定义为准。

连接字段见[外部接口](external-services.md)。运行时接入条件见 `tn_ai_app/src/runtime/runtime_lua_engine.cpp::configureGlobalRemoteDatabaseEndpoint` 和 `runtime_action_executor.cpp` 的远端数据库分派。

## SQL 编写规则

- 直接编写 SQL，参数通过当前动作或 Lua 数据库接口绑定。使用实际表名、列名及匹配的参数类型。MES 表使用技能中无架构前缀的名称。
- 优先用 SQL-92 的 `SELECT`、`UPDATE`、显式 `JOIN ... ON`、`WHERE`、`GROUP BY` 和 `ORDER BY`。多表查询先确认结果粒度，汇总前处理一对多连接。需要方言功能时先核对目标版本。例如 SQL Server 2014 可用 `TOP` 配合稳定排序限制返回行数。
- 单条更新优先在 `WHERE` 中按完整主键做等值筛选。复合主键写齐所有列，`SET` 只写需修改字段。无主键时优先使用已确认的唯一键。批量更新先核对业务范围和目标行数。工单状态等有联动的更新按现有业务流程处理。
- 查询优先使用现有索引。查看实际索引键的顺序，业务条件允许时先对前导列做等值筛选，再对后续列做范围筛选。直接比较索引列与同类型参数，避免对索引列套函数或隐式转换。日期范围优先使用 `时间列 >= 起点 AND 时间列 < 终点`。只返回所需列。缺少合适索引时按真实业务条件写查询，实际索引使用以执行计划为准。

## 动作配置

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

无法确定列名时记录待补字段。更新与删除使用明确范围。事务与操作错误通过步骤错误分支或 Lua 处理。

源码依据：`src/workspace/RemoteDatabaseActionEditorWidget.cpp::value/parameterRow/outputRow`、`GraphicalQueryActionEditorWidget.cpp::config`、`GraphicalQuerySqlBuilder.cpp`、`GraphicalMutationActionEditorWidget.cpp::collect/validate`。这些文件在包内 source-contracts 可离线查阅。
