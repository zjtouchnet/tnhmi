# 报警与工程事件

## 在现场画面标出异常设备

现场屏就地提示用 [fieldalarm 页面](../../assets/examples/control-pages/pages/fieldalarm.tui)、[配套 Lua](../../assets/examples/control-pages/pages/fieldalarm.lua) 和 [事件规则片段](../../assets/examples/control-pages/fieldalarm.events.json)。原生事件列表仍用 alarms。先核对目标运行端支持现场报警条。

1. 一页只放一个 `event_view`。通用设置勾选现场报警条，文件为 `props.eventViewScene=true`。示例宽 1280 高 66。按未确认优先、同状态高级别优先显示活动记录，同优先级轮播。中心按钮数字按活动记录计，含已确认而未恢复的记录。仍需确认时保留 `eventViewConfirmBeforeAcknowledge=true`。原有工程全局通知策略保持不变，示例为避免重复横幅关闭了全局展示。
2. 设备的「其他 → 现场报警关联」填子类型 ID，例如 `props.alarmLinkCodes="P01_TRIP,P01_OVERHEAT"`。同一子类型对应多台设备时写 `子类型ID@对象ID`，对象 ID 从运行记录核对。没有唯一对应关系时先分配不同子类型。可选 `alarmLinkSide` 为 top/right/bottom/left，留空自动避让。多种故障宜省略 `alarmLinkText` 让事件名随记录变化。预留标签空间，放不下时保留轮廓。
3. 按目标工程分配事件、子类型、编号、点位和存储配置。片段供合并参考，禁止整体覆盖既有 events。示例设备 0 的 1002/LW2 为跳闸，1003/LW4 为通信无效反馈，1009/LW16 为液位。后缀 `_COMM_LOSS` 用于自定义失联事件。失联读数由页面脚本置为未知，不能显示旧数或零。低液位限值 20% 仅为示例，同时核对标线、联锁、事件比较值。
4. 只在独立本地点演练。移植时移除 inject、recover 与样本写入，启动只发授权请求，管路动画看反馈。消音不改记录，确认只处理当前一条，过载必须保持红色直至解除。未确认先恢复时当页灰标短暂保留约 8 秒，历史取自事件库。联锁由控制系统执行，界面禁用仅辅助提示。

## 配置工程事件

存储在 `.tnp.events`，结构为 `schemaVersion:1`、`customEventTypes:[]`、`customSubEventTypes:[]`、`events:[]`、`settings:{}`。不要把它写到控件的 Interaction V2。

