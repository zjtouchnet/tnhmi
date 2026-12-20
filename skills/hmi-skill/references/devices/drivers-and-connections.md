# 驱动、型号、接口和连接参数

旧版 `custom_tcp_lua.dll` 继续使用文件型协议与原来的 `dc:set`、`dc:read`。不要替换文件路径或自动迁移。需要按手册新写驱动脚本时，先确认目标是 [custom_lua 采集脚本与配置](custom-lua.md)。

外部 DSH 实际创建/修改设备先走[联动工具](device-point-binding-workflow.md)；本页解释所选驱动的参数契约，不是另一套手工重建设备流程。`device.create` 已加载精确 typed 草稿，信息完整时不再重复查询默认值；只改当前 IP/端口/显示名或启停时不重新选驱动。更换驱动、型号和身份不在当前批量工具范围内，不能用标量补丁绕过限制。

## 选择顺序

1. 从包内 catalog 选驱动文件与驱动名，保留原始拼写。
2. 从该驱动 `[models]` 选一个明确的 model；一个驱动可以有多个型号。
3. 从该 model 支持的接口中选 `Ethernet` 或 `COM` 等实际接口。
4. 以相同 model/interface 的 `[defaults]` 构建属性，以 `[params]` 检查可编辑键和原始选项值。
5. 用 `[model_segment_sets]` 找该 model/interface 的段集合、传输限制，再取 `[segments]`。不能选第一个型号后套所有设备。

选项文本用于显示，保存的是原始属性值。例如字节序 `AB CD` 内部空格有含义，不能替换为中文解释。旧技能中“所有 Modbus 默认 address_base=1”的泛化不适用当前通用 `modbus_tcp`，其当前 metadata 默认是 `0`。

CLI 查询的 `--interface` 是 **metadata 接口名称**，不是设备 JSON 的
`interfaceId`。例如：

```text
python scripts/catalog.py devices show modbus_tcp --model "Modbus TCP" --interface Ethernet
```

这个查询使用 `Ethernet`；生成的设备文件仍写
`interfaceId: "modbus_tcp"`、`interface: {"mode":2,"code":3}`。
不要将 `--interface modbus_tcp` 当作同一个意思。COM 型号同理：查询
`--interface COM`，持久化时再按下面的真实字段映射填写。

## 设备 JSON 映射

### Typed 新建设备默认草稿

精确选定驱动、**型号代码**和 metadata 接口后，可一次查询正确类型的设备默认片段：

```text
python scripts/catalog.py devices show abb_ac500_modbus_tcp --model AC500 --interface Ethernet --draft-mode wizardInitial
python scripts/catalog.py devices show abb_ac500_modbus_tcp --model AC500 --interface Ethernet --draft-mode metadataPreset
```

`wizardInitial` 来自维护期实际新增向导组件的新鲜能力导出，参数表全局默认值、
合并接口默认、高级窗口未确认状态均原样保留；它不保证采用了型号最适合的参数。
`metadataPreset` 使用精确型号/接口 defaults 覆盖参数的全局默认，限值使用所选接口。
它不会把空IP偷偷换成127.0.0.1或把COM0偷偷改成1；这些值会列入
`readiness.requiresUserValues`，由用户需求确认。不传模式仍返回原始查询资料，
不会替使用者静默选择。生成不需要设计器、DLL、源仓库或测试报告。

纯文件读取可从 `catalogs/devices/index.json` 的精确 `driverId` 进入对应
`catalogs/devices/profiles/<driverId>/index.json`，再按型号代码和接口读取其中唯一的
`profileFile`；该 JSON 按原结构保留可生成的完整模式及原 metadata `file`、原生
`driverFile`。若某模式被源 metadata 拒绝，读取其中的 `projectionUnavailable` 和原异常说明，
不要从其他型号推测数值。

非空的密码、口令、令牌、密钥等敏感扩展参数会在
`createDefaultsDraft.sensitiveDefaultFields` 中按字段路径列出来源类型、相对元数据文件
和该文件的 SHA-256；该清单不包含参数值。原生 typed 默认仍保留在
`deviceDefaults.driverProperties.extProperties`，不能据此把它当作用户凭证、认证成功或
通信授权。`metadata_default_not_user_credential` 会触发
`readiness.requiresSemanticConfirmation` 和 `requiresSensitiveDefaultReview`；已有非空默认
不会被误列为缺失的 `requiresUserValues`。操作员须在启用或通信前单独确认敏感默认；禁用的
静态草稿可以保留原值，但不得宣称它适用于生产。

