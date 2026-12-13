# 元数据驱动的设备与点位创建

本流程适用于融合采集库中所有当前公布的驱动，不为某一PLC写固定型号表、参数表或点位地址表。

处理已保存的设备或点位时，在默认工具范围用 `hmi_project_data_query` 的 `devices` 段取得实际设备 ID，再按该 ID 查 `device_points`、点位 ID 和当前地址。已安装驱动目录用于选型。

1. 工程对话内新增设备直接用 `hmi_device_add`。只传用户已给出的 `manufacturer`、`model`、`interfaceKind`、`transport`、`query` 或明确逻辑驱动 `driverFile`。只给 `S7-400` 就只传 `model`。明确“网口”用 `interfaceKind:"ethernet"`，明确“TCP”用 `transport:"tcp"`。仅查询用 `hmi_device_catalog_query`，带 `catalogOnly:true` 和 `includeConnectionSchema:false`。连接模式的候选来自已安装的融合库。
2. 多个有效候选由原生选择卡确定。返回 `needs-filter` 时只补一个能缩小范围的条件。返回 `needs-connection` 时只问它列出的缺项，用同一个 `operationId` 继续。IP、COM 口、网卡和凭据按现场输入。普通波特率、端口、rack/slot 优先采用选中驱动的已发布默认值。EtherCAT 的网卡用 `parameters.adapter`，OPC DA 的 ProgID 或 CLSID 用对应参数，socketcand 使用网关连接和 `can_bus`。可用状态描述的是当前库提供的配置能力，目标机通信需要独立验收。
3. 工具复用原生 `device.create` 及操作回执，自动携带候选指纹和工程版本。只读选型无需工程版本。工程保存真实逻辑驱动名和服务分配的设备 ID。已保存设备的代码或显示名匹配时，工具核对用户给出的型号与连接条件，并返回原设备 ID。重名时选择对应设备，配置冲突时核实目标。设备名或代码不同但同一已知端点时，`endpoint-exists` 返回候选 ID。用户选择复用时传 `endpointPolicy:"reuse"`，明确需要独立配置时传 `endpointPolicy:"independent"`。接口、网卡、站号和驱动公布的机架等路由字段参与判断。
4. 用户提供了点表或地址/类型需求后，用 `hmi_external_plc_apply` 传实际 `deviceId` 和 `points`。每行指定名称、段、地址、数据类型和读写权限。通用 Modbus 手册编号用 `addressNotation:"reference"`，HMI 选择器地址用 `addressNotation:"displayed"`。需要预览时传 `previewOnly:true`，工具会区分新增、可复用和冲突行。整批无冲突后以同一 `operationId` 保存，工具核对本次设备版本和已保存的点位 ID。地址或类型不明确时用 `hmi_device_meta_query` 精确验证或让用户补充。字宽不能代替INT/UINT/REAL/BCD的选择依据。只要求监控且没有写入用途时优先配置只读，不扩大权限。
5. 优先使用宿主的已保存回执。只按已保存 ID 核对一台设备时，用 `hmi_device_catalog_query({"deviceId":"实际ID"})`，读取 `existingDevice.enabled` 和 `currentConnection`。查询已保存点位可用 `hmi_project_data_query` 的 `device_points`，查询安装驱动候选时才用 `catalogOnly:true`。配置控件用 `hmi_external_plc_bind` 指定 `deviceId/pointId/pageId/widgetId` 与 `direction`。写入方向同时要求点位已保存的权限和当前驱动对应段、地址、类型与长度的写入权限。

新设备需要保持禁用时，在第一次 `hmi_device_add` 就传 `enabled:false`。修改已保存设备的启用状态，用 `device.update` 传 `enabled` 布尔值和精确设备 ID、源文件指纹、已选驱动指纹。保存后核对回执和设备状态，点位与绑定保留。工程保存的启用状态和运行中的启停分别验收。

Modbus TCP 和 RTU 都把用户给出的站号传给 `connection.stationNumber`。例如 COM8、9600、8N1、站号 1 使用 `{"port":8,"baudRate":9600,"dataBits":8,"parity":"N","stopBits":1,"stationNumber":1}`。通用驱动保存时同步采集参数 `dev_addr`。保存后按设备 ID 查询实际站号和串口参数，有差异用 `device.update` 修改并再次读回。

完整参数及本地/外部hash的区别见[typed changes](../mcp/typed-changes.md)。只报告源配置保存与元数据校验结果。连接、发现、读取值、写PLC输出和运行端测试不作为创建配置的隐含动作。

