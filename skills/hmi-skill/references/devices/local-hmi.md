# 内置本地 HMI：不用查插件型号

`local_hmi` 是内置设备，固定 `deviceId: "0"`、`driverId: "local_hmi"`、`interfaceId: "__local_hmi__"`。它没有 PLC 厂商、TCP 端口或插件 meta 型号；不向驱动库查找它的 `[models]`。

直接复制 `assets/starter/device/local_hmi.json`，再按需求编辑 points，或调用：

```text
python scripts/catalog.py devices show local_hmi
```

命令返回完整本地设备模板和上述说明。LW/LB 等地址、类型、长度与点位格式见 `segments-and-addresses.md`、`points-and-members.md`；用该模板不意味着所有地址均支持任意类型。页面 readDevice/Interaction V2 写地址中的设备 ID 也用字符串 `"0"`。仿真设置仍按 `simulation-and-monitoring.md` 配置，不能用设备默认值冒充读取成功。

在设计器的界面编排或工程对话中，地址和类型已知时用 `hmi_local_plc_apply` 一次保存。给 `STRING` 或 `RAW` 传 `length`（字节），读绑定使用保存的同一类型与长度。使用 Lua 按 ID 写入时取回执中的 `pointId`。[连接模式建点示例](../mcp/typed-changes.md)

本地 HMI、禁用的 PLC 配置、实际在线 PLC 是三种不同状态。演示可以只使用本地设备；不要为了满足字段完整性虚构外部型号、连接或确认状态。
