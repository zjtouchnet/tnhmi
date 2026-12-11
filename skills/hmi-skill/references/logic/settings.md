# 项目属性、工程设置与外部 Modbus 服务

普通站点设置在 `.tnp.settings.site`，其值由 `SiteSettingsValueMap` 存成**字符串**。布尔设置通常为 `"0"/"1"`，端口/整数也按字符串保存；不要与同层 operationRecord 的 JSON boolean 混淆。

```json
{
  "site":{
    "sys_name":"生产监控","current_lang":"cn","sys_log_level":"info",
    "sys_runtime_home_mode":"single","sys_auto_logout_enabled":"1",
    "sys_auto_logout_timeout_minutes":"10"
  },
  "pageOrder":["overview.tui","manual.tui"],
  "modbusServerMappings":[],
  "globalTimers":[]
}
```

完整设置分类入口见 [设置分类索引](settings-index.md)；当前可配置的104项键、默认值、枚举和范围从包内 [site-settings.json](../../catalogs/site-settings.json) 的 `fields` 查阅，数量按唯一 `setName` 核对、升级后以实际目录为准。它是调用 `siteSettingDefinitions()` 后导出的最终返回结果，已包含动态语言/时区枚举及源码末尾过滤，不需要安装设计器、Qt 或拥有代码仓库；目录存在不表示该项已经完成运行验收。

按 `fields[].setName` 查字段；`defaultValue` 是字符串，`options[].value` 是落盘值，`options[].label` 仅为显示文案；`minimumValue/maximumValue` 按字段 `editorKind` 解读，不能把所有 0/0 当成仅允许零。`groupName/sectionName` 用于分类检索。详细实现溯源可再读 [SiteSettingsTypes.h 快照](../../catalogs/source-contracts/designer/src/workspace/SiteSettingsTypes.h.txt)。按请求查相关类别，不要把整个默认表盲目覆盖到已有项目。

该定义表覆盖系统/语言、HMI 属性、屏保/背光、启动宏、自动退出、远端数据库、HTTP 调用、采集上报、文件/数据保留、网络接口等。一个字段存在不代表所有硬件都有相同能力，选择工程的目标机型支持项。

## 在设计器中用 AI 修改

设定工程启动页时，用 `hmi_workspace_inspect` 核对 `project.homePageId` 与页面 ID，再提交 `{"kind":"project.homePage.set","pageId":"目标页面ID"}`。单次画面跳转使用 `page.navigate`。若验收临时改了启动页，请保存并回读原 ID。

1. 按下表选定功能入口。用 `hmi_project_data_query({"queries":[{"section":"settings"}]})` 读当前已保存值和 `workspaceRevision`。核对默认值、枚举或范围时，只向 `hmi_capability_query` 传 `siteSettingKeys`，每次最多 16 个准确字段名。`siteSettings.fields` 返回目录定义，`missingKeys` 列出未找到的字段。设计器连接模式直接查字段，无需对整个 `catalogs/site-settings.json` 分页。离线编辑仍可用 `python scripts/catalog.py settings search <query>`。

   | 用户要配置的功能 | `.tnp.settings.site` 字段 |
   | --- | --- |
   | TCE（ICE）远端数据库 / 中心 MES 查询 | `remote_db_enabled`、`remote_db_server`、`remote_db_port` |
   | 用 TCE（ICE）向中心**上报采集数据** | 上一组字段，加 `remote_db_collection_report_enabled`。单机模式、鉴权和点位上报策略按当前配置及目标部署核对。 |
   | 明确操作 HMI 属性里的「TCE 协议 / 中心服务器」字段 | `enable_ice`、`cent_server`、`cent_port`。采集上报和 MES 查询用表中的相应入口。 |
   | HMI 作为 Modbus TCP 服务端 | `modbus_server_enabled`、`hmi_modbus_tcp_port`、`modbus_server_station_id`、`modbus_gateway_enabled`、`modbus_server_max_connections`。自定义映射见下文。 |

   采集上报字段定义可通过一次能力查询核对。

   ```json
   {"siteSettingKeys":["remote_db_enabled","remote_db_collection_report_enabled","remote_db_server","remote_db_port"]}
   ```

