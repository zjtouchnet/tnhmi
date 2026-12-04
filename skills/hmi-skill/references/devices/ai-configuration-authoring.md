# 元数据驱动的设备与点位创建

本流程适用于融合采集库中所有当前公布的驱动，不为某一PLC写固定型号表、参数表或点位地址表。

1. 工程对话内新增设备直接用 `hmi_device_add`。只传用户已给出的 `manufacturer`、`model`、`interfaceKind`、`transport`、`query` 或明确逻辑驱动 `driverFile`。只给 `S7-400` 就只传 `model`。明确“网口”用 `interfaceKind:"ethernet"`，明确“TCP”用 `transport:"tcp"`。仅查询用 `hmi_device_catalog_query`，带 `catalogOnly:true` 和 `includeConnectionSchema:false`。连接模式的候选来自已安装的融合库。
2. 多个有效候选由原生选择卡确定。返回 `needs-filter` 时只补一个能缩小范围的条件。返回 `needs-connection` 时只问它列出的缺项，用同一个 `operationId` 继续。IP、COM 口、网卡和凭据按现场输入。普通波特率、端口、rack/slot 优先采用选中驱动的已发布默认值。EtherCAT 的网卡用 `parameters.adapter`，OPC DA 的 ProgID 或 CLSID 用对应参数，socketcand 使用网关连接和 `can_bus`。可用状态描述的是当前库提供的配置能力，目标机通信需要独立验收。
3. 工具复用原生 `device.create` 及操作回执，自动携带候选指纹和工程版本。只读选型无需工程版本。工程保存真实逻辑驱动名和服务分配的设备 ID。已保存设备的代码或显示名匹配时，工具核对用户给出的型号与连接条件，并返回原设备 ID。重名时选择对应设备，配置冲突时核实目标。设备名或代码不同但同一已知端点时，`endpoint-exists` 返回候选 ID。用户选择复用时传 `endpointPolicy:"reuse"`，明确需要独立配置时传 `endpointPolicy:"independent"`。接口、网卡、站号和驱动公布的机架等路由字段参与判断。
4. 用户提供了点表或地址/类型需求后，用 `hmi_external_plc_apply` 传实际 `deviceId` 和 `points`。每行指定名称、段、地址、数据类型和读写权限。通用 Modbus 手册编号用 `addressNotation:"reference"`，HMI 选择器地址用 `addressNotation:"displayed"`。需要预览时传 `previewOnly:true`，工具会区分新增、可复用和冲突行。整批无冲突后以同一 `operationId` 保存，工具核对本次设备版本和已保存的点位 ID。地址或类型不明确时用 `hmi_device_meta_query` 精确验证或让用户补充。字宽不能代替INT/UINT/REAL/BCD的选择依据。只要求监控且没有写入用途时优先配置只读，不扩大权限。
5. 优先使用宿主的已保存回执。只有需要核对其它数据或回执未确认时才定向回读设备或点位。配置控件用 `hmi_external_plc_bind` 指定 `deviceId/pointId/pageId/widgetId` 与 `direction`。写入方向同时要求点位已保存的权限和当前驱动对应段、地址、类型与长度的写入权限。

完整参数及本地/外部hash的区别见[typed changes](../mcp/typed-changes.md)。只报告源配置保存与元数据校验结果。连接、发现、读取值、写PLC输出和运行端测试不作为创建配置的隐含动作。

单次提交同一设备的点表最多 256 行。工具先对整表校验，包含跨原生批次的冲突。通过后按最多 64 行分批保存并回读。多批提交中断时，`savedRows`、`failedRows`、`uncertainRows` 和 `unprocessedRows` 表示原输入行号，`batchOperations` 给出各批次的操作标识。提交结果不明时，先用对应批次的 `statusQuery` 查询。恢复时保持整表、行序及原 `operationId`，工具按当前源配置复用已经保存的点位 ID。密集冲突中的 `requestRowRanges` 是包含两端的一组行号，`messageNumber` 对应从 1 开始的 `reasonMessages` 文案序号。

`validationCoverage` 说明本批检查了哪些物理地址。通用 Modbus 可检查寄存器跨度，西门子 S7 按存储区和 DB 分开核对位、字节和字范围，并检查固定传输宽度是否越过已发布的地址上界。输入 S7 地址时，十进制坐标使用无额外前导零的写法。欧姆龙 FINS TCP 可比较 CIO、W、H、A、D 的字和对应位。IR、DR 的逻辑索引和等价的线协议编号按同一物理地址检查，复用时以原点位 ID 和已保存地址绑定。`exactOnlyRows` 标出只能核对确切坐标的输入行，`exactOnlySavedCount` 是已有点位中这类行的数量。可变字符串写入和可配置地址区以本批回执的限制说明为准。

## 地址坐标与保存核对

已有设备的目录查询返回当前原生选择器规则 `pointAddressInput`。通用 Modbus TCP/RTU 发布对应区域换算时，保持寄存器 `4x` 的手册编号 `40001` 可用 `address:"40001",addressNotation:"reference"` 提交，保存回执给出 `referenceAddress:"40001"`、`displayAddress:"1"` 和存储 `address:"0"`。控件绑定直接使用回执中的存储坐标。若用户确实指定 HMI 显示地址 `40001`，传 `addressNotation:"displayed"`。双解数字缺少格式标记时，工具返回两组坐标供核对。

点表给的是零基 PDU 偏移时，按该驱动的 `pointAddressInput` 转换为手册编号或 HMI 选择器地址。对发布上述换算的 `4x`，PDU 偏移 0 和 1 可分别提交 `"40001"` 和 `"40002"`，并在 `hmi_external_plc_apply` 的参数上写一次 `"addressNotation":"reference"`。同一表内格式不同的行可在行内覆盖。预览核对两行的存储地址仍为 `"0"` 和 `"1"`，确认目标设备后用同一操作提交。工具报告地址格式歧义时，按点表来源明确标记后再提交，保留原点位、目标和顺序。

核对用户的手册编号时，读取回执 `referenceAddress`。核对 HMI 选择器显示时，读取 `displayAddress` 或保存后的 `fields.arg_4`。原生 `offset_addr` 和绑定 `address` 是持久坐标。三种坐标正确对应时，保留点位 ID 和已保存地址。其它驱动按当前 `pointAddressInput` 及精确地址契约传原生显示值。

## 已登记外部点位改址

有明确的物理寄存器变更时使用 `hmi_external_plc_relocate`，传实际 `deviceId`、`pointId`、目标 `address` 和稳定 `operationId`。目标沿用用户原始 `addressNotation`。使用 `previewOnly:true` 核对 `previousCoordinates` 和 `affectedBindings` 中的页面、控件与方向。提交在同一源配置事务中保留 pointId，并迁移源坐标、类型与长度匹配的控件读写绑定。通过登记 ID 访问的 Lua 沿用原点位。遇到未知归属的嵌套地址或 Lua 直接地址引用时，按回执核对来源。当前自动改址支持已验证的通用 Modbus TCP/RTU 坐标。
