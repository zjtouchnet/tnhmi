# 报警与工程事件

存储在 `.tnp.events`，结构为 `schemaVersion:1`、`customEventTypes:[]`、`customSubEventTypes:[]`、`events:[]`、`settings:{}`。不要把它写到控件的 Interaction V2。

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

注意此处字段叫 `dataType`，不同于交互 deviceAddress 的 `type`。`trigger` 可使用 `valueMode` 和 `source` 引用另一个比较地址，字段也为 `deviceId/segment/address/dataType/length/bitStart`；具体模式取事件 schema/既有模板，不能把 Lua 表达式填进数字比较值假装支持。

`notification.enabled:true` 表示向设备写通知，必须给完整 `deviceId/segment/address/dataType/length`，可带 `bitStart/writeMode/resetEnabled`。不能仅开启开关而缺地址。声音 `soundId` 应引用实际资源。`statistics.count/duration` 各自控制次数/持续时间统计。

报警历史 `events.settings.history` 与趋势采集 `history.groups` 是不同数据源。报警条幅/事件中心显示配置不会自动创建测量历史。

## 确认与状态读取

Lua 确认全部报警使用 `ui:executeAction("action.alarm.acknowledge_all")`，省略无用参数，返回实际布尔结果；完整调用语义、空表兼容及验证方式见 [Lua 宿主 API](lua-host-api.md#确认全部报警)。不要为了确认而直接写系统变量、事件数据库或调用事件上报接口。

正常绑定可以读取目录 `catalogs/config/system_register_catalog.json` 中的以下值：

| 系统变量 ID | 类型 | 含义 |
|---|---|---|
| `system.alarm.active_count` | `int32` | 当前活动报警数量 |
| `system.alarm.unack_count` | `int32` | 当前未确认报警数量 |
| `system.alarm.last_event.state` | `int32` | 最近事件的确认状态：已确认 `1`、未确认 `0`、无事件 `-1` |

确认状态不是活动/恢复状态：报警确认后仍可能处于活动状态；不能用 `last_event.state` 替代活动数量。读取实际绑定结果，不用标签常量或脚本预填状态来假装验证。

机器自定义停机锁存位也不是全部原生活动事件数量。状态控件绑定这种位时，显示名和on/off文字应明确为“停机报警锁存/未锁存”等对应含义；不能用一个尚未置位的停机位显示“无活动报警”。若要求活动数量/确认状态，用上述真实系统变量。

验证触发前先读取该事件实际 `monitorDelayMs`，让条件持续到延时及检测周期都满足；仅短暂置位不能证明延时事件未实现。恢复、确认和消除机器锁存分别对照原生事件与实际地址状态，不为缩短测试而改业务延时。

LOCAL 的 REAL32/UINT32 等多字源，事件地址仍是完整值的起始地址；动态阈值同样使用其真实类型与起始地址。不能因为只有高字变化就把事件改绑到高字、改成BOOL或复制阈值到脚本。原生链路须在完整写入后按事件自身配置类型读值，并识别重叠单字/位写入；若工程正确但没有事件，先区分通知、类型求值、延时和存储问题，不改正确配置来遮蔽运行器缺陷。

运行端的 `runtime_event` 是按 `(sub_event_type_id,object_id)` 合并的状态表；同一来源再次触发会更新既有行，不保证每次追加一行。验证触发/恢复用实际系统状态、通知或分步读回，并对账最终状态；不能用“两次触发必须两行”误判，也不能以该状态表冒充每次发生的完整历史明细。

源码依据：`src/document/SourceEventDocument.cpp::validate`，`SourceEventCompiler.cpp::compile`（逐字段编译到 `bs_event` 和站点配置）；运行端 `../tn_ai_app/src/runtime/runtime_alarm_presentation.cpp`，`src/database/project_db.cpp`。完整字段另查包内 `catalogs/project-schemas/tnp-events.schema.json`，源码新增字段优先于较旧 schema 的遗漏。