来源类型为原生向导初值而非元数据默认时，警示代码为
`native_initial_not_user_credential`；它同样要求操作员在启用或通信前确认，
但不把已有的非空默认错误标成缺失的 `requiresUserValues`。

将 `createDefaultsDraft.deviceDefaults` 作为**新设备片段**使用，保持其类型；
另按实际工程补 `requiredAssemblyFields` 中的ID、位置、代码、显示名及
`enabled/featureFlags`。不将包装层 readiness、fieldOrigins、identity 写进设备文件。
用户指定的覆盖值只作用于请求字段，别重新手抄其余默认；旧工程仍保留未知字段、
合法 typed 值和已有别名，不用草稿替换整台设备。

`typedFragmentAvailable` 只表示有可序列化的类型化片段，`completeDevice:false`
表示业务字段尚未组装。`requiresSemanticConfirmation`、`warnings`、`conflicts`
必须独立读取：某些 Siemens MPI/PPI 的驱动参数 `protocol` 与传输标识共用同一
保存键，不能编造 `protocol_mode` 或把UI写出的 `mpi` 当成TCP连接已正确。
出现这类冲突先保留双方含义并报告，不自行改名或启用真实通信。

查询校验正式知识文件、原始 metadata、原生导出与 provenance 的哈希一致性；
过期或缺失时明确失败，不从旧例子推导替代值。能力快照与测试 oracle 分离，
模型不需要也不应读取维护测试目录。任何模式均不证明现场地址、硬件身份或
通信可用；禁用要求仍须单独写 `enabled:false` 与 `featureFlags:0`。

`transferLimitOrigins` 逐项区分声明的整数限值与缺列时的原生解析器默认0。
缺列会返回 `transfer_limit_not_declared` 警告及源码依据，不能把0说成厂家明确
声明或现场测得的容量；显式负数、空列或非整数限值则拒绝，不悄悄归一为0。
已知精确选择时可直接执行带 `--draft-mode` 的 show，不必先做一次 raw show。

文件为 manifest 的设备目录下 `<deviceId>.json`，同目录设备 ID 不区分大小写唯一，除内置设备外文件名必须等于 ID。推荐沿用程序序列：外部设备从 `1001` 起，用十进制字符串。设备显示名称、设备代码和内部 ID 是不同字段。

| JSON 字段 | 含义/写法 |
|---|---|
| `schemaVersion` | 数字 `1` |
| `deviceId` / `deviceCode` / `displayName` | 稳定内部 ID / 业务代码 / 显示名 |
| `location` | `{locationId,displayName,locationCode}`；同 locationId 的设备归同一组 |
| `driverId` | 驱动名，如 `modbus_tcp` |
| `driver` | `{name,code,file,companyName,companyAlias}`；name/code 为驱动名，file 使用真实驱动二进制 basename（查询结果的 `driverFile`），不是资料文件名 |
| `interfaceId` | 实际设计器写的是驱动名，如 `modbus_tcp`，**不是 `Ethernet`** |
| `interface` | TCP `{mode:2,code:3}`；COM `{mode:1,code:1}` |
| `enabled` / `featureFlags` | 布尔开关和整数标志。加载时 `featureFlags` 优先；禁用必须同时写 `false` / `0` |
| `connection` | `ipAddress`, `port`, `stationNumber`, `baudRate`, `dataBits`, `stopBits`, `parity`, `packInterval` |
| `limits` | `maxReadCommandSize`, `maxWriteCommandSize`；离线元数据配置可填所选型号接口限值，原生向导初始保存为 `0/0`，二者不能混称同一投影，见下文 |
| `driverProperties` | `parameter1`…`parameter5` 旧数值字段，及 `extProperties` 对象 |

`driverProperties.extProperties.model` 保存型号，`protocol` 保存 `tcp` 或 `com`；协议专属键（例如 `rack`, `slot`, `dev_addr`, `address_base`）也在此处，键名以所选 metadata 为准。不要发明顶层 `model`、`parameters` 或 `host` 作为新格式。加载器兼容 connection.host/station，但新文件写规范的 ipAddress/stationNumber。

