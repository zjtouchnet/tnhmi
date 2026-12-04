# 按设备地址读写 PLC

直接地址模式适合“用户点击后读取或写入一个明确地址”。如果只是持续显示变量，优先在设计器中配置绑定。

## 页面准备

- `device_id`：项目设备编号。
- `segment`：设备插件公布的地址段。
- `address`：设备地址，不是控件编号或采集变量编号。
- `write_value`：用户确认后要写入的值。
- `read_value`、`plc_status`：显示读取结果和操作状态。

## 调用顺序

读取签名为 `ui:read(deviceId, segment, address, dataType, length)`。写入签名为 `ui:write(deviceId, segment, address, value, dataType, length)`，注意写入值在数据类型之前。

失败后应立即读取 `ui:luaError()`，不要先调用其他 PLC 接口，以免错误信息被覆盖。写入必须来自明确的用户动作，并在连接真实设备前核对地址、数据类型、长度和插件单次传输限制。

> 示例不包含真实设备地址。调试阶段先连接测试设备并使用安全值；生产 PLC 写入仍需现场人工验证。
