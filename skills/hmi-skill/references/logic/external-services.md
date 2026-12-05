# HTTP、远端数据库与数据操作

外部接口分工程连接设置和控件交互步骤。生成时两处都配置；不要把运行环境连接成功当成生成工程的前置要求。

HTTP 站点字段在 `.tnp.settings.site`：`external_http_enabled/base_url/port/default_path/content_type/success_codes/timeout_ms/auth_mode`（每个名称带 `external_http_` 前缀）。鉴权方式以及可选用户名、token、API key、会话登录字段的准确默认和枚举见 [SiteSettingsTypes.h](../../catalogs/source-contracts/designer/src/workspace/SiteSettingsTypes.h.txt)。只有用户明确给出的实际服务器信息才写入连接配置；示例工程保持未启用或明确标记占位值。

源码→XDP 编译会把空的外部 host 字段补成设计器默认值（可能为127.0.0.1）；空地址不是禁用证明。未获现场参数的示例可明确使用文档保留地址192.0.2.10，并保持服务/report标志为字符串"0"、相关控件及事件 enabled:false、凭据为空；禁止把编译补出的默认地址当作用户服务器或自动启用连接。随包 `external-service-config` 示例经编译核对了这些值；仅配置/编译证据，不代表服务连接或SQL执行。

控件动作 `remote.http.call.parameters.config` 示例：

```json
{
  "method":"GET","useDefaultPath":false,"path":"/api/status",
  "parameters":[],
  "businessSuccess":{"enabled":false,"path":"","dataType":"string","operator":"==","expected":""},
  "responseFormat":"json","resultMappings":[]
}
```

`path` 自定义时必须 `/` 开头。HTTP 成功状态码与业务成功判定是两层：`businessSuccess` 可以检查响应字段；`resultMappings` 负责将响应写到控件/变量。`responseFormat` 支持 `auto/json/text/xml/html/binary`。参数行、映射行、advanced 字段不能根据普通浏览器 fetch 接口猜格式，应查包内 `catalogs/source-contracts/designer/src/workspace/HttpActionEditorWidget.cpp.txt` 中 `parameterRow/resultRow/value` 与运行端快照。

远端数据库连接使用 `.tnp.settings.site` 的 `remote_db_enabled`、`remote_db_server`、`remote_db_port`。工程启用 TouchNet（ICE）并设置实际中心端点后，才接入该中心的 MES 数据。详见[数据库动作](database-actions.md)。动作分 `remote.database.visual_query/visual_update/visual_insert/visual_delete` 和 `remote.database.query/update/delete`。可视化查询/修改的 `config` 含表、字段、条件及输出映射等结构；SQL 动作有其独立编辑器协议，不与可视化结构混用。按包内对应 `GraphicalQueryActionEditorWidget.cpp.txt`、`GraphicalMutationActionEditorWidget.cpp.txt`、`RemoteDatabaseActionEditorWidget.cpp.txt` 的实际序列化函数组装。修改已有查询必须保留条件和参数，不因重新生成遗漏 where 约束。

也可在 Lua 中使用包内公布的 HTTP/数据库对象，但结果集、事务、对象创建方式遵循该 API，不把 JS fetch/Promise 或 Python requests 代码写进 Lua。数据库写入应有明确事务完成/错误处理；画面显示已更新不代表远端持久化成功。

源码依据：设计器 `src/workspace/HttpActionEditorWidget.cpp::value/validate`、`RemoteDatabaseActionEditorWidget.cpp`、`GraphicalQueryActionEditorWidget.cpp`、`GraphicalMutationActionEditorWidget.cpp`；运行端 `../tn_ai_app/src/runtime/runtime_action_executor.cpp` 的 `remote.*` 分派。静态生成检查引用、类型、必填字段；实际服务端成功需交付环境验证。