### 资料文件、驱动文件和保存类型

`catalog.py devices show` 返回的 `file` / `metadataFile` 是技能知识文件（如
`fins_tcp.meta.txt`），只能用来读参数和地址规则。`driverFile` 则来自原生
插件缓存的 `fileName`，例如 `fins_tcp.dll`；设备 JSON 的 `driver.file`
必须使用后者。编译器会把这个值写入 XDP `dc_dev.plugin_lua_file`，运行器
会据此找插件，不能把 `.meta.txt` 填进去。没有 `driverFile` 的旧知识包须
明确查询能力缺口，不能从资料文件名猜插件名，也不写开发机绝对路径。

`[defaults]` 包含连接编辑器、参数表和其它默认值，不是一个可以完整复制进
`extProperties` 的对象。端口、串口基础项等写到 `connection` 的实际字段；
参数表 / 高级文字编辑器保存的属性是 JSON 字符串，数字外观不能擅自改成
JSON 数字。`limits.maxReadCommandSize/maxWriteCommandSize` 是整数；按元数据
配置时填所选接口限值，但原生向导初始保存保留设备默认 `0/0`。向导初始
高级属性 `max_read/max_write` 则是元数据限值整数，不要反过来全部字符串化。

例如新建 FINS TCP，参数表规范保存 `address_base:"0"`、`byte_order:"1"`、
`em_word_area:"80"`、`connect_timeout:"3000"`、`timeout:"3000"`；连接端口
是整数 `9600`，初始高级属性 `max_read/max_write` 是整数 `256`；若明确
采用离线元数据配置，`limits` 也可设为 `256/256`。虽然同一 Ethernet defaults
还列出 `com_port/baud_rate/data_bits/stop_bits/parity`，这不表示应把它们
全部新增到 TCP 的扩展属性。按原生连接编辑器映射，不机械复制所有默认行。
这些是新建工程的规范类型；现有未请求字段与未知合法的 typed map/list
仍按增量编辑规则保留。Source loader 或插件是否兼容其它类型，需要独立
原生和运行验证，不能仅因与属性页输出类型不同就宣称通信必然失败。

TCP port 是端口号；COM port 是串口号，不能把字符串 `COM3` 写入整数 port。基础串口参数使用数字，parity 使用原始选项例如 `N`。不要把 IP 放在 extProperties 后让 connection.ipAddress 留空；若 catalog 同时给 `tcp_ip`/`tcp_port` 属性，应与 connection 中的用户设置一致。

### 新建向导默认与已有文件的区别

先区分“复现原生向导初始保存”与“按所选型号/接口元数据生成离线配置”，
不能将两者混称完全相同的向导默认值，也不能将 `[defaults]` 整体复制为
`extProperties`。向导把 `tcp_ip/tcp_port/com_port/baud_rate/data_bits/stop_bits/parity`
等固定通信项放入 `connection`；参数表过滤这些固定键，高级默认项单独处理
名称含 `timeout` 的参数及 `max_read/max_write`。所以新建时不额外向 `extProperties` 添加
`tcp_ip/tcp_port` 等重复连接别名。

原生向导通过 `resolveDefaultTcpIp` 处理 TCP 地址：`tcp_ip` 去除首尾空白后
为空或缺失时，编辑框初值为 `127.0.0.1`，不保存元数据中的空字符串。
这是界面初值，不是发现的设备地址，也不授权连接本机服务；用户已指定真实
地址或明确要求其它静态值时按其要求填写，不用该初值覆盖用户配置。

原生菜单新增路径是 `WorkspacePanel::createDeviceForItem` 中新建 `DeviceDefinition`
后调用 `AddDeviceDialog::applyToDevice`。当前路径不另外赋值
`connection.stationNumber`、`limits.maxReadCommandSize/maxWriteCommandSize`，
所以三者保留设备初值 `0`，不会自动从 `dev_addr`、`station_no` 或
`model_segment_sets` 复制。协议参数仍在 `extProperties` 按自己的名称保存。
离线元数据配置可以明确填写所选接口的 `limits`，但站号等用户设置须单独
说明依据，不能把所有名称相似的参数视作同一字段。

