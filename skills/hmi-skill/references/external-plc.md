# 外部设备与点位

## 创建设备

在设计器项目会话调用 `hmi_device_add`，传入用户已给出的厂家、型号、接口、传输方式及连接参数。只需查询驱动时，使用 `hmi_device_catalog_query` 的 `catalogOnly:true`。以当前驱动目录和工具回执确认实际设备 ID。

候选不唯一时，按宿主返回的选项选择设备。连接参数缺失时只补其列出的字段，继续用原 `operationId`。遇到 `endpoint-exists` 时核对站号等路由信息和现有设备 ID，由用户确认复用还是独立配置。

## 添加点表

用 `hmi_external_plc_apply` 传实际 `deviceId` 和点表。每行核对名称、地址段、地址、数据类型和权限。按用户给出的点表填写，监控点优先配置为只读。需要核对差异时传 `previewOnly:true`；确认后用同一个 `operationId` 保存。结果待确认时先用回执中的状态查询，续做同一次操作。

以下示例适用于已配置通用 Modbus TCP 或 RTU 的仿真设备。把 `DEVICE_ID` 换成实际保存的设备 ID。

```json
{
  "operationId": "preview-sampling-points",
  "deviceId": "DEVICE_ID",
  "addressNotation": "reference",
  "previewOnly": true,
  "points": [
    {"name": "温度", "segment": "4x", "address": "40001", "dataType": "UINT16", "accessMode": "read"},
    {"name": "压力", "segment": "4x", "address": "40002", "dataType": "UINT16", "accessMode": "read"}
  ]
}
```

通用 Modbus 用 `reference` 表示手册编号，用 `displayed` 表示 HMI 地址选择器中的值。当当前驱动发布相应换算时，`4x` 手册编号 `40001` 对应选择器显示 `1` 和持久化偏移 `0`。其它协议按实际目录里的 `pointAddressInput` 处理。有编号歧义时先确认点表使用的记法。

## 绑定与改址

- 以保存回执里的 `deviceId` 和 `pointId` 为准。给现有控件绑定时，用 `hmi_external_plc_bind` 传实际 `pageId`、`widgetId` 和读写方向。给新控件配置绑定时复用点位回执中的完整绑定，保留类型和长度。
- 改址前先核对实际页面、控件和脚本引用。通用 Modbus 已登记点位可以用 `hmi_external_plc_relocate` 预览并提交。已识别的绑定随点位更新，按该 ID 读取的 Lua 继续复用原 ID。动态 Lua、间接别名和原始地址字符串根据审查结果人工核对。
- 用本机仿真核对显示、读回值和通信失败时的反馈。现场写入或部署按用户授权及原生联锁执行。报告分别说明配置保存和实际运行结果。
