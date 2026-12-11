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

单机运行端可用本地 HMI 设备 `0` 的已配置点位验证上报。设置该点位的实际变化或周期上报策略，按点位采样间隔等待，再查接收端的消息和值。当前 Windows 设计器的 MQTT 连接检查及配套单机运行端支持普通 MQTT。要求 TLS 的项目需先核对目标部署的证书和 TLS 能力。

HTTP 上报以 UTF-8 JSON 发送采样对象，包含 `m_time`（毫秒时间戳）、`dc_dev_id`、`var_id`、`var_name`、`segment`、`address` 和 `value`。配置 `http_report_token` 后，运行端通过 `Authorization: Bearer …` 发送。验收时同时核对请求路径、方法、字段和值。收到 HTTP `503` 后，可靠队列会保留该采样并重试。

RabbitMQ 填写实际虚拟主机、账号、队列、交换机和路由键。使用默认交换机时将 `rabbitmq_report_exchange` 留空，路由键填写目标队列名，也可留空让运行端采用队列名。使用自定义交换机时，在代理端准备交换机、持久队列和指定路由键的绑定。运行端以持久消息发布并等代理确认。代理因缺少匹配路由而退回消息时，运行端保留该采样，绑定恢复后可重试。积压按工程、站点和投递目标隔离。切换工程或更改交换机、路由键时，旧采样留在原目标的积压中。验收应从目标队列读出实际 JSON，核对交换机、路由键、点位 ID、值和时间戳，并验证恢复原路由后收到积压的原始采样。

Redis 上报使用工程站点编号 `dc_loc_id`。最新值写入 `dc.tn.<dc_loc_id>` 哈希，字段名为 `var_id`，字段值顺序为 `value,var_id,var_name,is_warn,pick_time,eqpt_id`。填写 ACL 账号时，配置 `redis_report_username` 和 `redis_report_password`。只要求口令时，使用空用户名和对应的口令。运行端按 `redis_report_database` 选择数据库，断线重连后重新认证并选择库。验收可读取指定数据库里的哈希字段确认实际值。

正常运行模式下验收 ACL 时，核对每条连接的 `AUTH` 包含用户名和口令，并在写入前完成 `SELECT`。混合采集可核对同一站点哈希中的本地和外部点位字段。连接在写入后断开时，重试相同字段会覆盖已有值，`HSET` 返回 `0` 表示本次新增字段数为零。

验收 Touchnet TCE（ICE）采集上报时，先读回工程的 `dc_loc_id`、中心地址、端口和采集上报开关。企业中心还需按实际部署设置单机模式和 API Key。正常运行模式下，检查中心确认 `register_dc_loc` 后才收到 `plugin.dc_server.dc_insert`，逐项核对 `var_id`、`dc_dev_id`、`value`、`m_time` 和 `dc_loc_id`。混合采集应同时验证本地 HMI 点与外部点。本地点按自身变化或周期策略进入同一 ICE 队列，中心退回批次后应能收到带原时间戳的重试。远端数据库查询连接单独验收。

本地采集存储字段：`data_save_directory`（相对路径按运行目录解析）、`data_storage_enabled`、`data_retention_days`、`data_storage_commit_seconds`、`data_min_free_disk_percent`。这些与 `.tnp.history.groups` 的任务级采样配置以及 `events.settings.history` 的报警日志分层管理，互不替代。

HTTP 上报不是 `remote.http.call`：前者由采集报告触发，后者是交互步骤主动调用第三方 API。需要点击“提交批次”时选择动作；需要持续上传采样点时配置报告渠道和点位策略。

源码依据：`src/workspace/SiteSettingsTypes.h::siteSettingDefinitions` 的 Data Reporting/Data Management 定义；`SiteSettingsRepository.cpp` 存储。字段与可选范围可在包内同名源快照完整查阅。此技能生成连接与策略，不把网络连通、鉴权成功或平台收到消息作为离线生成必须依赖的条件；那些是运行验收项目。
