# HTTP、远端数据库与数据操作

外部接口分工程连接设置和控件交互步骤。生成时两处都配置；不要把运行环境连接成功当成生成工程的前置要求。

HTTP 站点字段在 `.tnp.settings.site`：`external_http_enabled/base_url/port/default_path/content_type/success_codes/timeout_ms/auth_mode`（每个名称带 `external_http_` 前缀）。鉴权方式以及可选用户名、token、API key、会话登录字段的准确默认和枚举见 [SiteSettingsTypes.h](../../catalogs/source-contracts/designer/src/workspace/SiteSettingsTypes.h.txt)。只有用户明确给出的实际服务器信息才写入连接配置；示例工程保持未启用或明确标记占位值。

源码→XDP 编译会把空的外部 host 字段补成设计器默认值（可能为127.0.0.1）；空地址不是禁用证明。未获现场参数的示例可明确使用文档保留地址192.0.2.10，并保持服务/report标志为字符串"0"、相关控件及事件 enabled:false、凭据为空；禁止把编译补出的默认地址当作用户服务器或自动启用连接。随包 `external-service-config` 示例经编译核对了这些值；仅配置/编译证据，不代表服务连接或SQL执行。

## 原生 HTTP 请求与回执

用 `hmi_capability_query` 的 `siteSettingKeys` 核对上面的准确站点字段。连接参数按 `project.set` 的 `section:"settings"`、`path:["site",字段名]` 保存。用 `hmi_capability_query({"actionIds":["remote.http.call","control.update"]})` 查动作。把点击事件放进 `properties.interactions`，使用 [Interaction V2 的事件和步骤结构](interactions.md)。下面是 HTTP 步骤 `parameters.config` 的常用形状。示例接收 JSON 回执，并把 `data.receipt` 写到同页标签 `lb_receipt` 的 `text` 属性。

```json
{
  "method":"POST","useDefaultPath":false,"path":"/api/scan",
  "parameters":[
    {"name":"mode","location":"query","dataType":"string","required":true,"omitEmpty":false,"source":{"sourceType":"constant","constant":{"value":"check"}}},
    {"name":"serial","location":"body","dataType":"string","required":true,"omitEmpty":false,"source":{"sourceType":"constant","constant":{"value":"DEMO-001"}}},
    {"name":"quantity","location":"body","dataType":"integer","required":true,"omitEmpty":false,"source":{"sourceType":"constant","constant":{"value":7}}}
  ],
  "businessSuccess":{"enabled":true,"path":"code","dataType":"integer","operator":"==","expected":"0"},
  "responseFormat":"json",
  "resultMappings":[{"sourceType":"jsonPath","path":"data.receipt","targetType":"controlProperty","targetControlId":"lb_receipt","targetProperty":"text","writeMode":"assign"}]
}
```

自定义 `path` 以 `/` 开头，使用站点默认路径时设 `useDefaultPath:true`。JSON 请求的站点 `external_http_content_type` 设为 `application/json`。参数位置用 `query`、`body` 或 `header`。`expected` 是配置文本，运行时按 `dataType` 与响应字段比较。目标 ID 取同页实际控件，回执值写入属性 `text`。其他响应格式为 `auto`、`text`、`xml`、`html`、`binary`。

先检查 HTTP 状态码，再判定业务成功，最后应用回执映射。需要在页面上区分结果时，给该步骤设置 `execution:{"onError":"errorBranch","retryCount":0,"retryDelayMs":0}`。在 `branches.error` 写失败状态并设 `afterHandling:"stopEvent"`，在 HTTP 步骤后接成功状态更新。失败分支可保留上一次回执。验收覆盖 HTTP 成功且业务成功、HTTP 成功但业务拒绝、HTTP 失败三种返回，并核对每次点击的请求次数。

使用 `external_http_auth_mode:"session"` 时，另设置登录路径、账号、令牌的 JSON 路径、请求头名称、前缀和缓存时长。用回环服务验收首次点击登录、后续点击复用，以及服务提前拒绝旧令牌（HTTP 401）的恢复过程。401 会使该会话失效，当次动作仍进入配置的失败分支。下一次独立操作重新登录。业务 POST 保持 `retryCount:0`，逐次核对服务端只收到一笔业务请求，避免因重发形成重复记录。

### 把 HTTP 返回的行送到表格和曲线

服务返回 `data.rows` 对象数组时，同一个 HTTP 步骤可以映射到同页 `grid` 和原生 `chart`。例如行对象 `{"sample":1,"amount":14}`，表格列的 `field` 用 `sample` 和 `amount`。静态表格可设置 `editMode:"NoEditTriggers"` 禁止手工编辑，同时保持 `readOnly:false` 以便动作写入。映射用真实控件 ID。

```json
[
  {"sourceType":"jsonPath","path":"data.rows","targetType":"grid","targetGridId":"gr1","writeMode":"replace"},
  {"sourceType":"jsonPath","path":"data.rows","targetType":"chart","targetChartId":"ch1","targetChartXField":"sample","targetChartYField":"amount","targetChartSeries":"amount","writeMode":"replace"}
]
```

全行映射省略 `targetGridField`，行对象键对应表格 `columns[].field`。需给某列单独取值时，指定实际 `targetGridField`。`replace` 替换当前数据，返回空数组时清空。`append` 保留现有行和点并追加，返回空数组时保留现有数据。

每行的 `targetChartYField` 必须能解析为有限数值。缺项、空值或无法解析的内容会进入 HTTP 动作的失败处理，避免曲线把无效数据画成 0。验收时用 `chart.export_csv` 导出实际数据点，与表格和响应一起核对。

设备地址输出、表格 `updateRow` 和高级传输选项通过设计器原生 HTTP 编辑器配置，实际结构见 `HttpActionEditorWidget.cpp` 和运行端实现。

远端数据库连接使用 `.tnp.settings.site` 的 `remote_db_enabled`、`remote_db_server`、`remote_db_port` 配置实际的 TouchNet（ICE）数据库端点，详见[数据库动作](database-actions.md)。动作分 `remote.database.visual_query/visual_update/visual_insert/visual_delete` 和 `remote.database.query/update/delete`。可视化查询/修改的 `config` 含表、字段、条件及输出映射等结构；SQL 动作有其独立编辑器协议，不与可视化结构混用。按包内对应 `GraphicalQueryActionEditorWidget.cpp.txt`、`GraphicalMutationActionEditorWidget.cpp.txt`、`RemoteDatabaseActionEditorWidget.cpp.txt` 的实际序列化函数组装。修改已有查询必须保留条件和参数，不因重新生成遗漏 where 约束。

也可在 Lua 中使用包内公布的 HTTP/数据库对象，但结果集、事务、对象创建方式遵循该 API，不把 JS fetch/Promise 或 Python requests 代码写进 Lua。数据库写入应有明确事务完成/错误处理；画面显示已更新不代表远端持久化成功。

源码依据：设计器 `src/workspace/HttpActionEditorWidget.cpp::value/validate`、`RemoteDatabaseActionEditorWidget.cpp`、`GraphicalQueryActionEditorWidget.cpp`、`GraphicalMutationActionEditorWidget.cpp`；运行端 `../tn_ai_app/src/runtime/runtime_action_executor.cpp` 的 `remote.*` 分派。静态生成检查引用、类型、必填字段；实际服务端成功需交付环境验证。
