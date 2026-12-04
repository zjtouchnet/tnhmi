# 采集历史与趋势数据

测量历史写到 `.tnp.history.groups`。创建点位、绑定一个数值控件、创建趋势图都不会自动等同于采集历史任务；需要显式配置采样组并在显示控件中关联所需点位/任务。

```json
{
  "groups":[{
    "groupId":"process_history","name":"工艺记录","enabled":true,
    "sampleMode":"periodic","samplePeriodMs":1000,
    "trigger":{"expression":""},
    "storage":{"directory":"data/history","retentionDays":30},
    "points":[{"deviceId":"PLC1","pointId":"temperature","enabled":true,"deadband":0.1}]
  }]
}
```

`groupId/name` 非空，组 ID 不区分大小写唯一。源格式接受 `periodic/change/periodicAndChange/triggered`，**这不是全部模式已实现的证据**：当前已接通的原生链路是 LOCAL HMI 的 `periodic`，非周期模式、外部设备任务会明确返回未支持，不将它们静默改为周期模式。周期 `samplePeriodMs` 为 100–86400000 ms；`storage.retentionDays` 为 1–3650。当前生成该链路时用真实 LOCAL 点位及 periodic，不能仅写 trigger.expression 就宣称条件采样可运行。

设计器打开包含启用的非周期任务的工程时保留原配置并显示定位提示，构建前要求改用 `periodic` 或禁用该任务。不会在打开、保存或编译时静默改写采样模式。随产品提供的运行样例使用当前支持的周期采样；未实现模式在测试报告中单独列出。

每条 `points[]` 必须有 `deviceId/pointId`；`deadband>=0`，`enabled` 是 boolean。当前验证器对所有组整体检查 `deviceId::pointId` 唯一，**同一点不能分配到两个组**。更改点位 ID 时同步更新这里的引用；不要用点位显示名称代替 ID。

`deadband` 是变化采样概念，不是模拟量比例或报警阈值；在当前周期链路中不用于屏蔽相同值的周期记录。用户需要尚未实现的模式时，应明确缺口，不生成看似启用但不能执行的配置。

保存目录使用项目适用的相对路径，不插入开发电脑绝对路径。源工程只声明记录方式；历史数据库是在运行时逐步产生的，生成空数据库文件不能证明采集有效。

编译后对应 `history_task`、`history_task_point` 表；后续原生验证应检查任务解析、点位能读取、到周期确有写记录、历史显示能查到。离线生成只需这些配置和实际点位引用。

当前实现复用现有日库 `dc_db_YYYYMMDD.db` 的 `dc_data(var_id,var_name,pick_time,value)`，直接读取有效 LOCAL 地址；失败读数不保存，不启用 PLC 采集或网络上报。history 任务使用独立元数据，不能把点位的 reporting/cycle_report_type 打开来冒充历史任务。禁用组或组内点不参加这条采样链路；其它独立的点位上报/存储设置应分别说明。

目录和保留天数是现有单存储根目录契约：明确设置的站点 `data_save_directory/data_retention_days` 优先（即使显式值等于默认值），未明确设置时使用启用任务的唯一目录/保留天数。没有站点覆盖且多个任务值冲突时必须报错，不能擅自合并或忽略；相对目录按运行器应用目录解析，不是工作目录。隔离 QA 的绝对 owned 根目录覆盖不会写回工程源文件。存储、原生历史点位列表和查询使用同一解析结果；跨多个目录的独立存储尚不支持。

验收须包含周期到达后的真实数据库行、原生查询结果及禁用后不采样；只打开历史窗口或生成空日库均不算通过。不要由评估器插入标准答案或伪造采样时间和值。

任务和点位均有效但没有行时，先查存储服务错误与实际目标磁盘空间。现有 `data_min_free_disk_percent` 默认为 5%，另有最低剩余字节保护；磁盘还有几十 GB 也可能低于比例门槛而拒绝写入。保留用户的保护设置，不能靠降低门槛、打开网络上报或直接插 SQL 伪造成功。释放空间后只复测受阻的采样/查询链路。

源码依据：`src/document/SourceProjectDataDocument.cpp::validate` 对历史组的验证；`SourceProjectDataCompiler.cpp::compileHistory`；运行端 `../tn_ai_app/src/service/collected_data_history_service.cpp`、`src/runtime/runtime_collected_history_dialog.cpp`。
