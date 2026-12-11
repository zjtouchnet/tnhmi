# 远端数据库查询与修改

## TouchNet（ICE）中心 MES 的接入条件

1. 先看任务是否明确需要中心 MES 数据。用 `hmi_project_data_query` 的 `settings` 段读回实际保存值。数据库动作和 Lua `db` 连接使用 `remote_db_enabled:"1"`、实际中心地址 `remote_db_server` 和有效的 `remote_db_port`。TCE 采集上报使用同一端点，另要求 `remote_db_collection_report_enabled:"1"`。属性窗口仍可保存 `enable_ice/cent_server/cent_port`，当前运行端的数据库查询和采集上报都不读取这组三个字段。保存值用于判断是否配置，连通性以运行回执为准。
2. 确认要接中心后，用 `hmi_mes_schema` 的 `query` 查本次需求，再用返回的确切 `table` 核对字段、类型、主键和索引。工具读取随包的 `tn-mes-schema` 离线索引和表说明。只查结构时可以直接查离线目录。
3. 中心 MES 的账号、角色和业务权限使用该中心已发布的接口和规则。HMI 登录、改密、操作权限使用[组态本地 SQLite 用户](security.md)，两边的账号、密码、角色和有效会话各自管理。其他业务库以各自的连接和真实表定义为准。

连接字段见[外部接口](external-services.md)。运行时接入条件见 `tn_ai_app/src/runtime/runtime_lua_engine.cpp::configureGlobalRemoteDatabaseEndpoint` 和 `runtime_action_executor.cpp` 的远端数据库分派。

## SQL 编写规则

- 直接编写 SQL，参数通过当前动作或 Lua 数据库接口绑定。使用实际表名、列名及匹配的参数类型。MES 表使用技能中无架构前缀的名称。
- 将数据库列类型转换为 OTL 绑定声明。对于 `varchar(50)` 的文本条件，使用 `:filter_key<char[51]>`，缓冲长度容纳实际字节和结尾空字符。动作参数行以 `"field":"filter_key"` 引用绑定名。Lua `db` 传 `CParamString:toString()`，按占位符顺序添加值。文本控件使用 `dataFormat:"string"`，例如保留标识的前导零。
- 优先用 SQL-92 的 `SELECT`、`UPDATE`、显式 `JOIN ... ON`、`WHERE`、`GROUP BY` 和 `ORDER BY`。多表查询先确认结果粒度，汇总前处理一对多连接。需要方言功能时先核对目标版本。例如 SQL Server 2014 可用 `TOP` 配合稳定排序限制返回行数。
- 单条更新优先在 `WHERE` 中按完整主键做等值筛选。复合主键写齐所有列，`SET` 只写需修改字段。无主键时优先使用已确认的唯一键。批量更新先核对业务范围和目标行数。有联动的更新按工程确认的业务流程处理。
- 查询优先使用现有索引。查看实际索引键的顺序，业务条件允许时先对前导列做等值筛选，再对后续列做范围筛选。直接比较索引列与同类型参数，避免对索引列套函数或隐式转换。日期范围优先使用 `时间列 >= 起点 AND 时间列 < 终点`。只返回所需列。缺少合适索引时按真实业务条件写查询，实际索引使用以执行计划为准。

## 动作配置

普通 SQL 查询用 `remote.database.query.parameters.config`。先用 `hmi_capability_query` 按动作 ID 核对参数，再通过 `widget.add` 或交互更新写入按钮事件。以下占位表名和字段用于说明结构，生成时由当前工程提供真实值。运行时筛选和翻页可复用[查询表格脚本框架](query-grid.md)。

```json
{
  "sql":"SELECT record_key, display_value FROM source_table WHERE record_key = :filter_key<char[51]> ORDER BY record_key",
  "parameters":[{"field":"filter_key","source":"control","controlId":"filter_edit","widgetType":"edit","otlType":"char[51]"}],
  "start":0,"count":100,
  "fillGrid":true,"gridTarget":"result_grid","writeTargets":false,"outputs":[]
}
```

`start` 从 0 开始，`count` 控制本次取回行数。`fillGrid:true` 时把结果写入同页的原生 `gridTarget`，`writeTargets:true` 时从第一条结果写入 `outputs`。参数行使用 `field` 与 `source`。固定输入写 `source:"input",input:"..."`，同页控件写 `source:"control",controlId:"...",widgetType:"..."` 并保留扩展引用字段，点位写 `source:"address",address:{...}`。结果行使用 `field` 与 `targetType`。控件写 `targetType:"control",targetControlId:"..."`，点位写 `targetType:"address",targetAddress:{...}`。SQL 的 OTL 占位符和参数数组使用同一顺序。普通 update/delete config 使用 `sql/parameters`。

