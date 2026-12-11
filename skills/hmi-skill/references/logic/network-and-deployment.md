# 网络、文件服务和部署配置边界

先识别请求属于工程文件还是目标机服务，避免把不存在的配置键写进 `.tnp.settings.site`。

| 请求 | 当前真实入口 |
|---|---|
| 修改 PLC IP/TCP 端口/串口参数 | 对应 `.tdev` 的设备接口参数；按驱动型号元数据，不写 site 通用 IP |
| HMI 提供 Modbus TCP | site 的 `modbus_server_enabled/hmi_modbus_tcp_port/modbus_server_station_id/modbus_gateway_enabled/modbus_server_max_connections` 和 mappings |
| HMI 属性的 TCE 协议组 | site 的 `enable_ice/cent_server/cent_port` |
| TCE（ICE）中心数据库与采集上报 | site 的 `remote_db_*`。按[工程设置入口](settings.md#在设计器中用-ai-修改)核对用途和开关 |
| 虚拟串口透传 | site 的 `virtual_serial_tcp_port`，并配合实际运行端串口设置 |
| 更改运行机 IP/网络 | 动作可打开系统页 `system.network.config`；不等于工程内静态网卡配置 |
| 本地数据目录 | site `data_save_directory` 和各历史/日志设置；资源文件按工程资源目录打包 |
| 文件读写/上传业务 | 包内 Lua 的 `CTNFileUtil/CTNFtpUtil/CTNHttpPostUtil` 等公开 API，或现有动作；按函数参数建立业务逻辑 |
| 物理打印机队列/串口/IP | 运行机设置。`siteSettingDefinitions()` 末尾过滤 `page_printer_/barcode_printer_/printer_`；当前工程不生成这些硬件选择字段 |
| 页面/标签打印内容 | 页面模板、打印动作和参数仍可离线生成；物理打印机选择与模板内容分离 |

工程设置的完整可用字段查 [site-settings.json](../../catalogs/site-settings.json)。专用控件/脚本行为使用相应包内契约，目标机配置按实际部署入口处理。

## 本机交付检查与下发

连接 Windows 设计器时，用 `hmi_project_check` 检查当前保存版本，用 `hmi_project_transfer` 导出可编辑 ZIP。用 `hmi_run_project`、`hmi_runtime_status`、`hmi_stop_project` 实际验证本机仿真。分别报告 ZIP 的 SHA-256、仿真结果和设备下发状态。向设备下发时，由操作员在设计器的发布组使用工程下发入口，选择实际目标。旧的原生诊断注册 `hmi_deploy_execute` 只返回能力缺口。

## 页面 PDF 与条码标签

- 导出当前页用原生动作 `command.execute`。设置 `commandId:"system.print"`、`printTarget:"currentPage"`、`outputMode:"pdf"`。`pdfPath` 接收原生值来源，例如 `{"sourceType":"constant","constant":{"value":"handoff.pdf"}}`。相对路径以运行工程目录为基准。`overwritePdf:false` 可保留已有文件，重复导出走错误分支。
- 标签打印用 `command.execute`、`commandId:"system.print.barcode"`。先保存标签模板页和它的原生条码控件，再从模板页读回真实控件 ID。`printTemplate` 使用模板页 ID，`templateParameters` 使用该页控件 ID，例如 `[{"targetControlId":"br1","value":{"sourceType":"constant","constant":{"value":"LOT-001"}}}]`。有明确控件 ID 时可省略 `inputName`。模板脚本需要命名参数时，可一并添加 `inputName`。
- 运行机的打印设置负责纸张、打印机和输出传输。按钮状态“已提交”表示运行端接收了任务，验收还要核对输出。隔离测试可由本机打印设置把标签队列指向测试文件，检查打印指令中实际生成的标签图像。

## 分页报表模板

1. 先用 `hmi_capability_query({"operation":"page.configure"})` 查询 `printReport` 的原生字段。新建模板页，再用 `page.configure` 提交 `properties.printReport`。启用模板会按纸张和方向更新页面尺寸，坐标使用 96 dpi 的设计单位。只提交要改的配置键即可保留其余设置。保存后用 `hmi_workspace_inspect` 按模板页 ID 回读 `printReport`、画布尺寸和控件。
2. `sourcePage`、`sourceGrid` 指向实际数据页及同页已保存的原生表格 ID。`scope:"loaded"` 打印运行时已加载的行。`scope:"all"` 使用来源表格最近成功执行的[原生远端查询](database-actions.md#动作配置)，并按该查询的参数重新取整批数据。HTTP、脚本填表与手工录入使用 `scope:"loaded"`。模板数据区保留一张原生表格，用来源表格列的 `field` 逐项定义打印列。`summaryField` 选打印列中的数值字段。业务取数和筛选由来源页负责。
3. 默认 A4 纵向的画布约 794×1123。原生表格的默认表头字号为 12 pt，生成报表时先设置 `tableHeaderHeight:12` 毫米，为一行列名留出空间。保留其余默认设置时，标题区 y=57–125，页眉区 y=125–208，表头区 y=208–253，数据区 y=253–945，汇总区 y=945–1020，页脚区 y=1020–1066，可用横向范围 x=46–748。把表格完整放在数据区，固定文字和图片放在标题、页眉、汇总或页脚区。若列名换行，增加表头高度或列宽后重新核对分页。
4. 从数据页按钮触发 `command.execute` 的 `system.print`，`printTemplate` 指向已启用的模板页。PDF 选 `outputMode:"pdf"` 和实际 `pdfPath`。模板文字可用 `{{pageNumber}}`、`{{pageCount}}`、`{{rowCount}}` 等内置变量。标题、批号等自定义变量用 `templateParameters` 的 `inputName` 和 `value` 提供。汇总字段已设置时可用 `{{合计}}`、`{{平均值}}` 等值。实际打开 PDF 核对多页、分页表头、首尾行和末页汇总。

模板编辑完后调用 `hmi_project_check`。`print_report_layout_invalid` 会指出报表页，位置相关错误会给出控件 CID 和页面内的 JSON 路径。核对 `y + height` 和 `x + width` 都在该分区内。按上面的 A4 配置，页脚标签从 y=1030 开始时可设高 30。

Lua 直接提供整批数据时，先查 `CUILuaUtil.printReport` 的原生帮助。把标题等标量通过 `CIntent:set` 传给模板里的实际 CID；把 `CSelectHelp` 用 `CIntent:setHelp` 传给模板主表 CID。表头以模板列顺序显示，数据通过 `field` 按字段名匹配。由脚本提供整批行时，模板的 `sourcePage`、`sourceGrid` 可留空。PDF 用 `outputMode="pdf"`、`pdfPath` 和字符串 `overwritePdf="0"`，按布尔返回值显示成功或 `ui:luaError()`。实际测试一次完整导出、一次重复导出和一次缺列，核对相应文件及异常回执。

不在技能生成阶段启动监听服务、上传工程、改变网卡、连接 PLC 扫描；用户需要的是可直接打开的完整源工程。提供可交付文件和配置后，设计器/命令行可完成后续验证、编译，目标机负责运行服务。

源码依据：`src/workspace/SiteSettingsTypes.h::siteSettingDefinitions`（包括最终过滤）；`assets/config/interaction_actions_v2.json::systemInterfaces`；`SiteSettingsRepository.cpp::modbusMappingsToJson`；Lua 操作以包内 API 资料为准。
