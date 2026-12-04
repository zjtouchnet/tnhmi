# 工程设置与外部 Modbus 服务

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

`pageOrder` 为页面目录相对 `.tui` 路径顺序；保留子目录，不把页面标题或机器绝对路径写进去。不要仅改顺序而删除 manifest 主页面/页面对应 Lua 引用。

Modbus 服务端映射放 `settings.modbusServerMappings[]`，与 Modbus 客户端采集驱动点位不同：

```json
{
  "mappingId":1,"sortOrder":0,"enabled":true,
  "addressMode":"word","accessMode":"rw","modbusArea":"4x","modbusStart":1,"serverStation":0,
  "targetDeviceId":"PLC1","targetSegment":"4x","targetAddress":"0","targetUnitBytes":2,
  "size":10,"byteSwap":false,"wordSwap":false
}
```

服务暴露地址与内部目标地址分别是 `modbusStart` 和 `targetAddress`。按真实地址单位计算 size，检查目标段可访问范围和读写权限。服务是否启动、监听端口/站号通过 site 设置定义表相应项配置；仅添加映射不会替代服务开关。

用户要求隔离示例“明确关闭所有外部服务”时，不能用字段缺失或空 host 代替开关：除上报、remote_db、external_http 外，也核对 `modbus_server_enabled/modbus_gateway_enabled/enable_ice` 均为字符串 `"0"`。若同时要求配置服务映射，保留合法非空 `modbusServerMappings`，但服务仍关闭；“不启用服务”不等于“省略映射”。只编辑配置，不试连现场。

源码依据：`src/workspace/SiteSettingsTypes.h::siteSettingDefinitions`；`SiteSettingsRepository.cpp::siteValuesToJson/loadSiteValuesFromJson/modbusMappingsToJson/modbusMappingsFromJson/loadGlobalTimers`；`SourceProjectDataCompiler.cpp::compile`。定时逻辑见 [定时器](timers.md)，HTTP/数据库见 [外部接口](external-services.md)。
