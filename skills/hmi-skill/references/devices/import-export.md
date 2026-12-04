# 点位复用与 CSV 导入

离线编辑优先直接操作设备 JSON，完整保留 [点位与成员](points-and-members.md) 以及 [持久字段](persisted-field-inventory.md)。CSV 是设计器辅助交换入口，不是新的工程保存格式；只含部分列，不能替代设备完整 JSON。

`AddressTagLibraryDialog::importPoints()` 使用 UTF-8，第一行无条件跳过作为表头。其列顺序为名称、地址段、地址、数据类型、长度、说明。前四列必须非空，至少五列；长度无法解析时用 1，小于 1 也钳制为 1。名称重复（忽略大小写），或地址段和地址均重复（忽略大小写）的记录会跳过。

```csv
Name,Segment,Address,Type,Length,Description
Pressure,4x,0,UINT16,1,Pressure input
```

该入口重新分配点 ID，设置默认读写类型、字节序、上报等字段，不保留原项目 ID 或完整高级配置。它按单行切分并切换引号状态，不是完整多行 CSV 解析器；不要把包含换行的说明直接交给这个入口。复杂数据转成设备 JSON 更可靠。

复用已有点位时保留或明确重映射 pointId、members[].pointId、控件和逻辑引用；不要只复制可见名称/地址而丢失采样、上报、Lua 转换和设备型号。UI 导入成功只代表记录加入，地址能否采集仍由对应驱动/型号和现场配置决定。

源码依据：`src/workspace/AddressTagLibraryDialog.cpp::importPoints`、`src/document/SourceDeviceStorage.cpp`。