单次提交同一设备的点表最多 256 行。工具先对整表校验，包含跨原生批次的冲突。通过后按最多 64 行分批保存并回读。多批提交中断时，`savedRows`、`failedRows`、`uncertainRows` 和 `unprocessedRows` 表示原输入行号，`batchOperations` 给出各批次的操作标识。提交结果不明时，先用对应批次的 `statusQuery` 查询。恢复时保持整表、行序及原 `operationId`，工具按当前源配置复用已经保存的点位 ID。密集冲突中的 `requestRowRanges` 是包含两端的一组行号，`messageNumber` 对应从 1 开始的 `reasonMessages` 文案序号。

`validationCoverage` 说明本批检查了哪些物理地址。通用 Modbus 可检查寄存器跨度，西门子 S7 按存储区和 DB 分开核对位、字节和字范围，并检查固定传输宽度是否越过已发布的地址上界。输入 S7 地址时，十进制坐标使用无额外前导零的写法。欧姆龙 FINS TCP 可比较 CIO、W、H、A、D 的字和对应位。IR、DR 的逻辑索引和等价的线协议编号按同一物理地址检查，复用时以原点位 ID 和已保存地址绑定。`exactOnlyRows` 标出只能核对确切坐标的输入行，`exactOnlySavedCount` 是已有点位中这类行的数量。可变字符串写入和可配置地址区以本批回执的限制说明为准。

## 地址坐标与保存核对

已有设备的目录查询返回当前原生选择器规则 `pointAddressInput`。通用 Modbus TCP/RTU 发布对应区域换算时，保持寄存器 `4x` 的手册编号 `40001` 可用 `address:"40001",addressNotation:"reference"` 提交，保存回执给出 `referenceAddress:"40001"`、`displayAddress:"1"` 和存储 `address:"0"`。控件绑定直接使用回执中的存储坐标。若用户确实指定 HMI 显示地址 `40001`，传 `addressNotation:"displayed"`。双解数字缺少格式标记时，工具返回两组坐标供核对。

点表给的是零基 PDU 偏移时，按该驱动的 `pointAddressInput` 转换为手册编号或 HMI 选择器地址。对发布上述换算的 `4x`，PDU 偏移 0 和 1 可分别提交 `"40001"` 和 `"40002"`，并在 `hmi_external_plc_apply` 的参数上写一次 `"addressNotation":"reference"`。同一表内格式不同的行可在行内覆盖。预览核对两行的存储地址仍为 `"0"` 和 `"1"`，确认目标设备后用同一操作提交。工具报告地址格式歧义时，按点表来源明确标记后再提交，保留原点位、目标和顺序。

核对用户的手册编号时，读取回执 `referenceAddress`。核对 HMI 选择器显示时，读取 `displayAddress` 或保存后的 `fields.arg_4`。原生 `offset_addr` 和绑定 `address` 是持久坐标。三种坐标正确对应时，保留点位 ID 和已保存地址。其它驱动按当前 `pointAddressInput` 及精确地址契约传原生显示值。

## 编辑已登记外部点位

修改已有点位的名称、显示名、描述、采集周期、上报或点位 Lua，先用 `hmi_project_data_query` 的 `device_points` 取得原生 `deviceId`、`pointId` 和当前设备文件 `sourceHash`。切换到 project 工具范围，以 `hmi_change_apply` 提交 `device.point.update`，只传所需字段和 `expectedDeviceSourceSha256`。例如只改采集周期时传 `getCycleMs:1250`，不需要重新选驱动或重建点位。原生字段 `get_cycle` 和 `cycle_report_time` 均为毫秒；上报开关 `cycleReportType`、`changeReportType` 使用整数 0 或 1。启用或更改点位 Lua 走宿主校验和风险审批。提交后用同一 `pointId` 查回实际字段。控件绑定沿用原始地址与 ID。

已有外部点位的字序通过同一条 `device.point.update` 修改。按该点存储类型选取 `byteOrder`，例如 `"CDAB"`，传 `"0"` 恢复驱动解码结果。共享同一底层整数的多个位域需使用相同字序，可在同一批更新这些点位。保存后核对原 ID、`fields.byte_code` 和现有控件的反馈。

外部点位的换算脚本在收到有效采集样本时以 `value` 取得输入，用 `return` 将输出交给采集结果。倍率示例为 `return value * 2 + 3`。用实际 `pointId` 提交 `enableLua:true` 和 `luaScript`，并回读 `fields.enable_lua` 与 `fields.lua_str`。原生预检会指出语法错误和没有返回值的已启用脚本。离线验收可用样本 125 核对输出 253，编译后再核对运行包的点位脚本及启用状态。

## 已登记外部点位改址