向导的初始 `max_read/max_write` 来自 entry 限值且为整数；若打开高级窗口
并确认，文字编辑器会将其保存为字符串。已有这种合法值不能只因与初始类型
不同就删除或强制改写。多接口 entry 的 `defaultComm` 是各协议默认值合并，
同键取合并遍历中首次出现值，entry 限值是各支持协议的最大值；精确选定协议
的离线配置应使用该接口条目，不能声称它与这类合并向导状态逐字段相同。

向导将 `driver.companyAlias` 与 `driver.companyName` 均写为 entry 的公司显示名；
metadata 的 `company` 行最后一列是实现名称 `implementationName`，不是厂家别名。
已有设备的合法公司别名仍保留，不在普通参数修改时重置。

已有工程中合法的重复别名属于另一种情况：只改连接时同步已有别名，不因
新建规则就顺手删除旧配置。别名与 connection 值相同也不能据此声称已通过
通信；插件是否消费或覆盖这些键，需要实际协议验证。

COM 向导端口控件范围为 `1..256`。例如 metadata 的 `com_port=0` 在当前
向导中会被钳为保存值 `connection.port=1`；这仅是配置初值，不证明机器存在
COM1，也不证明设备在线。真实串口和写入目标仍由用户确认。不要将这个
COM 规则套到 TCP 端口，或擅自同步名称不同的站号参数：`connection.stationNumber`
与某驱动的 `extProperties.station_no` 可以是独立字段，按该驱动和实际
保存源码判断，不能仅因名称相似就覆盖其中一项。

源依据：`AddDeviceDialog::isFixedCommKey`、COM端口范围、默认值应用、
`openAdvancedDialog/currentExtProperties/applyToDevice`；`WorkspacePanel::createDeviceForItem`、
`DeviceDefinition` 成员初值、`DevicePluginMetadata::resolveDefaultTcpIp`、
`DevicePluginCatalogService` 中 `mergedDefaultComm/expandCatalogEntry`、
`SourceDeviceStorage::serializeDevice/loadDirectory`。此段解释新建投影，
不替代设备、串口或真实读写验收。

### 响应超时、连接超时与运行器版本

按所选驱动的真实参数名称保存；常见`timeout`是单次I/O响应等待，`connect_timeout`是建立连接等待，不能改其中一个来冒充另一个。配对运行端源码已修复“调用固定1000ms覆盖已保存timeout”的问题：插件接受的正整数`timeout`同步到既有客户端，直接/后台读、写及读改写使用这个值；没有有效保存值时保留原客户端默认，插件自身参数校验不变。

这是源码及隔离运行器修复，**不表示旧安装运行器已经替换**。旧运行器遇到较慢回复而提前失败时，应报告版本/参数消费缺口，不让AI改地址、改LOCAL或伪造成功。单次I/O等待与写请求整体排队期限是独立限制，不能假定增大`timeout`会无限延长整体请求；同步调用的等待也可能阻塞当前回调。更长等待、组合读改写及关页/退出取消需单独验证。

### 整台设备禁用

禁用 dev 时同时保存 `enabled:false`、`featureFlags:0`，保留设备参数、
点位和绑定 ID；不要删除设备或清空点位来替代禁用。启用时保存
`enabled:true`、`featureFlags:1`；既有非零 featureFlags 也按启用处理。

更新后的编译器将状态写入 XDP `dc_dev.is_disable`：`1` 为禁用，`0` 为启用。
配套运行器在创建采集会话之前跳过禁用设备，不加载其采集插件、不创建工作
线程、不打开连接、不轮询；即时及排队读写返回 `device_disabled`，仿真也不
生成该设备的采集值。页面绑定声明可以保留，但不能据此认定设备正在采集。
旧 XDP 缺少该列或列值为 NULL 时保持原先启用行为。

修改后必须重新编译工程并让配套的新运行器加载新 XDP；只修改源 JSON 或
使用旧运行器不能保证停止采集。这是工程加载时生效的状态，不是已公开的
运行中热切换接口。本机模拟验证不等于真实 PLC 或其它平台验收。

