# 设备领域入口

设备增删改、批量点位和已登记点的控件绑定，先读[联动流程](device-point-binding-workflow.md)，使用同一 `device-inspect → device-plan → device-apply` 入口。下列专题只在本轮缺少对应契约时展开；不因修改已有工程就默认读取完整字段总表。直接地址/表达式或专属嵌套绑定按流程中的分支处理，不额外造点。

| 层级 | 专题 |
|---|---|
| 仪器手册、协议报文与自定义采集 | [根据通讯手册编写 custom_lua 采集脚本](custom-lua.md) |
| 联动操作入口 | [设备增删改、点位批量与控件绑定](device-point-binding-workflow.md) |
| 驱动与通信 | [型号接口和连接](drivers-and-connections.md) |
| 地址语法与类型 | [地址段、边界和粒度](segments-and-addresses.md) |
| 采集定义与成员 | [点位和成员](points-and-members.md) |
| 页面/动作接线 | [读写绑定和值来源](bindings-and-value-sources.md) |
| 位域与数据转换 | [位域、字节序、批量编辑](bitfields-byte-order-and-batch.md) |
| 仿真与观测 | [仿真和监控](simulation-and-monitoring.md) |
| 完整字段覆盖 | [持久化字段总表](persisted-field-inventory.md) |
| 实施示例 | [完整设备 JSON](offline-device-examples.md) |

设计器连接模式以当前 `tn_dc.dll` 或 `libtn_dc.so` 为准，按[元数据驱动创建](ai-configuration-authoring.md)选择和新增。包内 `catalogs/devices/index.json` 以及关联 metadata 是有版本的离线快照，仅用于显式外部文件模式。

无需运行 Python 或遍历 metadata 时，按文件读取：先在 `catalogs/devices/index.json` 选精确 `driverId`，再读 `catalogs/devices/profiles/<driverId>/index.json`，按 `modelCode` 和 `interfaceName` 只打开匹配的 `profileFile`。该 profile JSON 为 `wizardInitial` 与 `metadataPreset` 分别保留完整结果；可生成的结果包含原始 warnings、conflicts、readiness 和 `parameterDefinitions`。若源 metadata 不足以生成某模式，则保留 `projectionUnavailable`、原异常类型和消息，不猜缺失值。它们是静态配置资料，不是设备、凭据或通信验证结果。

普通模型不要遍历全部 metadata。只有驱动/型号/接口未知时才用 `python scripts/catalog.py devices search <厂家或型号>` 发现候选；已知三者则无需先搜索。批量工具会加载精确 typed 草稿；只有要核对参数、补用户值或处理 readiness 时才另查 `devices show`。没有精确匹配时保留待确认状态，不选“最像”的结果。

新建设备要取得可直接使用的正确类型默认结构，在精确查询后加
`--draft-mode wizardInitial`（复现新增向导初值、未确认高级窗口）或
`--draft-mode metadataPreset`（所选型号/接口元数据优先）。不要手抄 raw defaults
或混用两种投影。按 [默认草稿](drivers-and-connections.md#typed-新建设备默认草稿)
读取 readiness、warnings、conflicts，再单独确定唯一ID、位置、业务名称和启停。
