# 网络、文件服务和部署配置边界

先识别请求属于工程文件还是目标机服务，避免把不存在的配置键写进 `.tnp.settings.site`。

| 请求 | 当前真实入口 |
|---|---|
| 修改 PLC IP/TCP 端口/串口参数 | 对应 `.tdev` 的设备接口参数；按驱动型号元数据，不写 site 通用 IP |
| HMI 提供 Modbus TCP | site 的 `modbus_server_enabled/hmi_modbus_tcp_port/modbus_server_station_id/modbus_gateway_enabled/modbus_server_max_connections` 和 mappings |
| 中心服务/ICE | site 的 `enable_ice/cent_server/cent_port`；准确默认与用途查设置定义表 |
| 虚拟串口透传 | site 的 `virtual_serial_tcp_port`，并配合实际运行端串口设置 |
| 更改运行机 IP/网络 | 动作可打开系统页 `system.network.config`；不等于工程内静态网卡配置 |
| 本地数据目录 | site `data_save_directory` 和各历史/日志设置；资源文件按工程资源目录打包 |
| 文件读写/上传业务 | 包内 Lua 的 `CTNFileUtil/CTNFtpUtil/CTNHttpPostUtil` 等公开 API，或现有动作；按函数参数建立业务逻辑 |
| 物理打印机队列/串口/IP | 运行机设置。`siteSettingDefinitions()` 末尾过滤 `page_printer_/barcode_printer_/printer_`；当前工程不生成这些硬件选择字段 |
| 页面/标签打印内容 | 页面模板、打印动作和参数仍可离线生成；物理打印机选择与模板内容分离 |

工程设置的完整可用字段查 [site-settings.json](../../catalogs/site-settings.json)。专用控件/脚本行为使用相应包内契约，目标机配置按实际部署入口处理。

不在技能生成阶段启动监听服务、上传工程、改变网卡、连接 PLC 扫描；用户需要的是可直接打开的完整源工程。提供可交付文件和配置后，设计器/命令行可完成后续验证、编译，目标机负责运行服务。

源码依据：`src/workspace/SiteSettingsTypes.h::siteSettingDefinitions`（包括最终过滤）；`assets/config/interaction_actions_v2.json::systemInterfaces`；`SiteSettingsRepository.cpp::modbusMappingsToJson`；Lua 操作以包内 API 资料为准。
