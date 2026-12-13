# 类型化工程差量

`hmi_change_prepare` 的 `changes` 每项必须是 `contracts.json` 及 `hmi_capability_query` 发布的 kind。额外字段会被拒绝。操作使用稳定 pageId/widgetId；新控件通过本批 tempRef 引用。服务根据原生控件 schema 生成默认值，不把整页或任意 JSON 作为“完整编辑能力”。

用户只要求预演时，先用 `hmi_tool_scope` 选择 `batch`，再调用 `hmi_change_prepare` 获取实际校验回执。用户要求撤销已保存的界面变更时，当前 `ui` 作用域可直接调用 `hmi_change_undo`，参数使用原保存回执的 `operationId`。删除页面前核对现有导航，按用户授权在同一批修正或移除受影响的入口，等原生回执确认后再报告结果。

需要某条变更的精确参数时直接查 `hmi_capability_query{"operation":"page.create"}`（替换为实际 kind）。回执的 `operation.inputSchema` 与原生 prepare 的对应分支相同，`schemaHash` 用于确认这份定义，`parameterScope:"changes[] entry"` 表示它只定义一条变更。按 `invocationTool` 选择提交工具。如果回执同时给出 `nextTool` 和 `nextRequest`，先依这组参数切换作用域，再实际调用 `invocationTool`。连接模式常规写入使用 `hmi_change_apply`，显式预演和原始 MCP 使用 `hmi_change_prepare`。遇到 `not_published` 时回查实际可用 kind。

先区分操作参数与控件属性。新增空白页面使用顶层参数，例如 `{"kind":"page.create","pageId":"monitoring","displayName":"生产线监控","width":1920,"height":1080}`；`page.create` 没有 `properties`。复制已有页用 `sourcePageId`，尺寸可省略以继承源页；默认清空配对Lua并禁用页面生命周期，`copyScripts:true` 才复制原Lua字节和生命周期。复制保持控件／图片身份与未知字段，原页面不变；先用只创建新页的计划提交复制，再修改既有页。页面背景等用 `page.configure.properties`。示例页面 ID 按本轮目标替换。

连接模式优先用 `hmi_change_apply` 一次执行同样的changes；高级 `hmi_change_prepare` 也可省略expectedWorkspaceRevision。集成取得最新版本，并在并发变化时重新准备新的不可变原生操作；不更改旧计划、不会重复未知结果写入。受保护工程变更由宿主对用户委托的精确计划授权，不再弹额外确认；模型不生成token。CLI原始MCP仍要求完整版本，不照搬连接模式省略写法。

只放图库图片的一批使用 `hmi_change_apply` 的顶层 `picturePlacements`，同时传 `changes:[]`。每项放置带查询返回的完整 `placementSelection`、`pageId`、`tempRef` 和 `geometry`。同批绑定或其他控件操作再写入 `changes`。

每条 change 只使用自身 `kind` 的字段：`widget.add` 可以有顶层 `displayName`，但 `widget.setProperties` 与 `widget.setGeometry` 不接受它。已有控件改友好名称另用 `widget.setMetadata.metadata.displayName`；只改图表标题时用原生 `properties["chart.title"]`，不顺带修改控件名称。计划说明放 `changeId`，不要为描述操作增加额外字段。

