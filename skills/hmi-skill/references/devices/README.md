# 设备、点位和数据绑定

本目录描述离线编写设备配置的实际文件契约。生成和修改只需要本技能包及其静态 catalogs；不要尝试加载驱动 DLL，也不要把设备在线探测当成生成工程的前置条件。设计器验证和真实设备采集是后续不同的验收步骤。

按任务读取：

- [统一执行入口](device-point-binding-workflow.md)：设备增删改、批量点位、已登记点绑定共用 `device-inspect → device-plan → device-apply`；先看适用边界，再按需展开下面专题，不每次全部读取。
- [驱动、型号、接口与连接](drivers-and-connections.md)：新建设备、替换型号、修改端口和站号。
- [地址段与类型](segments-and-addresses.md)：选合法地址段、地址范围、类型、Modbus/OPC/本地地址。
- [点位与设备成员](points-and-members.md)：保存点位、采样上报、稳定 ID、成员映射。
- [读写绑定与值来源](bindings-and-value-sources.md)：控件绑定、动作输入和输出的区别。
- [位域、字节序与批量编辑](bitfields-byte-order-and-batch.md)：标量、连续值、位域、地址递增。
- [完整设备示例](offline-device-examples.md)：可保存为设备文件的本地与外部设备示例，以及修改步骤。
- [仿真与采集监控](simulation-and-monitoring.md)：全部仿真字段与模式、缓存查看和在线发现边界。
- [持久化字段总表](persisted-field-inventory.md)：设备域完整源字段和保留的旧编译字段、传输高级属性。

使用包内驱动 catalog 中的原始 metadata，按驱动 → 型号 → 接口 → 段集合解析。不能仅因同属 Modbus 就把其他厂家的地址段或型号填入设备。通用 Modbus 的公司是 `Modbus`，不代表已解析到实际硬件厂家；离线资料没有提供的硬件身份必须保留为待确认信息。

## 源码依据

所有路径相对设计器仓库，`../tn_ai_app/` 为配对运行器，`../dc_serv/dc_tn_v2/` 为插件仓库。源码路径供技能维护者溯源，技能使用者不需要这些仓库。

- `src/document/SourceDeviceStorage.cpp`：`serializeDevice`、`loadDirectory` 是设备 JSON 的最终依据。
- `src/workspace/AddDeviceDialog.cpp`：`currentExtProperties`、`applyToDevice` 是驱动选择落盘字段依据。
- `src/device/DevicePluginMetadata.cpp`：`parsePluginMetaDefinition`、`toDeviceInterfaceSegment`。
- `src/workspace/ControlDcValueSelectDialog.cpp`：地址选择与本地地址段。
- `../tn_ai_app/src/database/project_db.cpp`、`../tn_ai_app/src/runtime/collected_device_worker_session.cpp`：编译后读取和采集消费。
