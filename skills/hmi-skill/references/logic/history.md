# 采集历史与趋势数据

测量历史写到 `.tnp.history.groups`。显式配置采样组后，可在图表中关联对应点位。

## 文件模式

直接读取工程入口的 `paths.devices`，按设备文件中的 `deviceId` 和 `points[].pointId` 共同定位可读点。先检查已有分组，保留原 `groupId` 和未涉及的点位。不要把新测量量套用旧变量 ID，否则历史查询可能混合两种含义。当前启用的任务用本地 HMI 的周期采样。第三方工具可直接编辑 `.tnp`，无需启动设计器。随包的 `python scripts/hmi.py check <工程目录>` 可核对分组、周期、归属和重复引用。需要设计器专用工具时再使用下一节。

改址前对照原点表与拟写点表。若同一启用的本地历史点保留 `pointId`、继续使用同一历史目录，段或地址却改变，先向用户说明受影响的点号和新旧地址。日库没有采样时地址，保留的旧行在历史查询和 CSV 中会显示当前地址。同一测量量迁址可以继续，改成另一种测量量时建议新建点号并同步分组与其他引用。仅改控件绑定不等于改了历史点。

查看 `device-plan`、`device-apply`、通用 `plan/apply` 和文件编辑回执的 `warnings` 中的 `history_source_changed`。这是有前后版本时的提示，不拦截保存。只有改后文件时，`check` 无法推断原地址。切勿据此认定现场已有旧行或自动清库。

按本次任务的单位和点位 `fields.var_unit` 核对显示值。原生历史 CSV 的六列中没有单独的单位列，不能把当前的单位自动套用到更换量程或来源之前的记录。离线校验不证明已有采样行。

## 在设计器里新增或修改采集组

1. 调用 `hmi_project_data_query`，把 `{"section":"history"}` 与 `{"section":"device_points","deviceId":"0"}` 放在同一个 `queries` 数组里，取得已保存的组、点位 ID 和工程版本。这里 `deviceId:"0"` 表示本地 HMI。
2. 用 `hmi_change_apply` 提交 `project.set`。新增组时，`section` 用 `"history"`，`path` 用 `["groups"]`，`value` 放查询返回的原有组和完整的新组。已保存的组为空时，直接传新组数组。修改既有组的周期或开关时，按 `groupId` 在最新查询中取实际数组下标，用 `["groups",下标,"samplePeriodMs"]` 或 `["groups",下标,"enabled"]`。点位开关的路径为 `["groups",组下标,"points",点下标,"enabled"]`。组 ID 和点位 ID 用来定位记录，路径里的数组下标用 JSON 整数。
3. 提交成功后独立查询 `history`，核对启用状态、周期、目录和点位引用。构建后核对运行包的任务和启用点位。如果还要验证实际采样，启动隔离运行端并查真实历史记录。

新增组使用 `project.set` 的数组替换入口。数组下标只用于已有历史组或点位，新增点位时更新目标组的 `points` 数组并保留已有点位。普通采集周期和组内点位的 `enabled` 都应显式写入。

下面是 `value` 所用的组数组所在结构，示例中的点位 ID 须替换为当前工程查询到的记录。

```json
{
  "groups":[{
    "groupId":"process_history","name":"工艺记录","enabled":true,
    "sampleMode":"periodic","samplePeriodMs":1000,
    "trigger":{"expression":""},
    "storage":{"directory":"data/history","retentionDays":30},
    "points":[{"deviceId":"0","pointId":"1003","enabled":true,"deadband":0}]
  }]
}
```

`groupId/name` 非空，组 ID 不区分大小写唯一。源格式接受 `periodic/change/periodicAndChange/triggered`，**这不是全部模式已实现的证据**：当前已接通的原生链路是 LOCAL HMI 的 `periodic`，非周期模式、外部设备任务会明确返回未支持，不将它们静默改为周期模式。周期 `samplePeriodMs` 为 100–86400000 ms；`storage.retentionDays` 为 1–3650。当前生成该链路时用真实 LOCAL 点位及 periodic，不能仅写 trigger.expression 就宣称条件采样可运行。

