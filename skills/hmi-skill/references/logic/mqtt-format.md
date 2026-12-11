# MQTT 载荷映射与批量

`.tnp.settings.site.mqtt_report_format_json` 存储下列对象的紧凑 JSON **字符串**，不是直接对象。先组对象再 JSON 编码一次作为 site 字符串值；保存整个 tnp 时由外层 JSON 转义。

```json
{
  "version":1,"mode":"batch_device","topicTemplate":"tn/report",
  "maxBatchSize":100,"maxWaitMs":500,
  "fields":[
    {"enabled":true,"name":"ts","source":"timestamp","type":"integer","format":"epoch_ms","nullPolicy":"omit"},
    {"enabled":true,"name":"deviceId","source":"device_id","type":"string","format":"raw","nullPolicy":"omit"},
    {"enabled":true,"name":"tag","source":"point_id","type":"string","format":"raw","nullPolicy":"omit"},
    {"enabled":true,"name":"value","source":"value","type":"auto","format":"raw","nullPolicy":"null"}
  ]
}
```

模式 `single/batch_device/batch_all` 分别单点、按设备批量、全部点批量；`maxBatchSize` 范围 1–10000，`maxWaitMs` 范围 10–60000。`fields[].name` 是载荷字段名，不能重复/空；`source` 取 `timestamp/device_id/point_id/point_name/segment/address/value/quality`。`type` 为 `auto/string/integer/number/boolean`；`format` 为 `raw/epoch_ms/epoch_s/iso8601`；`nullPolicy` 为 `omit/null/empty`。

单点载荷是 JSON 对象，批量载荷是 JSON 数组。`batch_device` 按实际主题和设备 ID 分组。自定义格式中的 `topicTemplate` 决定发送主题，站点的 `mqtt_report_topic` 仍需填写，作为连接配置及默认主题。字段名和字段值按 UTF-8 发送。

`topicTemplate` 可以使用 `{{site.id}}`、`{{device.id}}`、`{{point.id}}`。同时上报本地 HMI 和设备点位时，可用 `{{device.id}}` 让接收端按主机和设备分流。普通 MQTT 的验收包括正常运行模式。分别核对期望主题上的数据与独立心跳，按实际记录确认各点的值、字段类型和发送次数。

离线验收可用回环 broker，分别核对实际主题、QoS、字段类型及原始值。QoS 1 收到 `PUBACK` 后才推进已发送进度，确认丢失后接收端可能再次收到同一条记录。变化上报可依次改变同一点位并保持最后一个值，验证只发送实际变化。

时间格式应配时间 source；`auto` 保持源类型；`null` 与空字符串不是同一业务值。格式预置 ID `tn/simple/timestamped/thingsboard/aws_shadow/custom` 只是生成字段集合的编辑器入口，持久对象并不保存 presetId。不要按预置名称推断平台的完整专用数据协议，实际对象字段以本文件结构和客户接收格式为准。

源码依据：`src/workspace/MqttReportFormatDialog.cpp::fieldDefinition/presetFields/fieldAt/configurationObject`。包内快照 `catalogs/source-contracts/designer/src/workspace/MqttReportFormatDialog.cpp.txt` 保留主题模板校验与格式细节。