2. 在项目作用域用 `hmi_change_apply` 或两阶段变更提交 `project.set`。`section` 传 `settings`，`path` 从该段内部开始，例如 `path:["site","remote_db_server"]`。导入工程尚未保存 `site` 时也使用相同字段路径，提交时会创建该对象。同一用途的已确认属性可同批提交。端口或其他值未指定时，先核对项目现值和目录默认，再处理确实缺失的必填项。成功后按同一查询回读这些键，配置保存和实际通信分开验收。
3. 工程已有未保存改动时，直接用 `hmi_change_apply` 提交项目属性、设备或点位变更。设计器先应用属性面板中的当前输入并保存工程。如果设计器自动保存或用户手动保存产生了新版本，原生 DSH 会基于已保存的版本重新准备同一操作。等待最终回执，再独立回读已提交的字段。
4. 如果返回 `designer_host_not_ready`，按回执中的 `hostBlocker` 和 `nextAction` 处理实际错误。`resolve_save_error` 对应保存错误，`resolve_external_changes` 对应外部变更，`close_modal` 对应当前打开的对话框。`sourceWriteAttempted:false` 表示 AI 变更尚未写入，保留原操作 ID，处理后基于当前版本继续。

工程打开密码由设计器「工程属性」中的密码入口管理。AI 查询只会看到脱敏标记和字段路径。修改密码保护工程的站点属性时，逐项提交 `path:["site","实际字段"]`；遇到 `project_password_gui_required` 时，回到设计器的密码入口处理密码，普通属性仍可逐项保存。可编辑工程保留打开密码，编译 XDP 时省略验证值。

采集上报字段依据运行端 `collected_data_report_service.cpp`，中心数据库和 MES 连接依据 `runtime_action_executor.cpp::configuredRemoteDatabase`。进一步的连接与点位设置见[数据上报](reporting.md)。

`pageOrder` 为页面目录相对 `.tui` 路径顺序；保留子目录，不把页面标题或机器绝对路径写进去。不要仅改顺序而删除 manifest 主页面/页面对应 Lua 引用。

## Modbus TCP 服务端与自定义映射

读取 `settings` 并核对字段定义时，一次查询准确的站点键。

```json
{"siteSettingKeys":["modbus_server_enabled","hmi_modbus_tcp_port","modbus_server_station_id","modbus_gateway_enabled","modbus_server_max_connections"]}
```

`modbus_server_enabled:"1"` 启动监听，`hmi_modbus_tcp_port` 和 `modbus_server_station_id` 设置端口与默认站号。`modbus_gateway_enabled:"1"` 使服务端按 `settings.modbusServerMappings` 转发。网关关闭时使用运行端默认的本地 LW/RW 地址规则。

用 `project.set`、`section:"settings"`、`path:["modbusServerMappings"]` 保存合并后的映射数组，保留未修改的旧映射。与站点设置同批提交时，每个站点键使用独立条目，例如 `path:["site","hmi_modbus_tcp_port"]`。保存后用 `hmi_project_data_query({"queries":[{"section":"settings"}]})` 回读两个部分。

以下把保持寄存器的报文地址 100 映射到本地 HMI 的 LW0。

```json
{
  "mappingId":1,"sortOrder":0,"enabled":true,
  "addressMode":"word","accessMode":"rw","modbusArea":"4x","modbusStart":101,"serverStation":17,
  "targetDeviceId":"0","targetSegment":"LW","targetAddress":"0","targetUnitBytes":2,
  "size":1,"byteSwap":false,"wordSwap":false
}
```

`modbusStart` 是一基地址，等于 Modbus 报文地址加 1。`targetAddress` 按目标设备和地址段的地址规则填写。字映射的 `size` 是寄存器数量。`serverStation` 指定站号，`0` 匹配服务端已启用的站号。`accessMode` 使用 `r`、`w` 或 `rw`。验收时分别核对已启用映射的读值、允许写入后的实际变化、只读和未映射地址的失败响应。

用户要求隔离示例“明确关闭所有外部服务”时，不能用字段缺失或空 host 代替开关：除上报、remote_db、external_http 外，也核对 `modbus_server_enabled/modbus_gateway_enabled/enable_ice` 均为字符串 `"0"`。若同时要求配置服务映射，保留合法非空 `modbusServerMappings`，但服务仍关闭；“不启用服务”不等于“省略映射”。只编辑配置，不试连现场。

源码依据：`src/workspace/SiteSettingsTypes.h::siteSettingDefinitions`；`SiteSettingsRepository.cpp::siteValuesToJson/loadSiteValuesFromJson/modbusMappingsToJson/modbusMappingsFromJson/loadGlobalTimers`；`SourceProjectDataCompiler.cpp::compile`。定时逻辑见 [定时器](timers.md)，HTTP/数据库见 [外部接口](external-services.md)。
