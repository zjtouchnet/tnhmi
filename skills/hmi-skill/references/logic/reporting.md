# 数据上报与本地采集存储

本页的 reporting 指采集数据上传，不是报表、打印或导出排版。需要打印/导出时按当前已发布的动作、控件或 Lua 接口查询实际能力；不能用 MQTT/HTTP 上报配置替代，也不能把接口签名当作真实打印或部署验收。保留此文件名供已有引用兼容。

各连接位于 `.tnp.settings.site`。协议开关与设备点位的上报策略分别配置：只启用 broker/server 不会自动把所有点位变成应上报点；更改数据渠道时保留点位的采样、报告方式及有效标识。

| 通道 | 参数前缀与字段（拼成完整键） | 默认/关键取值 |
|---|---|---|
| MQTT | `mqtt_report_` + `enabled,host,port,client_id,username,password,ssl_enabled,topic,qos,format_json` | port `1883`，topic `tn/report`，QoS `0/1/2`，默认关闭 |
| HTTP 上报 | `http_report_` + `enabled,host,port,token,path,method,timeout_ms` | port `80`，path `/report`，method `POST/PUT`，timeout 默认 `3000` ms，范围 1000–600000 |
| RabbitMQ | `rabbitmq_report_` + `enabled,host,port,vhost,username,password,ssl_enabled,queue,exchange,routing_key` | port `5672`，vhost `/`，queue `tn.report`，默认关闭 |
| Redis | `redis_report_` + `enabled,host,port,database,username,password` | port `6379`，database `0`（0–255），默认关闭 |
| Touchnet TCE | `remote_db_enabled,remote_db_collection_report_enabled,remote_db_single_machine_mode,remote_db_server,remote_db_api_key,remote_db_port` | 是否启用远端动作、采集上报和单机模式分别控制 |

上述所有 site 值都是字符串；`mqtt_report_format_json` 本身是包含 JSON 的**字符串字段**，这是 site 映射的显式例外，不能与控件 props 的嵌套对象规则混淆。载荷字段映射和批量配置按 [MQTT 格式](mqtt-format.md) 写入。

本地采集存储字段：`data_save_directory`（相对路径按运行目录解析）、`data_storage_enabled`、`data_retention_days`、`data_storage_commit_seconds`、`data_min_free_disk_percent`。这些与 `.tnp.history.groups` 的任务级采样配置以及 `events.settings.history` 的报警日志分层管理，互不替代。

HTTP 上报不是 `remote.http.call`：前者由采集报告触发，后者是交互步骤主动调用第三方 API。需要点击“提交批次”时选择动作；需要持续上传采样点时配置报告渠道和点位策略。

源码依据：`src/workspace/SiteSettingsTypes.h::siteSettingDefinitions` 的 Data Reporting/Data Management 定义；`SiteSettingsRepository.cpp` 存储。字段与可选范围可在包内同名源快照完整查阅。此技能生成连接与策略，不把网络连通、鉴权成功或平台收到消息作为离线生成必须依赖的条件；那些是运行验收项目。