文件模式直接编辑工程入口，修改已有规则时按 `eventId` 找到原记录，保留无关属性。点位源要同时核实设备、点位 ID 和[原生读写方向](../devices/device-point-binding-workflow.md#先分清反馈与命令)。按实际测量值的单位填写比较阈值，`monitorDelayMs` 采用毫秒。可用随包的 `python scripts/hmi.py check <工程目录>` 校验规则、点位和通知地址。此检查不会连接设备、写通知或确认真实告警。

下面是一个自定义高温报警的完整 events 对象示例；`deviceId="0"/pointId="1001"` 必须对应现有设备点位：

以实际工程的点位列表为准：当前随包 starter 已有设备 `"0"` 和
示例点 `"1001"`（业务名 `local_value`，LW0）。不得覆盖这个已有点来满足新增任务；
新增点使用项目分配器下一个可用 ID。下面的引用仅在该工程实际存在对应点时成立。
`"1001"` 不是所有工程的保留或固定点位 ID；其它工程必须取其实际 ID。
业务名称（例如 `local_value`）位于点位的 `name` 字段中，不能替代数值 `pointId`。

```json
{
  "schemaVersion":1,
  "customEventTypes":[{"eventTypeId":"process","runtimeId":16,"nameCn":"工艺报警","nameEn":"Process Alarm"}],
  "customSubEventTypes":[{"subEventTypeId":"temperature_high","eventTypeId":"process","nameCn":"温度高","nameEn":"High Temperature","severity":3}],
  "events":[{
    "eventId":"alarm_temperature_high","eventNo":1,"name":"温度过高",
    "eventTypeId":"process","subEventTypeId":"temperature_high","enabled":true,
    "sortOrder":0,"level":3,"monitorDelayMs":1000,
    "source":{"sourceKind":"point","deviceId":"0","pointId":"1001"},
    "trigger":{"operator":">=","valueMode":"fixed","value":80},
    "notification":{"enabled":false},
    "message":"温度达到高限","sound":{"enabled":false,"soundId":"","repeat":false},
    "statistics":{"count":true,"duration":true}
  }],
  "settings":{
    "history":{"enabled":true,"saveHmi":true,"saveUsb1":false,"saveUsb2":false,"retentionEnabled":true,"retentionDays":7,"databasePath":"data/event_log.db"},
    "presentation":{"alarmPresentationEnabled":true,"alarmPresentationStyle":"bottom_banner","alarmBacklight":false,"alarmPresentationCategoryMode":false,"alarmPresentationCategories":[],"defaultLevel":2}
  }
}
```

类型约束：自定义 `runtimeId` 在 16–50 且唯一；`eventTypeId/subEventTypeId/eventId` 必须稳定并正确关联。子类型严重性 `severity` 为 0–5。不要用猜测的内置编号；自定义业务分类可像示例明确声明。

源有两种：

- `point`：`deviceId/pointId`；编译器解析点位得到段、地址、类型、长度和位偏移。
- `directAddress`：`deviceId/segment/address/dataType/length`，可带 `bitStart`。例如 `{"sourceKind":"directAddress","deviceId":"1001","segment":"4x","address":"0","dataType":"UINT16","length":1,"bitStart":-1}`；前提是实际存在设备 `1001` 且支持该段、地址和类型，不能凭示例新增目标或证明通信。

注意此处字段叫 `dataType`，不同于交互 deviceAddress 的 `type`。固定数值比较用 `trigger.valueMode:"fixed"` 和 `value`。动态阈值用 `trigger.valueMode:"dynamic_address"`，在 `trigger.source` 填 `sourceKind:"directAddress"` 和完整的 `deviceId/segment/address/dataType/length/bitStart`。不要把点号或 Lua 表达式直接写进数值阈值。验证时应保持测量值不变，改变独立的阈值，确认比较结果随之改变。

`notification.enabled:true` 表示向设备写通知，必须给完整 `deviceId/segment/address/dataType/length`，并使用实际点位的位偏移。`writeMode:"fixed"` 写入 1，`"eventValue"` 写入触发时的测量值，`"triggerValue"` 写入比较阈值。`resetEnabled:true` 在已经触发的报警恢复时写 0，关闭时保留原通知值。短于监控延时且未触发的条件不应改动通知点。声音 `soundId` 应引用实际资源。

验收通知时独立绑定 LCD 或状态控件到通知目标，测试触发、恢复、再次触发及延时内撤销。需要用普通按钮写入测试值时，使用 [按钮的常量写入动作](../pages/property-buttons-state.md#普通按钮的图文和交互外观)，并另外读取测量点确认实际写值。

`statistics.count` 和 `statistics.duration` 独立生效。次数按每条规则达到监控条件和延时后的实际触发累计。时长从触发起计，到实际恢复或正常停止监测为止，以毫秒累计。持续的高值、确认报警和未达到延时的短脉冲不会增加次数。事件中心的选中记录详情会显示已启用的“发生次数”和“总时长”。如果多条规则共享同一个事件类型及源地址，详情按规则名称分别列出统计。

统计随运行端事件数据库按源工程 ID 和规则 `eventId` 保存（保留原 ID 才能接续）。正常停止监测会保存已观测时长。继续使用同一数据库时，仍未恢复的报警延续原次数，重新开始计算运行时长。停机空档不计入时长。验收时用 `hmi_run_project` 的 `stateMode:"fresh"` 建立干净数据，触发、恢复各两次，在原生事件中心的历史详情核对按开关显示的字段，再用 `hmi_resume_project` 核对原累计仍在。需要证明时长增长时，应实际维持一段高值再恢复，读取真实时长，不用固定标签模拟统计。

报警历史 `events.settings.history` 与趋势采集 `history.groups` 是不同数据源。报警条幅/事件中心显示配置不会自动创建测量历史。

## 确认与状态读取

Lua 确认全部报警使用 `ui:executeAction("action.alarm.acknowledge_all")`，省略无用参数，返回实际布尔结果；完整调用语义、空表兼容及验证方式见 [Lua 宿主 API](lua-host-api.md#确认全部报警)。不要为了确认而直接写系统变量、事件数据库或调用事件上报接口。

正常绑定可以读取目录 `catalogs/config/system_register_catalog.json` 中的以下值：

| 系统变量 ID | 类型 | 含义 |
|---|---|---|
| `system.alarm.active_count` | `int32` | 当前活动报警数量 |
| `system.alarm.unack_count` | `int32` | 当前未确认报警数量 |
| `system.alarm.last_event.state` | `int32` | 最近事件的确认状态：已确认 `1`、未确认 `0`、无事件 `-1` |

在设计器连接模式，LCD 读取活动数的 `binding.set` 读绑定使用 `{"enabled":true,"deviceId":"0","segment":"LSYSVAR","address":"system.alarm.active_count","type":"INT32","length":1}`。未确认数换用对应 `address`。这两项用完整系统变量 ID，省略位偏移。

确认状态不是活动/恢复状态：报警确认后仍可能处于活动状态；不能用 `last_event.state` 替代活动数量。读取实际绑定结果，不用标签常量或脚本预填状态来假装验证。

可见的 `event_view` 显示仍活动且未确认的记录。用 `hmi_runtime_status` 读取控件的 `rowCount` 和有限的 `cells`。在 `hmi_runtime_verify` 的 `expect.widgets` 中使用 `{"widgetId":"event_view1","rowCount":1}`，将 ID 换成实际控件 ID。确认后该报警移出待确认列表，活动数要等故障恢复才减少。单条报警的活动数、未确认数、待确认行数依次为 1/1/1、1/0/0、0/0/0。历史记录独立核对发生与确认信息以及恢复后的活动标记。

验收事件视图自带的确认时，从 `eventView.records` 读取运行记录 `recordId`，用 `event-view-select` 点选，读回 `selectedRecordId`，再用 `event-view-acknowledge` 和同一个 ID。配置二次确认时显式指定 `decision:"cancel"` 或 `decision:"confirm"`，分别验证记录保留和从待确认列表消失。不带确认弹窗的控件仅接受 `confirm`。单行视图可以通过 `event-view-next`、`event-view-previous` 点击自带箭头。检查列表顺序用 `expect.widgets[].eventView.recordIds`，仅在 `recordsTruncated:false` 时可断言全部显示记录。

事件视图的命令栏开启时，使用 `event-center-open` 点击自带的“打开事件中心”。后续操作继续使用同一个页面和事件视图 CID。通过 `event-center-current` 和 `event-center-history` 切换标签，从 `eventCenter.categories` 取实际 `categoryId` 传给 `event-center-category`。需要按名称检查记录时，从 `eventCenter.records` 取 `recordId` 传给 `event-center-select`，读回实际详情。当前标签允许用 `event-center-acknowledge` 确认唯一选中的同一条记录。历史标签可以区分已确认记录和已恢复但未确认的记录。显式刷新使用 `event-center-refresh`，关闭使用 `event-center-close`。`hmi_runtime_view` 传 `eventCenterWidgetId` 截取真实事件中心窗口。多步验收用 `hmi_runtime_verify` 和 `capture:false`，通过 `expect.widgets[].eventCenter` 对账。

事件中心关闭后的断言只写 `eventCenter:{open:false}`。若要核对页面上报警列表的行数，在同一控件断言里使用独立的 `rowCount`。

历史标签确认按钮的状态用 `acknowledgeAvailable:false`，详情文本用实际可见的短语断言 `detailsIncludes`。同时核对这两项时，先写布尔字段，再写文本字段。

批量确认使用 `event-center-acknowledge-visible`，仅处理当前标签及当前分类下完整显示的记录。按 `eventCenter.records` 的顺序传入全部 `recordIds`，并传入真实生效的 `ignoreMinutes`。列表有截断、记录变化、分类变化或忽略时长与界面不一致时，重新读状态确认范围。关闭忽略时，确认的 `ignoreMinutes` 用 0。

忽略选项由 `event-center-ignore-enable` 接收 `ignoreEnabled`，时长由 `event-center-ignore-duration` 接收 `ignoreOptionsMinutes` 中的一个实际值。两项都在当前标签操作。单条确认开启忽略时也应传入已读回的 `ignoreMinutes`。确认后可在历史记录读到 `ignoredUntilMs`。用同一子事件类型和同一对象的恢复、再触发对照忽略窗口。未确认的其他类型或对象独立呈现。历史标签的忽略设置和确认按钮均不可操作。

在 Windows 本地交互仿真中，`systemAlarmMenuAvailable:true` 表示运行端系统栏可操作。通过 `hmi_tool_scope {"mode":"runtime"}` 载入交互工具，再使用 `hmi_runtime_system_alarm` 和实际 `runId` 执行 `action:"open"`，会点击系统菜单里的“报警”。之后可执行 `current`、`history` 和 `close`。回执的 `state.systemEventCenter` 是这个系统窗口的实际状态，`expect` 直接写窗口断言。通过 `hmi_runtime_view` 的 `systemEventCenter:true` 拍摄这个窗口。

无框主页 `sys_runtime_home_mode:"empty"` 隐藏系统栏。验收系统菜单时，先核对工程配置和运行时的菜单状态。历史为空时只断言 `rowCount:0` 或 `recordIds:[]`，不用上一标签的详情文本或已选记录作比较。

机器自定义停机锁存位也不是全部原生活动事件数量。状态控件绑定这种位时，显示名和on/off文字应明确为“停机报警锁存/未锁存”等对应含义；不能用一个尚未置位的停机位显示“无活动报警”。若要求活动数量/确认状态，用上述真实系统变量。

验证触发前先读取该事件实际 `monitorDelayMs`，让条件持续到延时及检测周期都满足；仅短暂置位不能证明延时事件未实现。恢复、确认和消除机器锁存分别对照原生事件与实际地址状态，不为缩短测试而改业务延时。

LOCAL 的 REAL32/UINT32 等多字源，事件地址仍是完整值的起始地址；动态阈值同样使用其真实类型与起始地址。不能因为只有高字变化就把事件改绑到高字、改成BOOL或复制阈值到脚本。原生链路须在完整写入后按事件自身配置类型读值，并识别重叠单字/位写入；若工程正确但没有事件，先区分通知、类型求值、延时和存储问题，不改正确配置来遮蔽运行器缺陷。

运行端的 `runtime_event` 是按 `(sub_event_type_id,object_id)` 合并的状态表；同一来源再次触发会更新既有行，不保证每次追加一行。验证触发/恢复用实际系统状态、通知或分步读回，并对账最终状态；不能用“两次触发必须两行”误判，也不能以该状态表冒充每次发生的完整历史明细。

源码依据：`src/document/SourceEventDocument.cpp::validate`，`SourceEventCompiler.cpp::compile`（逐字段编译到 `bs_event` 和站点配置）；运行端 `../tn_ai_app/src/runtime/runtime_alarm_presentation.cpp`，`src/database/project_db.cpp`。完整字段另查包内 `catalogs/project-schemas/tnp-events.schema.json`，源码新增字段优先于较旧 schema 的遗漏。
