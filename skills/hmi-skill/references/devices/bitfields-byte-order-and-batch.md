# 位域、字节序与批量地址

## 位地址与整型位域不同

原生 bit 段使用 BOOL；带 `.bit` 的地址必须由该段 grammar 明确支持，例如本地 LW_Bit 的 `0.3`。整型位域则保存基础地址、整型 type、bitStart 及 length：

```json
{"deviceId":"1001","segment":"4x","address":"0","type":"UINT16","bitStart":4,"length":3}
```

表示从一个 16 位值中取 bit 4…6，读出 `(raw >> 4) & 7`。不是读取 3 个 UINT16。普通值 bitStart=-1；位域要求 `0 <= bitStart < typeBits` 且 `1 <= length <= typeBits-bitStart`。点位使用 `fields.bit_start`（snake_case），绑定使用 `bitStart`（camelCase）。不要互换键名。

在设计器 AI 中使用 `hmi_external_plc_apply` 给已有外部设备新增位域点。提交基础地址、整数 `dataType`、`bitStart` 和以位计的 `length`。例如 Modbus `4x` 的 HMI 显示地址 `31`，`UINT16`、`bitStart:4`、`length:3`。同一底层整数中不重叠的位域可分别保存。使用原生回执的点位 ID 和读写绑定，回读时核对实际偏移、位起点及位宽。

位域写入需要保留其他位，运行器采用整型读改写投影；它不是 PLC 程序级原子操作保证。生成文件只能表达目标位域，不能宣称与 PLC 并发写入无竞争。

## 点位字节序和驱动字节序

使用 `hmi_external_plc_apply` 新增外部点位时，可按 `hmi_device_meta_query` 返回的类型选项为该行设置 `byteOrder`。例如 Modbus `4x_32Bit` 的 `REAL32` 可使用 `byteOrder:"CDAB"`。保存后核对点位 `fields.byte_code` 和工具的 `byteOrder` 回执，再使用保存的点位 ID 绑定控件。控件继承该点的值，绑定载荷只使用原生地址字段。

32 位支持 ABCD/BADC/CDAB/DCBA；64 位支持 ABCDEFGH、BADCFEHG、CDABGHEF、DCBAHGFE、EFGHABCD、FEHGBADC、GHEFCDAB、HGFEDCBA。默认省略 `byteOrder`。32 位数据包括 INT32/UINT32/BCD32/REAL32，64 位包括对应 64 位类型。一个底层整数中的多条位域使用相同字序，并按该字序检查位范围是否重叠。

驱动级字节序位于 extProperties，使用所选 catalog 给出的键和值。例如通用 Modbus TCP 的 `word_byte_order:"AB"`、`dword_byte_order:"AB CD"`。运行端在驱动解码后执行点位字序，再提取位域，写入时按反向顺序处理。按设备资料选择需要设置的一层，未指定的层沿用默认，避免两次换序。

点位处理脚本保存 `fields.enable_lua`（0/1）与 `fields.lua_str`；保留已有脚本，不要把页面事件脚本填入这里。脚本上下文和函数签名应按脚本专题核对。

## 批量新增与修改

先明确段单位，再算每点跨度。word 段的 UINT16 单值步长通常 1，REAL32 单值通常 2，REAL64 单值通常 4。数组还乘其元素数量；bitStart>=0 的位域只占一个底层整型值。不要机械使用“数据长度”等于地址步长。

为每个点显式分配不同 pointId、name、成员 ID，递增地址后检查整段末端不越界。十六进制、八进制、带 DB/标签前缀、数组下标等地址必须依 grammar；通用后缀递增只能用于已经确认合法的格式。TagName 无明确索引规则时要求逐个标签名。

修改既有批次保留 pointId、memberId、名称锁定、采样/上报/脚本字段。每点修改是 JSON 属性更新，不是重建整个设备并丢掉未知字段。重叠地址不一定错误（例如同一寄存器不同位域），但同段/同地址/同 bitStart/同 length 的意外重复应报告。

传输 max_read/max_write 是协议操作批量限制；文件里存在很多点不意味着单次读取可以超过限制。设备发现、地址点位生成和实际块读取是三个功能。

## 源码依据

- `src/workspace/DeviceVariableEditorUtils.h`：`devicePointByteOrders`、`normalizedDevicePointByteOrder`、`advancedDevicePointAddress`。
- `src/workspace/DeviceVariableEditorDialog.cpp`：`editExistingPoint` 保存 byte_code/enable_lua/lua_str，批量预览与地址键。
- `src/workspace/AddressBindingPayloadUtils.h`：位数与默认类型。
- `../tn_ai_app/src/collector/dc_hmi.cpp` 与 `../tn_ai_app/src/collector/dc_mgr.cpp`：点位字序、位域提取和写回。
- `../tn_ai_app/src/database/project_db.cpp`：读取 bit_start、data_len、byte_code。