新增 BCG 折线图先查询 `widgetType="chart", variantKey="line-chart"`，再以 `widget.add.widgetType="chart"`、`properties["bcg.commandKey"]="line-chart"` 创建。**不传 `bcg.kind` 或预览字段**：这些是服务补齐的内部序列化字段，不是 MCP 可写属性。下面的[图表差量](#bcg-图表的原生变体)是可复制的完整示例；不要照搬文件模式 defaults。

修正失败计划的任何参数后使用新的 `operationId`；只有完全相同参数的网络重试复用旧 ID。不要在第一次拒绝后把变化后的计划重绑到旧 ID。

## 重复区域的原生复制

成组重复时使用 `hmi_layout_repeat`。用户明确指定控件名称时填 `prototype[].displayName`，可见文案照对应控件的属性填写。不同用途且只放一次的控件用一次 `hmi_change_apply`，每个控件用自己的 `widget.add`。已有控件需要改名时，按页和真实 CID 提交 `widget.setMetadata` 的 `metadata.displayName`。

`widget.duplicate` 把一组控件按相同偏移复制，保留相对布局、图片短名、多态组、原生属性及未知字段，不让模型重写每个控件的完整JSON。先查单项operation schema；源页与目标页可相同。每个copies项指定 `sourceWidgetId` 或本计划前面创建的 `sourceTempRef`，两者只选一个，另给新的tempRef。`count`默认1；大于1时，每个输出tempRef自动加 `_1` 到 `_<count>`，偏移也乘该序号。之后可在同一计划用这些tempRef更新不同的数值/文字。

```json
{"kind":"widget.duplicate","changeId":"repeat_rows","sourcePageId":"home","pageId":"home",
 "copies":[{"sourceTempRef":"equipment","tempRef":"equipment_row"},{"sourceTempRef":"temperature","tempRef":"temperature_row"}],
 "offset":{"x":0,"y":180},"count":3}
```

这里的 equipment、temperature 必须由本计划真实 widget.add 定义，对已存在模板换成 sourceWidgetId。每份副本分配新的 widgetId、分组和事件 ID，复制组内的管道连接、已发布的控件动作目标、控件属性取值和窗口返回映射跟随新 CID。导航页和跨页入参的目的控件保留原引用，原控件和常量也保持不变。只复制部分成员时，按回执检查外部引用在目标页是否有效。页面 Lua handler 和业务点位需要单独配置。完整 ID 映射以回执 tempRefMap 为准。

## 支持的 change kind

| kind | 必填参数 | 修改范围 |
| --- | --- | --- |
| `widget.add` | `pageId,tempRef,widgetType,geometry{x,y,width,height}`；可选顶层 `displayName,readOnly`（`readOnly` 为布尔值，省略时为 `false`） | 查询已注册 control schema；补原生默认 props，生成唯一 ASCII widgetId。本轮已知的初始几何、属性和用户明确要求的友好名称一次给齐，名称放操作顶层 `displayName`，不另开提交改名。名称、实际 ID 与显示文本是三种值；只要求显示文字不顺带改控件名称。圆形/椭圆的中心文字使用 `properties.shapeText`，不额外叠 label。`properties` 只允许 `propertyDefs/optionalPropertyDefs` 中的字段及准确类型。 |
| `widget.setProperties` | `pageId,widgetId 或 tempRef,properties` | 对固定对象作字段差量。支持嵌套字段合并；不重建未请求字段。未知字段、错类型、数组元素契约缺失拒绝。 |
| `widget.setMetadata` | `pageId,widgetId 或本批 tempRef,metadata` | 修改 `displayName`、布尔 `enabled/visible/readOnly/locked`、组合编号 `group_id` 或原生设计图层 `designLayer`。图层值为 `background/main/other`，视觉堆叠顺序由 `widget.setGeometry.geometry.z` 单独设置。保存后用 `hmi_workspace_inspect` 同时读回 `designLayer` 和 `geometry.z`。 |
| `widget.setGeometry` | `pageId,widgetId 或 tempRef,geometry` | 几何只能含有限数值 `x/y/z/width/height`；宽高必须为正且在发布的安全范围内。 |
| `binding.set` | `pageId,widgetId 或 tempRef,direction,binding` | `direction=read/write`；核对控件能力。启用时显式填写 deviceId、segment、address、type（或 dataType 别名）及合法 length，不能省略 length 而沿用控件默认 1。停用可只传 `{enabled:false}`。写绑定也可在 `enabled:false` 时预留 deviceId、segment、address，不会启用写入；类型和长度可留到启用时再明确。显式指定的写目标为独立地址，不会沿用旧的“复用读地址”模式。只写 `.tui` 静态 binding，不执行 PLC 写入。 |
| `widget.delete` | `pageId`、`widgetId` 或 `tempRef` | 删除需风险 `delete`，由 trusted host 明确批准。 |
| `page.configure` | `pageId,properties` | 支持 PageDocument 发布的名称、尺寸、标题、背景、层级、启动图标和语言。`printReport` 按键更新报表配置，启用时自动采用纸张画布，详见[分页报表模板](../logic/network-and-deployment.md#分页报表模板)。`lifecycle` 接收完整原子的 UTF-8 文本，详见[页面生命周期](../pages/lifecycle.md#内部-mcp-配置)。先查安装版字段和值域。 |
| `page.create` | `pageId,displayName,width,height` | 使用 native PageDocument 默认序列化；不能选择任意路径。 |
| `page.delete` | `pageId` | 删除需风险 `delete`；首页必须在同批通过 `project.homePage.set` 改到仍存在的页面。 |
| `script.patch` | `pageId` 与 `edits:[{oldText,newText}]` 或 `sourceText` | 小改动优先唯一文本锚点，由宿主确定原始哈希；提供哈希时仍作精确校验。完整替换既有脚本需要 `expectedSourceHash`，计划中新建空页可省。沿用原编码、语法、发布 API 和风险校验。 |
| `project.set` | `section,path`，另含 `value` 或 `unset=true` | `section` 限于 `settings/history/events/recipes/pidLoops/displayName`。每段 path 和 value 对照发布的 TNP JSON Schema；无法解析的 `$ref`、未知属性和值类型拒绝。unset 是删除操作；PID 配置需 `external_write` 审批，不能当成普通自动应用。 |
| `project.homePage.set` | `pageId` | 固定首页引用；必须指向提交后存在的页面。 |
| `device.create` | `selectionId,expectedCatalogVersion,selectedMetaSha256,deviceCode,displayName,connection`，可选 `enabled` | 外部 TCP/COM 设备静态配置，服务分配原生数字 ID。`enabled` 默认为 `true`，明确要求停用时传 `false`。驱动、参数和连接字段以选中元数据为准。 |
| `device.update` | `deviceId,expectedDeviceSourceSha256,selectionId,expectedCatalogVersion,selectedMetaSha256`，以及需要修改的 `deviceCode/displayName/connection/parameters/enabled` | 更新请求的原生字段并保留点位、成员及其他字段。启用状态使用布尔值 `enabled`，服务据此维护 `featureFlags`。部分连接更新仍要校验完整的有效 TCP/COM 连接。 |
| `device.delete` | `deviceId,expectedDeviceSourceSha256` | 外部设备删除需宿主对精确准备计划批准；项目、页面、Lua或其他设备仍引用时零写拒绝，不级联删除绑定、点位或成员。 |
| `device.point.create` | `deviceId,expectedDeviceSourceSha256,selectedMetaSha256,tempRef,name,segment,address,dataType,length`；外部设备还需`selectionId,expectedCatalogVersion,accessMode` | 新建本地HMI或已有外部TCP/COM设备点位，服务分配稳定数字pointId。本地使用地址级meta hash，外部使用目录级meta hash并逐点原生验证；一批一个设备。 |
| `simulation.range.configure` | `pointId,simulationRange`，外部点另传实际 `deviceId` | 按已保存标量点位配置本工程仿真量程。本地点可省略 `deviceId`。 |
| `device.point.update` | 已保存的本地或外部点位用 `deviceId,pointId,expectedDeviceSourceSha256` 和需修改的名称、描述、采集周期、上报或点位 Lua 字段。外部点位可传 `byteOrder`，例如 `"CDAB"`，或传 `"0"` 恢复驱动解码结果。本地还可用本批新建点的 `tempRef`。 | 本地修改段、地址、类型或长度需新目标的地址级 `selectedMetaSha256`。通用 Modbus 改址还需目标显示地址、目录级指纹和预检返回的全部 `binding.set`。外部点位的 ID、段、类型、长度和权限保留。 |
| `device.point.delete` | `deviceId,pointId,expectedDeviceSourceSha256` 均从保存工程的 `device_points` 查询取得 | 支持本地 HMI 和已验证坐标的通用 Modbus TCP/RTU。删除前检查成员、显式点位 ID、活动地址绑定及 Lua 引用。外部点位须先单独保存解绑或迁移，再用最新设备文件哈希申请删除。外部删除批次只包含同一设备的点位删除。动态 Lua 点位 ID 需要独立核对。 |

## 本地 HMI 点位与混合批量操作

连接模式新增已知地址和类型的本地点位，直接用下文的 `hmi_local_plc_apply`。使用原生 MCP 或缺少某类字段规范时，才用 `hmi_capability_query` 查询所需操作。内置设备 ID 为 `"0"`。已有外部 TCP/COM 设备支持新增点位，流程见[元数据驱动创建](../devices/ai-configuration-authoring.md)。

## 外部设备：选择、源配置和后续修改

完整操作 schema 见 [device-operations.json](../../catalogs/mcp/device-operations.json)，查询参数见 [device-query-methods.json](../../catalogs/mcp/device-query-methods.json)。`device.*` 是源工程配置，不是设备通信；不要为“测试是否正常”自动扫描、连接或读写PLC。

1. 从 `hmi_device_catalog_query` 的小分页挑选准确安装驱动、型号和 `tcp/com` 协议。使用回执中的 `selectionId` 精确查询，只展开被选中的连接、参数和段契约；不要根据端口猜厂商/型号。分页沿用目录指纹；指纹变化重取，不继续拼旧页。
2. 新建使用回执的 `catalogVersion` → `expectedCatalogVersion`、`selectedMetaSha256` 原值，以及用户要求的 `deviceCode/displayName`。`connection` 只含该协议发布的字段。TCP使用`ipAddress`或兼容别名`host`之一，不能同时传；端口范围1..65535。COM端口号使用原生选择器的1..256，波特率/数据位/停止位/校验以该插件meta与原生选择器共同允许值为准，不把泛化schema范围当任意合法选择。
3. 创建返回的实际 `deviceId` 才是后续对象身份。路径由工程清单设备目录和服务推导，不写死 `device/1001.json`、驱动路径或机器盘符。未指定location时沿用原生默认；需要新location时只用当前schema的 `locationId/displayName/locationCode` 对象。
4. 修改前用 `hmi_device_catalog_query(deviceId=实际ID)` 取得本轮 `deviceSourceSha256` → `expectedDeviceSourceSha256` 和准确选择/目录/meta指纹。例如只改名字传`displayName`；只改TCP端口传`connection:{port:新值}`，不要把整段原设备JSON回写。下一批重新读取当前hash/revision；发生冲突使用新operationId和新计划，不把改参数后的重试重绑旧ID。
5. `parameters` 只使用查询公布的可编辑参数名/选项与原生文本值。driver/model/protocol、传输上限、deviceId由服务控制。不要传未发布字段，更不要用`enabled:false`或featureFlags宣称采集已停用：当前这些字段未作为此操作的运行端有效开关发布。

主机名来源要单独说明：设计器IP编辑框接受文本，但当前元数据连接校验器只证明字面IPv4/IPv6。保存非字面TCP主机名必须显式`sourceOnly:true`，回执保留原生校验拒绝及运行兼容性未知；不能用占位IP、DNS结果替换原值或声称已连通。查询保留原始TCP/COM联合持久化字段，只对选定协议的有效字段校验；不因诊断读取而改文件。字面IP/COM不使用sourceOnly绕过校验。

每批仍由 prepare、宿主检查、commit 和设计器刷新处理。精确字段、设备源 hash、meta hash、变更路径和幂等回执必须一致。源保存、界面刷新、运行端采集和 PLC 连接各有验收证据。可以在一个已支持的混合批次新增或修改设备配置和页面几何或绑定。外部点位新增和通用 Modbus 改址使用各自的点位契约。

新增外部点位前先提交设备。用 `hmi_device_catalog_query(deviceId=实际ID)` 取得当前 `deviceSourceSha256`、`catalogVersion`、`selectionId`、目录级 `selectedMetaSha256` 和该协议的段规则，同一设备的新增批次可复用这组指纹。`device.point.create` 逐点提供名称、segment、原生选择器显示地址、dataType、length 和 `accessMode:read/write/readWrite`。服务验证地址语法、范围、类型、权限和长度，负责分配 ID、转换 Modbus 地址并保存原生字段。标量 length 为 1，String/Raw 按元数据允许的长度。已有点、未知字段和其它设备保持原值。外部点位改址优先使用[设备与点位工具](../devices/ai-configuration-authoring.md)。

设计器对话默认工具列表提供 `hmi_local_plc_apply`。地址和类型已知时直接提交整批，宿主取得源版本和地址元数据。地址用完整格式，如 `LW31` 或 `LB2`。保存回执的 `points[].pointId` 是后续 Lua 使用的实际 ID。

```json
{"operationId":"add-flow","points":[{"name":"流量","address":"LW31","dataType":"UINT16","simulationRange":{"min":"0","max":"2500","defaultValue":"620"}}]}
```

`STRING` 或 `RAW` 点位通过 `length` 指定字节数。`LW`、`RW` 每个字占两个字节，地址分配时将字节数除以二并向上取整。下面的点位占 `LW60` 至 `LW65`，下一个独立点位可从 `LW66` 开始。回执包含点位 ID 和长度，绑定时按实际点位类型及长度提交。标量点位的 `length` 默认为 `1`，`simulationRange` 用于数值点位。

```json
{"operationId":"add-color-feedback","points":[{"name":"颜色反馈","address":"LW60","dataType":"STRING","length":12}]}
```

需要采集周期等高级字段时，使用 `hmi_change_apply` 提交原生 `device.point.create`，提供 `deviceId:"0"`、唯一 `tempRef`、`name`、`segment`、`address`、`dataType`、`length`。宿主批量解析原生哈希。`displayName` 和 `description` 是可选字段。只填 `displayName` 时也用它作为 `name`。

本地 PLC 仿真点可在 `device.point.create` 内附带 `simulationRange`，随点表保存至同工程的 `simulation.json`。已有点位使用 `simulation.range.configure`，提供实际 `pointId` 及同一 `simulationRange`。外部点还需提供实际 `deviceId`。数组可一次提交多个点位。量程只需要 `min`、`max`、`defaultValue` 十进制字符串，以及浮点可选 `floatSize`。实际地址、数据类型和长度由宿主取自点位。[配置规则与示例](../devices/simulation-and-monitoring.md)

直接使用原生 prepare，或确需查询类型和长度时，用 `hmi_device_meta_query` 一次传入 `queries:[{segment,address}, ...]`。`deviceSourceSha256` 为当前批的设备文件指纹，`results` 按请求顺序返回每个选中地址的 `selectedMetaSha256`。每项 `contractIndex` 引用共享 `contracts` 中的类型和长度规则。查询旧单地址格式时，仍可传 `segment/address` 与已有指纹复核。设备文件由工程清单决定。

同一查询现在也能读取已有外部 TCP/COM 设备的精确地址契约并验证 `pointCandidate`，详见 [方法和边界](methods-and-permissions.md#外部设备的精确地址查询)。这是只读能力；查询中的 `selectedMetaSha256` 是精确地址级hash，`catalogSelectedMetaSha256` 才是目录级hash。外部point.create用目录级hash，本地point.create用地址级hash，二者不能混用。查询与静态创建均不证明运行端类型、位段、字节序或真实通信通过。

| point create/update 可选参数 | 原生字段与准确含义 |
| --- | --- |
| `getCycleMs` | `get_cycle`；非负整数毫秒。`0` 使用运行器的 1000ms 默认，不表示停止采集。不是旧 `sampling.periodMilliseconds` / `collect_interval` 的别名。 |
| `cycleReportType` | `cycle_report_type`；整数 `0/1`。`0` 表示周期上报关闭，即使保留正数间隔。 |
| `cycleReportTimeMs` | `cycle_report_time`；非负整数毫秒，与 type 分开保存。5 秒写 `5000`，不能按旧 `cycleSeconds` 名字写成 `5`。 |
| `changeReportType` | `change_report_type`；整数 `0/1`，变化上报与周期上报可以独立组合。 |
| `enableLua` | `enable_lua`；JSON 布尔值，不传字符串或数字冒充。 |
| `luaScript` | `lua_str`；完整脚本文本。prepare 只做语法及发布 API 检查，不执行脚本；当前值是 `value`，返回值是处理结果。启用、修改脚本或改变执行周期涉及写 API 时，风险由宿主审批，不能由模型批准。 |

下面是 `changes[]` 示例，地址/类型/元数据 hash 必须用本工程查询结果替换，不能照抄占位或假定所有段支持 UINT16：

```json
[
  {"kind":"device.point.create","changeId":"add_pressure_point","deviceId":"0",
   "expectedDeviceSourceSha256":"<actual-device-file-sha256>",
   "selectedMetaSha256":"<actual-selected-address-meta-sha256>",
   "tempRef":"pressure_point","name":"Pressure","description":"压力演示点",
   "segment":"LW","address":"0","dataType":"UINT16","length":1,
   "getCycleMs":1000,"cycleReportType":0,"cycleReportTimeMs":5000,
   "changeReportType":1,"enableLua":false,"luaScript":""},
  {"kind":"device.point.update","changeId":"rename_pressure_point",
   "dependsOn":["add_pressure_point"],"deviceId":"0",
   "expectedDeviceSourceSha256":"<same-batch-device-file-sha256>",
   "tempRef":"pressure_point","name":"Pressure_01"}
]
```

成功提交回执的 `tempRefMap.pressure_point` 包含实际保存的 `deviceId/pointId`。提交后把这里的 `pointId` 用于 `ui:readByID`、`ui:writeByID`，跨轮可按原 `operationId` 取回执。控件目标使用实际 `widgetId` 或其自己的 `tempRef`。读绑定直接使用已校验的 `deviceId/segment/address/type/length`。同批可合入 `widget.setGeometry`、`widget.add` 或 `binding.set`。修改同一批的任一字段后换 operationId；后序条目无效时整批不提交。

类型与长度回放同步原生 `data_type/data_type_name`、`data_len/data_length`，上报摘要随原生字段更新；未请求的未知字段及 false/0 保留。`byte_code` 的运行消费尚未形成闭环，当前不作为可写 point 参数公开，不能声称设置它已改变采集解码。完整源格式单位与兼容优先级见[点位源格式](../devices/points-and-members.md)。

## 工程级字段路径（section-relative）

工程公共 Lua 使用 `section:"commonFunctions"`；缺省未存储时按原生空数组查询。`path:[]` 可替换完整 typed 模块数组，整数下标可修改/删除现有模块或在末尾追加；源码、真实导出名及可选 checksum 必须一致。不要把安装目录 `hmi_common.lua` 当工程模块。完整保存、加载和跨页调用规则见[工程公共 Lua 模块](../logic/functions.md#工程公共-lua-模块)。

`project.set` 的 `section` 已选择 `.tnp` 的顶层字段，`path` 是该字段内部的路径，不是整份工程的 JSON Pointer，也不是点分隔字符串。对象键用 JSON 字符串，数组位置用非负 JSON 整数；`0` 与 `"0"` 不等价。`history/settings` 通常是对象，`recipes/events` 是数组，必须以实际源数据和本轮发布的 schema 为准。

例如源字段 `.tnp.history.groups[0].samplePeriodMs` 和 `.tnp.recipes[0].records[0].values.target_temperature`，在确认实际数组位置、字段及类型后，最小差量分别为：

```json
{"kind":"project.set","section":"history","path":["groups",0,"samplePeriodMs"],"value":6000}
```

```json
{"kind":"project.set","section":"recipes","path":[0,"records",0,"values","target_temperature"],"value":125.5}
```

第二例以实际配方声明 FLOAT/REAL32 字段为前提，不能套给整数类型。两个 `0` 是从本轮原始数组读取的位置，不是固定配方或固定记录：先按真实 `recipeId/recordName` 找到对象，再使用它们在原数组的整数下标；不要将名称、筛选结果的新下标或字符串 `"0"` 写入 path。同一批多个字段用多条 `project.set` 差量，保留未请求的配方字段、记录、目标和历史配置，不整段重写数据来绕过路径错误。

`section:"recipes"` 时，`["recipes",0,...]`、`["reactor_standard",...]` 和 `["0","records","0",...]` 都不是上面的合法路径。收到路径错误时，定位返回的具体段，按 section 内的实际对象/数组类型修正，用新的 operationId 准备；不反复试名称、索引字符串或未发布的参数。

### 从空工程新增配方或追加记录

支持此能力的安装版本会在 `hmi_capability_query(operation="project.set")` 的 path 说明发布末尾追加规则。`section:"recipes"` 中，最后一个数组下标等于当前数组长度时，追加一个完整、经过 schema 及原生配方值校验的对象。例如当前 `recipes:[]`，使用 `path:[0]` 和完整配方对象作为 `value`；已有配方的 records 长度为 3 时，用 `path:[<实际配方下标>,"records",3]` 和完整记录对象追加。参数、记录、值与本地地址仍按本轮 schema 查询，不能仅传配方名称。

不能跳过下标、自动创建不存在的父配方，或对追加位置 unset；`path:[]` 仍不是配方整数组替换入口。每次提交后重新读取数组长度和 revision；同一批连续新增的下标按该批前序变更后的长度计算。旧版本未发布此规则时应报告能力缺口，不反复尝试空路径或稀疏下标。

### PID 配置

先用 `hmi_project_data_query` 查询 `pidLoops`、真实设备和地址能力，再从本轮 schema 获取完整字段。仅修改已有循环的设定值时使用 `section:"pidLoops",path:[<原数组下标>,"sp","value"]`；同一批其它字段用独立差量，循环身份取实际 `id`，不得猜数组下标。

新增循环时，`section:"pidLoops",path:[]` 表示替换整个循环数组。保留查询到的其它循环和未请求字段，将完整原生循环配置追加到数组中；不是提交一个只有名称/增益的对象。新循环省略 `enabled` 时按禁用保存，但推荐明确 `enabled:false`。PID 的全数组替换不意味着其它 section 也接受空路径。源工程中的未知字段只允许原样保留；不能新增或改写未发布字段来扩展 PID 功能。

`pv`、设备来源的 `sp.address`、`mode.address`、`manualOutput.address` 是读来源；`out`、`statusOutput.address` 是写目标。地址保留原生 `deviceId/segment/address/type/length`；长度以真实协议契约为准，不从 FLOAT 类型臆算。可使用用户明确提供且通过当前设备协议校验的手工地址，不要求先创建采集点。用户未给出且工程也无依据时不能臆造地址。

常量设定值 `sp.source:"constant"` 和禁用的可选地址包装可以保留原生 `address:{}`；设备设定值或 `enabled:true` 的地址包装必须完整。循环的算法、周期、方向、启动模式、增益、积分/微分、限值、超时和故障策略均以 schema 和原生校验为准。

PID 配置有后续设备输出风险，准备后必须由受信宿主对精确计划批准。模型不能签发审批；保存禁用配置、生成 XDP 或源检查通过均不等于控制器运行、物理 PLC 输出或整定安全已验证。

局部修改用 `hmi_context_prepare.luaTarget` 读目标函数或挂接，再用 `script.patch.edits` 提供唯一、逐字匹配的旧文本和替换文本。宿主从当前事务快照读完整脚本，校验锚点唯一性，并记录原字节哈希。锚点无命中或重复时重新查询对应函数；必要时加上相关上下文来消除歧义。

使用 `script.patch.sourceText` 整份替换已有脚本时才读取完整基线。用 `hmi_script_read` 的 UTF-16 `nextOffset` 分块读取（每块至多 16384 代码单元），按顺序拼接到 `complete=true`，并核对各块共享的 `workspaceRevision/sourceHash` 及编码往返结果。续读和整份替换都用首块的原字节 `sourceHash` 作为 `expectedSourceHash`。宿主为两种写法统一保留原编码和换行风格。

设备 JSON 点位的类型名是 `points[].dataType`，页面原生读/写绑定保存的是 `props.readDevice.type` / `props.writeDevice.type`。查询设备后将点位类型用于 binding 的 `type`，不要仅给页面写 `dataType`。MCP 为兼容也接受 binding 输入的 `dataType` 别名，但会规范为原生 `type`；同一次请求同时给出两个不同类型会拒绝。已有 `dataBindingConfig` 的读绑定会复用设计器的合并逻辑，同步 `source.type/length`，其它未请求字段保留。文件模式也必须遵循这一区别，不能把设备 JSON 原样当页面绑定。

启用绑定前可一次查询 `hmi_capability_query(operation="binding.set")` 与目标设备的 `device_points`，然后逐项核对 `deviceId/segment/address/dataType/length`。`length` 原样沿用所选点位的声明值；其单位由该协议插件契约定义，不能仅因 `FLOAT` 就自行推算为 1 或 2。手工地址绑定同样必须明确提供真实长度。提交后回读原生 `readDevice.type/length`（或 writeDevice），并对照点位元数据，不能只核对地址与类型后声称完整绑定正确。通过 `widget.add/setProperties` 启用绑定也不得省略显式长度；不相关的旧 TUI 编辑不会因此自动改写已有绑定。

所有 change 可有 `changeId` 与 `dependsOn[]`。依赖必须引用同批真实 changeId；缺依赖和环阻止整个批次。使用 tempRef 的操作会自动依赖定义它的 `widget.add`。同字段相同值允许重复提交，同字段不同值拒绝，不使用“最后一个值胜出”。

`dependsOn` 是 `changes[]` 内单条变更的字段，不是 `hmi_change_prepare` 的顶层字段；同样，控件 `displayName` 属于对应 `widget.add`，不是整批计划名称。顶层只传当前工具 schema 发布的参数。按功能分批时，每批用完整 JSON 与最新 revision；修改了被拒计划的参数就换 operationId，不把半截输出或旧 tempRef 拼到下一批。

## 批量添加和 tempRef 示例

内置 `hmi_change_apply` 的 `widget.add` 使用原生新增契约，提交唯一 `tempRef`、`pageId`、`widgetType` 和 `geometry`。永久 CID 由设计器分配，保存回执的 `tempRefMap[临时引用].widgetId` 才能作为另一次提交的 `widgetId`。

先从 `hmi_capability_query(widgetType="label")` 取属性字段和默认。以下例子省略查询结果中的 workspaceRevision：

```json
{
  "operationId": "panel-labels-20261004-01",
  "expectedWorkspaceRevision": "<64-char-revision-from-inspect>",
  "changes": [
    {
      "kind": "widget.add",
      "changeId": "add-title",
      "pageId": "home",
      "tempRef": "title",
      "widgetType": "label",
      "displayName": "状态标题",
      "geometry": {"x": 40, "y": 40, "width": 320, "height": 48},
      "properties": {"text": "设备状态"}
    },
    {
      "kind": "widget.setProperties",
      "changeId": "title-style",
      "dependsOn": ["add-title"],
      "pageId": "home",
      "tempRef": "title",
      "properties": {"textStyle": {"size": 20, "bold": true}}
    }
  ]
}
```

准备回执给出 `tempRefMap.title.widgetId`。只有回执中的同一 `planHash` 可以提交。重复控件的每个新增对象都有单独 `tempRef`、可核对数量和 ID；遗漏对象不能由“JSON 可解析”替代为完成。

`tempRef` 只属于定义它的本批计划，提交后或重启后修改已有对象使用真实 `widgetId`（从回执或本轮 inspect 读取），不能继续使用旧批次的 `tempRef:"title"`。`operationId` 也不是页面/任务的永久标识：同一 ID 只重试完全相同的计划；修正字段、替换目标 ID 或其它参数后，保留旧失败回执并用新 ID 重新准备，不重绑原 ID。相同计划的网络重试仍保持原 ID，以便幂等对账。

例如已有控件需要改友好名称时，用 `{"kind":"widget.setMetadata","pageId":"home","widgetId":"<实际ID>","metadata":{"displayName":"状态标题"}}`；显示文字仍用 `widget.setProperties.properties.text`。不要把 displayName 塞进 properties，或为改名字删除重建控件；Lua 和绑定继续引用同一个稳定 ID。使用前以本轮 `hmi_capability_query(operation="widget.setMetadata")` 确认安装版本的支持，旧版本缺此 kind 时不得伪造成功。

整批只有 `script.patch` 时，MCP 在原始隔离快照上进行原生 dry-run 预检，只写由原生 pageId 解析的目标 `.lua`，再验证编码往返、目标内容及全文件差异允许集；不会顺带格式化 `.tui/.tnp` 或创建 `simulation.json`。已有页面同批重复脚本 patch 当前拒绝；相同源码的无改动请求可以返回空 changedPaths，不产生伪修改。

已有 widget 的 `setProperties/setMetadata` 与 `script.patch` 同批时，当前窄范围为 `mutationScope=page_widget_lua`：按同一分类器预检并恢复未请求的页面包络/兄弟控件/manifest/simulation，目标Lua保留原编码与字节hash，只改变明确请求的TUI字段和Lua文件。此路径必须用实际widgetId，不带tempRef；不能把这条已验证规则扩大为任意新增、删除、几何、项目配置和脚本混批。

### 新页脚本基线

`page.create` 会自动生成空的同名 `.lua`。仅要求静态页面或保存配对文件时，不需要 `script.patch`，也不为说明任务添加脚本注释；真正要求事件或脚本行为时才附加它。

同批先 `page.create` 再为该新页 `script.patch` 时，直接提供 `sourceText`。新页虚拟 Lua 初始为空，首次可省略 `expectedSourceHash`，服务自动建立对 `page.create` 的依赖。若同批还有后续整份替换，用上一条虚拟脚本的 UTF-8 字节哈希。分批创建后按已有页面流程读取实际脚本；哈希冲突时重读同一个目标页。

整批只有新增页面以及这些新页的 configure/控件/绑定/Lua 时，prepare 的 `mutationScope=page_create`。服务在隔离 stage 恢复所有已有文件的原始字节及 `simulation.json` 原有字节或缺失状态，只允许新增 `.tui/.lua` 配对与 manifest 的 `settings.pageOrder` 引用追加；没有脚本内容也创建空的配对 Lua。旧首页、页面引用和未知 false/0 字段保持不变。混入旧页修改、删除或项目配置不走这个窄范围规则，仍需分别核对实际差异，不能把 page_create 保护推断为任意混合计划都安全。

## 管道连接差量

先查询当前安装版 `hmi_capability_query(widgetType="pipe", fieldPaths=["pipe.connections"])`。只有返回严格嵌套对象定义时才准备连接；旧版本未发布此字段时应报告能力缺口，不改用旧类型或任意 JSON 绕过。

新管段先批量创建，取得回执中的真实 widgetId，再以新的 revision/operationId 同批设置双方连接。`peer_id` 必须是真实同页 pipe ID，不能写上一批 tempRef。以下两条 `changes[]` 以直管 A.end 与 B.start 相接为例，所有占位须替换：

```json
[
  {"kind":"widget.setProperties","pageId":"<actual-pageId>","widgetId":"<actual-A-id>",
   "properties":{"pipe.connections":{"end":{"peer_id":"<actual-B-id>","peer_endpoint":"start"}}}},
  {"kind":"widget.setProperties","pageId":"<actual-pageId>","widgetId":"<actual-B-id>",
   "properties":{"pipe.connections":{"start":{"peer_id":"<actual-A-id>","peer_endpoint":"end"}}}}
]
```

端点名称由各自管型决定，不能按屏幕方向猜。完整 map 中保留其他仍需存在的连接；拓扑必须互反且引用正确，最终世界坐标端点也必须相接。连接不会自动吸附或移动控件，必要几何调整用同批 `widget.setGeometry` 差量；错误详情的原生端点/接缝报告用于修正，不能通过删除连接或改成图片声称管网已完成。普通独立管段仍合法，旧三键仅保持兼容，不自动迁移。形状、旋转、介质与验收规则见 [管网](../pages/pipes.md)。

## 控件事件配置

先查目标类型的 `hmi_capability_query(widgetType="button")`。`interactionV2` 的支持状态和 `supportedTriggers` 是该类型的真实范围；`unsupported/partial` 不等于可用。普通查询只返回控件摘要及按需引用，配置交互时以 `domain="interactionV2"` 获取完整动作/参数合同；不要把延迟引用当作支持被删除或猜参数形状。批量上下文中的共享目录引用是本次上下文根部的 JSON Pointer，按其 `sha256` 定位。

`interactionV2.parameterValueContracts` 给出参数实际JSON形状，而不只有类型名字。离线对应[参数值合同](../../catalogs/config/interaction_parameter_values_v2.json)。同一类型在不同action/key的例外查 `actionKeyRules`；例如target是字符串还是设备地址对象取决于动作，不能只按单词猜。

交互写在 `properties.interactions`，不是 `properties.events` 或工程报警 events。`widget.setProperties` 不接受操作顶层 `displayName`；友好名称另用 `widget.setMetadata.metadata.displayName`，需要描述本次操作时使用 `changeId`，不要增加未发布字段。

提交时把 `changes`、`events`、`steps` 以及公共函数的 `inputs`、`outputs` 作为实际 JSON 数组。交互中要读写新控件属性时，先保存控件并从 `tempRefMap` 取得实际 CID，再用 `widget.setProperties.properties.interactions` 更新已有按钮，保持按钮 CID 和已存在的事件 ID。嵌套 `controlId` 和 `control.update.target` 都使用实际同页 CID。

下面是一条 `changes[]`，目标按钮和标签都必须已存在于同页；替换两个占位 ID。此例只是配置将来的点击效果，不是现在执行点击：

```json
{
  "kind": "widget.setProperties",
  "changeId": "configure_status_click",
  "pageId": "home",
  "widgetId": "<actual-button-widgetId>",
  "properties": {
    "interactions": {
      "schemaVersion": 2,
      "events": [{
        "id": "status_click",
        "enabled": true,
        "trigger": {"type": "click", "parameters": {}},
        "steps": [{
          "id": "set_status_text",
          "actionType": "control.update",
          "parameters": {
            "target": "<actual-label-widgetId>",
            "property": "text",
            "value": {"sourceType": "constant", "constant": {"value": "RUNNING"}}
          },
          "execution": {"onError": "stopEvent", "retryCount": 0, "retryDelayMs": 0}
        }]
      }]
    }
  }
}
```

已有事件和步骤按稳定 `id` upsert，省略不是删除；下一次修改复用该 event/step ID 和实际 widgetId。当前 event/step 删除及 nested tempRef 尚未公开支持，一个 widget 在同批只放一份 interactions patch；其它普通属性可合到同一 properties 对象。`control.update.target` 必须是字符串，不是 `{widgetId:...}`；完整参数和值源形状见 [动作参数](../logic/actions.md)。无需改脚本就不要附加 script.patch。

查询文档使用真实 URI：`hmi-skill://references/mcp/typed-changes.md`、`hmi-skill://references/logic/actions.md` 或 `hmi-skill://references/logic/interactions.md`。`hmi_knowledge_query.limit` 计命中文件数量、最大100；`maxBytes` 才是字节预算。整份参考按[技能正文读取示例](index.md#技能正文读取示例)读取，预算只放请求顶层，未读完原样回传 `nextRequest`（优先按完整参数续读；旧 `nextRead` 仍可原样放入 `files[]`）；不反复猜文件后缀或混用两个工具的 limit 含义。

## BCG 图表的原生变体

先查 `hmi_capability_query(widgetType="chart", variantKey="line-chart")`；使用返回的 `selectedVariant.propertyDefs/propertyPaths/defaultProperties`，不要合并其它图种的字段。`line-chart` 是真实命令，`chart-line` 不是。新增仍是 `widgetType:"chart"`，公开选择器是字面键 `bcg.commandKey`；服务补原生预设和内部 `bcg.kind`，模型不传 kind/previewPreset/chartPreviewPreset。

以下是单条 `changes[]`，可与同页其它控件合并准备；pageId、revision、tempRef 按本轮实际范围填写：

```json
{
  "kind": "widget.add",
  "pageId": "home",
  "tempRef": "temperature_trend",
  "widgetType": "chart",
  "geometry": {"x": 40, "y": 120, "width": 640, "height": 360},
  "properties": {
    "bcg.commandKey": "line-chart",
    "chart.title": "温度趋势",
    "chart.series": ["入口温度", "出口温度"],
    "axis.y.name": "温度",
    "legend": {"enabled": true, "position": "right"},
    "value": [{"x": "08:00", "y": 21.5, "y2": 24.5}, {"x": "08:01", "y": 22.25, "y2": 25.0}]
  }
}
```

`axis.y.name`、`chart.title`、`chart.series` 都是原生字面键；`legend` 是嵌套对象。不要写 `yAxis.title.text` 或把字面键改成嵌套 chart/bcg 对象。已有图表先 inspect 取其真实 commandKey，setProperties 只传本轮变化；不会重新覆盖未请求的预设、几何或未知旧字段。现有图表跨 commandKey 的替换尚无完整公开变体替换契约，应如实报告，不静默重建对象。

value 的元素必须匹配所选图种的实际 itemSchema。折线/面积/柱/条等多系列图支持已声明的可选 y2..y5；名称数组不生成数据。range 模式的 y2 是区间上端而非另一系列，y3..y5 不应拿来表达更多区间。股票、箱线、气泡和三元图有不同列义，不能共用折线样例。默认行只是样例，不能把样例的每个列都解释为必填；未知列和错类型仍拒绝。xValue 只在返回 schema 声明时使用。完整语义见 [图表与仪表](../pages/property-charts-gauges.md)。

## 版本和工作区限制

pageId 是 TUI 内部 ui_code，不是文件路径。widgetId 必须来自 inspect 或当前准备返回。修改前的 workspace revision 必须精确匹配。prepare 期间任何文件变化都使 plan 失效；拆批后的新 revision 只能由已核实的上一批收据衔接，再重新 prepare。

序列化只用产品 `PageDocument`/`ProjectDocument` 与 SourceProjectPatchService。若受影响 TUI 含 native model 当前无法保留的顶层字段，prepare 会以 `page_fields_would_be_lost` 拒绝，不能静默删字段。Lua/控件之间未发布的高级数组元素 schema、设备驱动参数等也报告缺口。

外部create的address使用`pointAddressInput`公布的原生显示坐标；prepare回执address为存储offset，displayAddress才用于与用户需求核对。Modbus不得擅自追加区域前缀；坐标约定不明确时提问，详见[地址坐标与保存核对](../devices/ai-configuration-authoring.md#地址坐标与保存核对)。