需要打印全部查询结果时，先成功执行写入来源表格的原生查询，再运行 `scope:"all"` 的[分页报表](network-and-deployment.md#分页报表模板)。运行端会按查询时的参数重取完整结果。SQL 用确定性的 `ORDER BY`，用动作的 `count` 控制显示行数。实际验收时对比表格加载行数、报表总行数及末行。

图形查询使用 `remote.database.visual_query`。将图形定义提交到 `parameters.config.visualQuery`，设计器复用图形编辑器的 SQL 编译器，保存生成的 `sql`、`parameters` 和原始图形定义。修改时编辑 `visualQuery`，保存后同时回读图形条件和生成结果。

```json
{"visualQuery":{
  "schemaVersion":2,"database_type":"sqlite",
  "tables":[{"table_name":"source_table","fields":[
    {"field_name":"id","is_pk":true,"data_type":"integer","otl_type":"int"}
  ]}],
  "results":[{"table":"source_table","field":"id"}],
  "conditions":{"type":"condition","table":"source_table","field":"id",
    "operator":">=","otlType":"int","source":{"type":"constant","value":"100"}},
  "sorts":[{"table":"source_table","field":"id","direction":"ASC"}],
  "start":0,"count":25,"fillGrid":true,"gridTarget":"result_grid","writeTargets":false
}}
```

用实际数据库类型、表、字段、OTL 类型和同页控件 ID 替换示例。字段条件可以用 `{"type":"group","logic":"and","children":[...]}` 或 `logic:"or"` 组合。条件来源也可以是同页控件（`type:"control",controlId,widgetType`）或设备点位（`type:"address",address`）。结果列可选 `name` 别名、`aggregate`、`processing` 或首行 `output`。连接、分组和排序使用图形编辑器的 `joinRow`、`groupRow`、`sortRow` 字段。需要分页时给出稳定排序，再设置 `start` 和 `count`。

## 直接 SQL 修改和删除

按所需动作查询 `remote.database.update` 或 `remote.database.delete` 的参数。把 `sql` 和 `parameters` 写入动作的 `parameters.config`。参数数组以每个 OTL 绑定名在 SQL 中**首次出现的顺序**排列，`field` 填对应的绑定名。固定输入用字符串，控件和点位复用普通 SQL 查询的参数行格式。

```json
{
  "sql":"UPDATE source_table SET reading=:reading<int> WHERE id=:id<int>",
  "parameters":[
    {"field":"reading","source":"input","input":"25"},
    {"field":"id","source":"input","input":"101"}
  ]
}
```

删除用 `DELETE FROM source_table WHERE id=:id<int>` 和相应的 `id` 参数行。用实际表和列替换示例。修改或删除单条记录时，`WHERE` 使用全部主键列。保存后读回 SQL 及参数顺序，运行后用独立查询核对实际变更，并测试步骤的失败分支。

SQL 参数读取本页 `edit` 时，按预期值设置顶层 `dataFormat`。普通文本用 `string`，有符号整数按范围用 `int16` 或 `int32`。默认 `uint16` 会拦截负号，即使 `inputMode` 和 `contentType` 都是 `text`。验收时同时读回输入框的格式值和数据库实际接收的参数。详见[输入格式](../pages/property-input.md)。

## 图形化新增、修改和删除

查询 `remote.database.visual_insert`、`remote.database.visual_update` 或 `remote.database.visual_delete` 的动作参数。把以下形状直接写入步骤的 `parameters.config`。用与动作匹配的 `operation`，即 `insert`、`update` 或 `delete`。字段元数据来自目标库的表定义。

```json
{
  "schemaVersion":1,"operation":"update","database_type":"sqlite",
  "table":{"table_name":"source_table","fields":[
    {"field":"id","primary_key":"1","data_type":"integer","otl_type":"int"},
    {"field":"reading","primary_key":"0","data_type":"integer","otl_type":"int"}
  ]},
  "assignments":[{"field":"reading","valueSource":{"sourceType":"constant","constant":{"value":25}}}],
  "conditions":{"type":"group","logic":"and","children":[
    {"type":"condition","field":"id","operator":"==","valueSource":{"sourceType":"constant","constant":{"value":101}}}
  ]}
}
```

- 新增填写 `assignments`。修改填写 `assignments` 和 `conditions`。删除填写 `conditions`。修改和删除至少有一个等值条件，组合条件用 `and`。操作单条记录时写全实际主键各列。
- 赋值和条件均可使用原生常量、控件属性、设备点位或函数 `valueSource`。赋值还可用 `special.kind` 的 `sysdate`、`numberSequence` 或 `barcode`，序列和条码配置相应的 `special.key`。
- 赋值可填写 `output:{"targetType":"controlProperty","controlProperty":{"controlId":"<同页控件ID>","property":"value"}}`。数据库成功后才写回控件。按钮步骤的 `execution.onError` 设为 `errorBranch` 时，在 `branches.error` 处理失败，避免失败以后继续执行成功提示。

无法确定列名时记录待补字段。更新与删除使用明确范围。事务与操作错误通过步骤错误分支或 Lua 处理。

按字段溯源时可打开技能包里的[普通查询编辑器](../../catalogs/source-contracts/designer/src/workspace/RemoteDatabaseActionEditorWidget.cpp.txt)、[图形查询编辑器](../../catalogs/source-contracts/designer/src/workspace/GraphicalQueryActionEditorWidget.cpp.txt)、[图形 SQL 编译器](../../catalogs/source-contracts/designer/src/workspace/GraphicalQuerySqlBuilder.cpp.txt)和[图形更新编辑器](../../catalogs/source-contracts/designer/src/workspace/GraphicalMutationActionEditorWidget.cpp.txt)。在工具中读取时，使用 `hmi-skill://catalogs/source-contracts/designer/src/workspace/GraphicalQuerySqlBuilder.cpp.txt` 这样的完整 URI。
