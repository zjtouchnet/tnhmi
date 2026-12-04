# 工程设置完整分类路由

本索引覆盖 [site-settings.json](../../catalogs/site-settings.json) 当前104个唯一`setName`，并路由`.tnp`其它业务结构。按需检索`fields[].setName/groupName/sectionName`，读取默认值、编辑类型、枚举值及上下限。目录数量是配置表面，不是运行通过数；升级时以实际目录为准。

来源版本与当前工作副本/安装程序可能不同。修改现有设置保留未请求的已保存值；不能据一个dirty源码默认值，重置整个工程设置或宣称安装版已支持。遇默认/字段语法差异，查本轮原生能力及对应版本证据，明确保留来源差异，不为技能说明编译产品。

所有 `settings.site` 值落盘为字符串，bool 常用 `"0"/"1"`，端口/整数也用字符串；`settings.operationRecord/globalTimers/modbusServerMappings` 等其他对象仍按自身 JSON 类型。目录 `options[].value` 才是存储值，不使用 label。实现细节可读 [定义表源码快照](../../catalogs/source-contracts/designer/src/workspace/SiteSettingsTypes.h.txt)。

| 分类 | 实际配置键/结构 | 细节 |
|---|---|---|
| 工程身份/语言/主页/日志 | `project_version,dc_loc_id,sys_name,sys_logo,sys_logo_icon,sys_runtime_home_mode,sys_log_level,current_lang` | [系统/HMI](system-and-hmi.md) |
| 背光/屏保/启动宏 | `sys_alarm_backlight_enabled,sys_backlight_timeout_enabled,sys_screensaver_enabled,sys_screensaver_timeout_minutes,sys_screensaver_window,sys_startup_macro_enabled,sys_startup_macro_command` | [系统/HMI](system-and-hmi.md) |
| 登录/外观 | `sys_auto_logout_enabled,sys_auto_logout_timeout_minutes,sys_hide_mouse_cursor,sys_cursor_size,sys_hide_settings_toolbar,sys_show_comm_failure_broken_link` | [系统/HMI](system-and-hmi.md)、[权限](security.md) |
| HMI 型号/通信/时间 | `hmi_model,hmi_orientation,hmi_station_id,hmi_communication_delay_seconds,ntp_enabled,ntp_server_address,ntp_interval_sec,timezone_name` | [系统/HMI](system-and-hmi.md) |
| 远程数据服务 | `remote_db_enabled,remote_db_collection_report_enabled,remote_db_single_machine_mode,remote_db_server,remote_db_api_key,remote_db_port` | [外部接口](external-services.md)、[上报](reporting.md) |
| HTTP 接口 | `external_http_enabled,external_http_base_url,external_http_port,external_http_default_path,external_http_content_type,external_http_success_codes,external_http_timeout_ms` | [外部接口](external-services.md) |
| HTTP 鉴权/会话 | `external_http_auth_mode,external_http_username,external_http_password,external_http_token,external_http_api_key_name,external_http_api_key_value,external_http_login_path,external_http_session_token_path,external_http_session_header,external_http_session_prefix,external_http_session_duration_minutes` | [外部接口](external-services.md) |
| MQTT | `mqtt_report_enabled,mqtt_report_host,mqtt_report_port,mqtt_report_client_id,mqtt_report_username,mqtt_report_password,mqtt_report_ssl_enabled,mqtt_report_topic,mqtt_report_qos,mqtt_report_format_json` | [上报](reporting.md) |
| HTTP 采集上报 | `http_report_enabled,http_report_host,http_report_port,http_report_token,http_report_path,http_report_method,http_report_timeout_ms` | [上报](reporting.md) |
| RabbitMQ | `rabbitmq_report_enabled,rabbitmq_report_host,rabbitmq_report_port,rabbitmq_report_vhost,rabbitmq_report_username,rabbitmq_report_password,rabbitmq_report_ssl_enabled,rabbitmq_report_queue,rabbitmq_report_exchange,rabbitmq_report_routing_key` | [上报](reporting.md) |
| Redis | `redis_report_enabled,redis_report_host,redis_report_port,redis_report_database,redis_report_username,redis_report_password` | [上报](reporting.md) |
| 本地存储 | `data_save_directory,data_storage_enabled,data_retention_days,data_storage_commit_seconds,data_min_free_disk_percent` | [上报](reporting.md)、[历史](history.md) |
| Modbus 服务/网关 | `modbus_server_enabled,hmi_modbus_tcp_port,modbus_server_station_id,modbus_gateway_enabled,modbus_server_max_connections` 和 `settings.modbusServerMappings` | [设置](settings.md) |
| ICE/中心/串口透传 | `enable_ice,cent_server,cent_port,virtual_serial_tcp_port` | [网络与部署边界](network-and-deployment.md) |
| 授权/RFID | `auth_code,auth_mode,rfid_type` | [系统/HMI](system-and-hmi.md)、[权限](security.md) |
| 页面排序 | `settings.pageOrder` | [设置](settings.md) |
| 全局定时器 | `settings.globalTimers` | [定时器](timers.md) |
| PID | 顶层 `pidLoops` | [PID](pid.md) |
| 命名变量 | 顶层 `variables` | [工程变量](../project/variables.md) |
| 报警/事件历史/呈现 | 顶层 `events` 和 `events.settings` | [报警](alarms.md) |
| 采集历史 | 顶层 `history.groups` | [历史](history.md) |
| 配方 | 顶层 `recipes` | [配方](recipes.md) |
| 用户/角色/权限 | 顶层 `security`；页面根/控件 props 的 `rightLevel` | [权限](security.md) |
| 操作记录 | `settings.operationRecord` | [操作记录](operation-records.md) |
| 交互/远端操作/脚本 | 控件 `props.interactions`、同名 `.lua` | [交互](interactions.md)、[动作](actions.md)、[Lua](lua-host-api.md) |

设备网络、运行机网络、文件操作和物理打印设备分别路由至其实际配置入口，见 [网络与部署边界](network-and-deployment.md)。工程 site 设置使用上表及机器可读目录中的真实键。
