# Modbus TCP 设备与点位闭环

![设计器验证预览](preview.png)

本示例用于学习普通模型最容易遗漏的“设备配置到页面读取”完整链路。工程内包含厂家、驱动、型号、接口、连接参数、地址基准、字节序、地址段、点位、成员及 LCD 读取绑定。设备默认禁用，不会因打开示例而连接网络。

## 原始需求

创建一个 Modbus TCP 监控页，读取站号1的保持寄存器偏移0，类型 UINT16。用户尚未提供实际设备 IP、压力量程和单位，因此使用文档保留示例地址 `192.0.2.10`，页面明确显示待确认项，并保持设备禁用。

## 决策来源

- `driverId=modbus_tcp`、型号 `Modbus TCP`、接口 `Ethernet` 来自技能库对应 metadata。
- 默认端口502、站号1、`address_base=0`、字节序和120/120批量限制来自该精确型号/接口。
- `segment=4x`、偏移地址 `0`、`UINT16` 和只读模式来自本示例需求；没有把40001与偏移0混写。
- IP使用文档保留地址，仅供结构演示；不是发现结果。厂家保存为 metadata 中的 `Modbus`，不是从IP或端口推断。

复现查询：

```text
python scripts/catalog.py devices show modbus_tcp --model "Modbus TCP" --interface Ethernet
```

## 修改为现场工程

同步修改 `connection.ipAddress` 与 `extProperties.tcp_ip`、`connection.port` 与 `extProperties.tcp_port`、`connection.stationNumber` 与 `extProperties.dev_addr`。按设备手册确认 `address_base` 后再填写地址。确认量程和单位后增加明确换算，不要用 `decimalPlaces` 代替缩放。最后把 `enabled/featureFlags` 一致启用并执行真实运行器和 PLC 采集验证。

## 检查

```text
python scripts/hmi.py check assets/examples/modbus-device-monitoring/project.tnp
```

离线检查只能证明静态配置闭环，不能证明网络、驱动加载或采集值正确。

本目录自带 `verification-summary.json` 和预览图；外部维护报告不是使用依赖。