设计器打开包含启用的非周期任务的工程时保留原配置并显示定位提示，构建前要求改用 `periodic` 或禁用该任务。不会在打开、保存或编译时静默改写采样模式。随产品提供的运行样例使用当前支持的周期采样；未实现模式在测试报告中单独列出。

每条 `points[]` 必须有 `deviceId/pointId`；`deadband>=0`，`enabled` 是 boolean。当前验证器对所有组整体检查 `deviceId::pointId` 唯一，**同一点不能分配到两个组**。更改点位 ID 时同步更新这里的引用；不要用点位显示名称代替 ID。

`deadband` 是变化采样概念，不是模拟量比例或报警阈值；在当前周期链路中不用于屏蔽相同值的周期记录。用户需要尚未实现的模式时，应明确缺口，不生成看似启用但不能执行的配置。

保存目录使用项目适用的相对路径，不插入开发电脑绝对路径。源工程只声明记录方式；历史数据库是在运行时逐步产生的，生成空数据库文件不能证明采集有效。

编译后对应 `history_task`、`history_task_point` 表；后续原生验证应检查任务解析、点位能读取、到周期确有写记录、历史显示能查到。离线生成只需这些配置和实际点位引用。

## 打开原生历史窗口

页面的历史查询按钮使用 `window.open`，参数为 `{"targetKind":"system","target":"system.history.collected_data","openMode":"modal","waitForClose":false}`。独立查询按钮不需要等待窗口返回结果，窗口打开后点击调用即可完成。在窗口中选择采样点和起止时间，按「查询」，同一批结果可切换「趋势」和「数据表」。趋势绘制当前结果页。重新筛选时，若当前点仍匹配，可继续查看已有结果。换点或无匹配时先清除旧结果，选择有效点后再查询。

当前实现复用现有日库 `dc_db_YYYYMMDD.db` 的 `dc_data(var_id,var_name,pick_time,value)`，直接读取有效 LOCAL 地址；失败读数不保存，不启用 PLC 采集或网络上报。history 任务使用独立元数据，不能把点位的 reporting/cycle_report_type 打开来冒充历史任务。禁用组或组内点不参加这条采样链路；其它独立的点位上报/存储设置应分别说明。

明确设置的站点 `data_save_directory/data_retention_days` 优先（即使显式值等于默认值），未明确设置时使用启用任务的唯一目录和保留天数。没有站点覆盖且多个任务值冲突时，配置检查会报告冲突。正式运行的相对目录按运行器应用目录解析。AI 隔离仿真的历史库位于当次运行目录的 `data/history`，`fresh` 从空的历史目录开始，`resume` 使用原运行的历史库并核对检查点。仿真无需修改工程的存储目录设置。存储、原生历史点位列表和查询使用同一解析结果。

自动保留按运行端的本地日历日期清理。保留期为 2 天时，日期早于「今天减 2 天」的日库会清理，恰好位于边界的日库继续保留。日库正在查询或主库暂时无法移除时，运行端保留该日的 SQLite 文件及 WAL、SHM，随后自动重试。此流程与显式的历史清理操作分别验证。

验收须包含周期到达后的真实数据库行、原生查询结果及禁用后不采样；只打开历史窗口或生成空日库均不算通过。不要由评估器插入标准答案或伪造采样时间和值。

任务和点位均有效但没有行时，先查存储服务错误与实际目标磁盘空间。现有 `data_min_free_disk_percent` 默认为 5%，另有最低剩余字节保护；磁盘还有几十 GB 也可能低于比例门槛而拒绝写入。保留用户的保护设置，不能靠降低门槛、打开网络上报或直接插 SQL 伪造成功。释放空间后只复测受阻的采样/查询链路。

「导出 CSV」按当前点位和起止时间读取匹配记录，包含结束时间显示的整秒。CSV 使用带 BOM 的 UTF-8 编码，包含时间、点位、段、地址、值和变量 ID。当前查询页和完整 CSV 的行数可以不同。验证时按点位 ID、采样时间和值与日库核对。取消写入或日库读取失败时保留已有目标文件。

源码依据：`src/document/SourceProjectDataDocument.cpp::validate` 对历史组的验证；`SourceProjectDataCompiler.cpp::compileHistory`；运行端 `../tn_ai_app/src/service/collected_data_history_service.cpp`、`src/runtime/runtime_collected_history_dialog.cpp`。