有明确的物理寄存器变更时使用 `hmi_external_plc_relocate`，传实际 `deviceId`、`pointId`、目标 `address` 和稳定 `operationId`。目标沿用用户原始 `addressNotation`。使用 `previewOnly:true` 核对 `previousCoordinates` 和 `affectedBindings` 中的页面、控件与方向。提交在同一源配置事务中保留 pointId，并迁移源坐标、类型与长度匹配的控件读写绑定。通过登记 ID 访问的 Lua 沿用原点位。遇到未知归属的嵌套地址或 Lua 直接地址引用时，按回执核对来源。当前自动改址支持已验证的通用 Modbus TCP/RTU 坐标。

原地址有与该点匹配的仿真条目时，同一次保存更新条目地址，保留初值、量程和仿真模式。提交后用 `hmi_project_data_query` 的 `device_points` 和 `simulation` 查回点位和仿真配置，按保存地址核对。遇到 `simulation_relocation_conflict` 时，读取原地址和目标地址的仿真条目，由用户确认保留哪条规则后再改址。

## 删除已保存外部设备

用 `hmi_project_data_query` 的 `devices` 段确定设备 ID，然后调用 `hmi_project_review`，只传 `deviceId`。读取 `device.sourceHash`、`hasSourceReferences` 和 `findings`，还有结果时按 `nextRequest` 续读。结果可定位已保存的配置引用、页面 Lua、工程公共函数和其他设备点位 Lua。脚本中的动态设备 ID 需单独核对。

有引用时按回执定位，只有得到明确要求才移除或迁移对应引用。确认删除后用 `hmi_change_apply` 提交 `device.delete`，用查询返回的 `deviceId` 和 `sourceHash` 填 `deviceId`、`expectedDeviceSourceSha256`。只需预检时用 `hmi_change_prepare`。提交后按同一 ID 查回；撤销使用这次保存返回的 `operationId`，随后确认设备已恢复。

删除外部设备时，同一次保存清掉该设备的仿真条目。删除外部点位时，只清理该点独占的原生地址仿真条目。删除与撤销后都读取 `simulation`，连同设备或点表一起核对。撤销会恢复原有初值、范围和模式。

## 删除已登记点位

先用 `hmi_project_data_query` 的 `device_points` 查询取得实际 `deviceId`、`pointId` 和 `sourceHash`，后者填入 `expectedDeviceSourceSha256`。使用 `hmi_project_review` 核对点位的使用方。有活动绑定、成员或脚本引用时，先按用户委托停用或迁移引用并保存。点位删除使用 `hmi_change_apply` 的 `device.point.delete`，仅提交同一设备的点位删除。要求只预检时使用 `hmi_change_prepare`。宿主批准并提交后，重新查询点表确认所选点已移除。需要撤销时使用这次提交返回的 `operationId`。外部删除支持具有已验证坐标的通用 Modbus TCP/RTU。

## 连接模式的选型、点位和仿真

- 设计器内新增采集设备时直接用 `hmi_device_add`。厂家、型号、接口、实际传输都可单独作为条件。由工具列出真实候选并让用户选择，多问时只补缺失的连接参数。只查询用 `hmi_device_catalog_query` 的 `catalogOnly:true`，在线选型以当前已安装的 `tn_dc` 为准。

- 新增本地 PLC 点位且地址和类型已知时，一次调用 `hmi_local_plc_apply`。例如 `{"operationId":"add-color","points":[{"name":"颜色反馈","address":"LW60","dataType":"STRING","length":12}]}`。`STRING` 和 `RAW` 必须填字节长度，数值点可填 `simulationRange`。绑定和 Lua 写值使用保存回执中的点位 ID、类型与长度。地址段或类型不明确时批量查询。[连接模式建点与量程](../mcp/typed-changes.md)

- 给外部设备加点用 `hmi_external_plc_apply`，优先传工程中的实际 `deviceId`。点表预览使用 `previewOnly:true`；按返回的逐行差异处理冲突，保存后用 `hmi_external_plc_bind` 按实际点位 ID 和方向绑定控件。

- 先保存新增点位，再用回执中的 `points[].pointId` 或原生 `tempRefMap[点位的tempRef].pointId` 填写 Lua 的 `ui:readByID`、`ui:writeByID` 和点位映射表。批量循环用实际 IDs 数组。跨轮从原 `operationId` 的回执恢复映射。已有点位可用一次 `hmi_project_data_query` 查当前设备。

- 仿真点位用原始存储单位填写 `simulationRange`，覆盖正常、超限、恢复、阈值及计数值。浮点可传 `floatSize`。已有点位按已保存的 `pointId` 批量用 `simulation.range.configure`，外部点同时传实际 `deviceId`。运行验收检查实际读回和报警恢复。[仿真量程](simulation-and-monitoring.md)
