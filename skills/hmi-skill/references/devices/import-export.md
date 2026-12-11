# 点位复用与 CSV 导入

离线编辑优先直接操作设备 JSON，完整保留 [点位与成员](points-and-members.md) 以及 [持久字段](persisted-field-inventory.md)。CSV 是设计器辅助交换入口，不是新的工程保存格式；只含部分列，不能替代设备完整 JSON。

点位管理器和绑定对话框的地址标签库共用同一个 CSV 导入器。优先使用点位管理器导出的 UTF-8 表头。工具按列名读取地址段、地址、数据类型、长度、位起始、说明和读写权限。说明支持 CSV 引号内的逗号、双引号和换行。Modbus 工程使用从 1 开始的显示地址时，导出的 `Address` 填显示值，导入后按当前设备配置换算为存储偏移。

```csv
Point Name,Segment,Address,Type,Length,Bit Start,Description,Access Mode
Pressure,4x,131,UINT16,1,-1,Pressure input,read
```

地址标签库里的六列旧模板 `Name,Segment,Address,Type,Length,Description` 使用原生存储偏移。带 `Bit Start` 和 `Access Mode` 的新版导出表按设备显示地址转换。已登记点位 ID 由导入入口保留，新点分配独立 ID。重复点位、未闭合引号和驱动不允许的读写权限会阻止该批次新增。

复用已有点位时保留或明确重映射 pointId、members[].pointId、控件和逻辑引用；不要只复制可见名称/地址而丢失采样、上报、Lua 转换和设备型号。UI 导入成功只代表记录加入，地址能否采集仍由对应驱动/型号和现场配置决定。

在设计器连接会话中，AI 应先查询已保存的点位，再用真实 `deviceId` 和 `pointId` 绑定控件。CSV 导入后需保存工程才能读回新增点位。具体操作见[点位绑定](bindings-and-value-sources.md)。代码位于 `AddressTagLibraryDialog.cpp`、`DeviceVariableEditorDialog.cpp` 与 `SourceDeviceStorage.cpp`。
