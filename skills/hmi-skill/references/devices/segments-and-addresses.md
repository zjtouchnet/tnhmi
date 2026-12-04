# 地址段、地址格式和数据类型

## 从 catalog 取地址契约

原始 `[segments]` 每行基本字段是 `set,name,value_type,start,end,dot_range,rw`。`[model_segment_sets]` 负责型号/接口到 set 的映射，后续可含 max_read/max_write。额外地址语法 section 也必须保留和使用，不能只截取七个字段后丢弃 grammar。

- name 是传给驱动的段名，大小写与 catalog 一致。
- start/end 是字符串边界，可能是十进制、十六进制、带前缀或符号地址；不要一律转成整数。
- value_type 描述段的存储粒度，不等于用户数据类型。
- dot_range 是允许的位数，例如 16 表示位下标 0…15，不是数组长度。
- rw 是 `r`、`w`、`rw`；只读段不能成为写入目标。

地址 JSON 永远分开存 `segment` 和 `address`。例如 `{"segment":"4x","address":"0"}`，不能保存 `address:"4x4x0"`。带名称的协议按 catalog addressGrammarKind/addressGrammarExpression/addressGrammarOptions 及示例填写；不适用通用数字递增时逐项给明确地址。

## 段粒度与点位类型

| 段粒度 | 默认绑定类型 | 可用数值宽度原则 |
|---|---|---|
| bit | BOOL | 仅 BOOL |
| byte | INT8 | 8 位及以上整数、BCD、浮点 |
| word / W | UINT16 | 16 位及以上 |
| dword / DW / D / DB | INT32 | 32 位及以上 |
| float / DW(FLOAT) | REAL32 | 32 位及以上 |
| qword / QW / LW | INT64 | 64 位 |
| double | REAL64 | 64 位 |
| string | String | String、Raw |
| raw | Raw | Raw |

数值类型规范拼写：`BOOL`, `INT8`, `UINT8`, `INT16`, `UINT16`, `BCD16`, `INT32`, `UINT32`, `BCD32`, `REAL32`, `INT64`, `UINT64`, `BCD64`, `REAL64`, `String`, `Raw`。选择器对数值段也可允许 String/Raw；最终仍应满足具体驱动能力和长度。TagName 类段可支持全类型，不得仅依据段名猜类型。

`length:1` 表示一个类型值。例如在 word 段中 REAL32 的一个值需要两个 word；长度不是固定的寄存器数量。连续生成必须把类型跨度与段单位换算后再决定步长。

## Modbus

当前通用 `modbus_tcp` metadata：0x/1x 为 bit，3x/4x 为 word；1x 与 3x 只读。catalog 的手册范围可为 `4x:40001…105536`，但当前默认 `address_base=0` 时输入和保存的是 PDU 偏移 `0…65535`，不能把 40001 原样当第一个寄存器。绑定规范也是零基 offset。

上述 `address:"0"` 新建建议仅适用于当前**通用 `modbus_tcp`** 契约，不能外推到 ABB、Schneider 或其它 Modbus 兼容厂家驱动。先按实际 driver/model/interface 取得段边界和地址换算，再选择合法起始地址；同样叫 `address_base=0` 不保证所有驱动都接受地址0。已有工程若显式使用 address_base=1，必须保留其语义、核对现有地址表示与设备 parser；不要只切换开关而不转换所有地址。原生选择器有手册显示/存储 offset 转换；UI 显示的地址不一定是文件里应该写的地址。

注意：当前插件数字地址 parser 对输入长度另有限制，因此不能仅因 metadata 上界是六位数就保证 address_base=1 的全部上界可被驱动接受。离线校验负责已知结构和范围，真实驱动验证负责 parser 实际行为。

### 已核实的 ABB AC500 4x 单值边界

对 `abb_ac500_modbus_tcp / AC500 / Ethernet` 的 `4x`、`UINT16`、`length:1`，当前驱动入口实际 include
`schneider_modbus_tcp.cpp`。`parse_dec5_address` 先要求1–5位十进制文本，随后检查段原始范围1…65536，
再按 `address_base` 换算并检查16位协议偏移。因此当前输入边界为：

| 模式 | 本驱动可接受的输入 | 实际换算 |
|---|---|---|
| `address_base=0` | `"1"`…`"65535"` | 输入直接作为协议偏移；`"0"`先被段下界拒绝，`"65536"`会越协议偏移上界。 |
| `address_base=1` | `"1"`…`"65536"` | 输入减去本段下界1；`"1"`对应协议偏移0。 |

例如当前base0工程的`"10"`→`"12"`是合法小修改；`"70000"`无论如何不能保存为此契约的合法地址。
这里的base1不是把`"40001"`自动解释为偏移0，不要套用通用Modbus手册编号示例。
这只说明上述明确型号/接口/段/类型/长度的当前解析器规则，**不是通信或厂家硬件验收**；
其它段、位寻址、宽类型与数组跨度必须另核，不能据此声称所有ABB或Schneider型号同一范围。

## OPC 和本地 HMI

OPC UA 点位将 namespace 放 `segment`，identifier 放 `address`。例如 `ns=2;s=Machine.Speed` 分解为 `segment:"2",address:"Machine.Speed"`；数字 identifier `1234` 用 `ns=2;i=1234` 展示。不要把完整 NodeId 重复拼进 segment/address。OPC DA 使用 ItemID 为 address，可用 fields.opc_group 记录 group，普通 PLC 的地址段推断不适用。

内置本地设备为 ID `"0"`。默认源文件是 `device/local_hmi.json`；若项目 manifest 的 `paths.devices` 配置了其它目录，则在该目录下查找同名 `local_hmi.json`。在 Local HMI 中，LW/RW 的物理粒度始终是 16 位 word，不能因段名 LW 将其推断为 64 位；一个 `length:1` 的 INT32/REAL32 点占用 2 个连续 word，INT64/UINT64/REAL64 占用 4 个连续 word。内置段包括 LB（0…1048575）、LW/RW（0…524287）及 LW_Bit/RW_Bit（word.bit）。RW 的保持性与本地运行器持久化有关，不是外部 PLC。

## 源码依据

- `src/device/DevicePluginMetadata.cpp`：`toDeviceInterfaceSegment` 将 value_type 映射为 bitWord、将 start/end 组合为 addrRange，并保存 grammar。
- `src/workspace/AddressBindingPayloadUtils.h`：`addressBindingTypesForSegmentBitWord`、`addressBindingTypeBits`、`normalizeModbusAddressBinding`。
- `src/workspace/DeviceVariableEditorUtils.h`：`devicePointTypesForSegment`、`normalizedOpcUaPointAddress`。
- `src/workspace/DeviceVariableEditorDialog.cpp`：`displayAddress`、`storageAddress`。
- `src/workspace/ControlDcValueSelectDialog.cpp`：本地段定义与选择验证。
- `../dc_serv/dc_tn_v2/plugin/modbus_tcp/modbus_tcp.cpp`：`parse_address_result` 及数字地址解析分支。
- `../dc_serv/dc_tn_v2/plugin/abb_ac500_modbus_tcp/abb_ac500_modbus_tcp.cpp` 的实现include链，及 `schneider_modbus_tcp/schneider_modbus_tcp.cpp::parse_dec5_address`：上述ABB 4x单值特例；本轮取证源码SHA分别为`432de5d3d185819c38251c4fb37d446e7408cb0c40578d46255034c59d9fd7aa`、`d7d4ef1bbc404d78212d0f8e76cc59efd9ef05dab7b0b565f48a519d326eb0cc`。源码路径仅作溯源，外部消费者使用上面的随包规则，不需要访问这些源码目录。
