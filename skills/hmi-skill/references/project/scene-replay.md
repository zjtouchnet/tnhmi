# 三维历史动作回放、输入快照与情景比较

快照只查本地文件。完整动作回放使用本机设计器的离线动作引擎，不启动设计界面，不连接采集服务，不写工程或设备。没有历史记录时只能核对输入和版本。

## 记录版本

在技能目录执行以下命令，使用真实工程文件、页面和控件 ID。

```text
python -B scripts/hmi.py scene-replay demo/project.tnp --page home --control scene3d1
```

记录采集时的 `sceneVersion` 和各输入的 `bindingVersion`。前者覆盖工程 ID、页面 ID、控件 ID 和已保存场景，后者覆盖输入 ID、输入定义及设备目录的 JSON 文件版本。设备配置变化会使绑定快照失效。不得用当前版本补填旧记录。

每份历史 JSON 对应一组版本，变更后另存。以下版本占位符和信号值仅演示格式。

```json
{
  "sceneVersion": "采集时的场景版本",
  "bindings": {"temp": "采集时的输入绑定版本"},
  "maxAgeMs": 5000,
  "events": [
    {"time": 1000, "input": "temp", "good": true, "value": 21, "source": "measured"},
    {"time": 3000, "input": "temp", "good": false}
  ]
}
```

时间统一为同一基准的非负整数毫秒。每条记录必须带布尔质量标志 `good`。有效值为数字或布尔值，来源按证据填 `measured` 实测、`estimated` 推算或 `simulated` 模拟。实测要求已配置带设备 ID 和地址的设备变量。来源标注由记录提供方负责，工具无法证实现场采集。断线时记录 `good:false`，不要填零。每份历史最多 10 万条、32 MiB。

## 从记录开头回放动作

用户需要还原运动、等待反馈、暂停或取消过程时选 `--timeline`。先按上面的命令分页收齐全部绑定版本。将录制开始时间写入顶层 startTime，省略时取最早事件。事件数组可包括以下三类记录。规则参数为数字或布尔值，关联反馈与控制共用 request。按时间排序，同毫秒保留原顺序。

```json
[
  {"time":1000,"rule":"pick","request":"R1","parameters":{}},
  {"time":1200,"input":"feedback","value":1,"source":"simulated","good":true,"request":"R1"},
  {"time":1300,"control":"pause","request":"R1"},
  {"time":1800,"control":"resume","request":"R1"},
  {"time":2400,"control":"cancel","request":"R1"}
]
```

```text
python -B scripts/hmi.py scene-replay demo/project.tnp --page home --control scene3d1 --history history.json --timeline --at 3000 --step-ms 50 --out replay.json
```

独立技能传 `--designer` 指定可信的本机设计器。out 选择工程外新文件。回放从录制起点的场景初始状态开始，按原时间喂入截至 at 的事件。无历史的前置状态无法恢复。maxAgeMs 过期会插入坏质量事件。不要根据最终点值猜测中间指令。报告包含相对时间 events、调度 trace、采样帧 frames 和最终状态 final。changes 为通道增量，null 表示移除。查看 rejected、discarded、timeout 等记录后再判断动作是否成功。调度器的最终命令表只保留最近一批，完整过程看 trace。

在三维动作面板点“回放记录…”打开 replay.json。场景变更后按版本重新核对，不能强行替换指纹。每段最长 24 小时，含过期事件最多 10 万条、最多 2 万个采样间隔，报告最大 48 MiB。超出限制时缩小时间范围或增加采样间隔。现场 PLC、Lua 脚本和物理过程不会在此执行。缺少记录的时段不能认定已验证。

## 查询和比较

```text
python -B scripts/hmi.py scene-replay demo/project.tnp --page home --control scene3d1 --history history.json --at 2000 --assume scenario.json
```

省略 `--assume` 只看基线。假设文件如 `{"temp":18}` 只能使用用户指定的输入和数值。示例基线为 21，假设为 18，`scenario.delta` 为 -3。布尔量或基线未知时差值为空。假设值标为模拟，不修改原记录，不推断设备响应。

每个输入选取指定时刻及之前最近的一条记录，同毫秒以文件中最后一条为准。可选的 `maxAgeMs` 限制保持时间，未提供时保持到下条记录。未采集、质量异常、过期、实测未绑定或版本不符均留空。场景或绑定版本不符时也不套用假设。按 `nextOffset` 传 `--offset` 分页，`--limit` 默认 20、最多 64。

## 与草稿对照

`simulate` 和 `scenarioSimulate` 是供 [hmi_scene3d](scene3d-draft.md) 核对的请求片段。所有事件在相对时间 0 同时设置输入，空值带 `good:false`。片段只覆盖本页，`partial=true` 时先按相同版本收齐各页，合并后不得超过 512 条事件。场景版本不符时不生成片段。

用户需要草稿仿真时先 `inspect` 同一场景，核对输入、绑定、草稿状态，再补入当前草稿 `revision`。禁止把文件版本当作草稿版本。分别核对基线与假设的宿主输出。快照不重建先前的动作进度、队列或物理过程，不能据此报告历史画面或现场运行已验证。