`ui:enable/disable`操作的是页面控件ID，不是设备ID，不能用隐藏/禁用控件来停止采集。动作目录中的设备`disconnect`会请求断连并安排重连，也不等于保持禁用；当前公开接口未提供逐设备运行时enabled setter。需要改变禁采状态时按上述工程配置与重新加载流程处理，不猜`stopDevice/setDeviceEnabled`之类未发布方法。

## 修改连接

修改端口时保持 `connection.port` 与已有 `extProperties.tcp_port` 一致。
站号则区分基础 `connection.stationNumber` 与驱动参数 `extProperties.dev_addr`：
二者不是必须恒等的源格式约束，原生新增向导可以合法保存基础站号0和驱动参数
`dev_addr:"1"`。普通新增、重载和检查不得为了消除差异自动改写任何一层。
用户明确要求改变实际站号时，按所选驱动确认真正生效的参数及是否同时修改基础字段，
不要仅因 `station_no` 等名称相似就同步。

源码链为 `ProjectStorage` 把基础站号写到 `dc_dev.dev_addr`，配对运行器的
`project_db.cpp` 将其读为 `deviceAddress`。worker 的
`CCollectedDeviceWorkerSession::ensureConnectionOpened` 先配置连接，再在已有设置
成功且基础地址非空时调用 `setProperty("dev_addr", ...)`；之后仅在设置仍成功时
逐项应用非空 extProperties，后者可能覆盖同名参数。前一步被驱动拒绝时不能保证
执行到覆盖步骤，所以这只是保存/应用顺序说明，不是通信可用证明。
`hmi.py check` 对两层站号不一致返回 `station_parameter_precedence` 非致命提示，
不再错误要求相等。数值合法性仍单独校验：基础站号及元数据明确声明的 `dev_addr`
接受非布尔整数、有限且无小数部分的数字、十进制整数字符串；abc、布尔、null、
小数部分非零和NaN不合法。这里不新增厂商站号范围限制。未被所选元数据声明的
未知合法扩展属性仍按原类型保留，不凭同名就新增数值约束；已有 TCP 端口别名
一致性检查保持不变。

部分 `wizardInitial` 草稿忠实保留向导端口0。它们会明确将 `connection.port`
列入 `readiness.requiresUserValues`，不自动改成猜测端口，也不能视为完整可用配置。

连接和请求超时是不同的毫秒参数：`connect_timeout` 与 `timeout`。保留 catalog 给定默认值（当前常见值为 3000）；不要根据一次扫描消耗的剩余超时替换工程默认值。

更换型号时重新计算 defaults、段集合和 limits，检查所有已有点位与绑定；保留用户明确修改且仍被新型号支持的属性。不要仅更换公司和型号文字。

离线生成可以完成所有连接配置，但不能声称 IP 在线、端口可通、驱动已通过实际读写验证。

## 源码依据

- `src/workspace/AddDeviceDialog.cpp`：`currentExtProperties`、`applyToDevice`。
- `src/document/SourceDeviceStorage.cpp`：`serializeDevice`、`loadDirectory`，含 featureFlags 的加载优先级。
- `src/device/DevicePluginMetadata.cpp`：defaults、model_segment_sets、segments 分节解析。
- `src/device/DevicePluginCatalogService.cpp`：真实 `driverFile` 来自插件文件名；`ProjectStorage.cpp` 编译写入 `dc_dev.plugin_lua_file`。
- `src/document/ProjectStorage.cpp`：`ensureCurrentDeviceEnableSchema` 与 `dc_dev.is_disable` 状态保存。
- `../tn_ai_app/src/database/project_db.cpp`：禁用状态读取及旧 XDP 默认启用兼容。
- `../tn_ai_app/src/document/runtime_collected_models.h`：采集记录的 `enabled` 状态。
- `../tn_ai_app/src/service/collected_io_runtime_service.cpp`、`../tn_ai_app/src/service/virtual_plc_runtime.cpp`：会话、读写及仿真禁用保护。
- `../tn_ai_app/src/runtime/collected_device_worker_session.cpp`：`CCollectedDeviceWorkerSession::ensureConnectionOpened`，属性应用顺序；跳过 `protocol` 和 `test_` 前缀。
- `../dc_serv/dc_tn_v2/plugin/modbus_tcp/modbus_tcp_metadata.h`：当前通用 Modbus TCP 默认值。
