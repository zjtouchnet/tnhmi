# 地址仿真与采集监控

## 设计器工具配置量程

设计器内新增本地 PLC 标量仿真点，在一次 `hmi_local_plc_apply` 的 `points` 中传齐地址、类型和各自的 `simulationRange`。原生本地点 `device.point.create` 也接受同一量程字段。外部设备先保存点位，再按回执中的真实 `deviceId` 和 `pointId` 配置。多条量程可放在同一个 `hmi_change_apply.changes` 中。

```json
{"kind":"simulation.range.configure","pointId":"37","simulationRange":{"min":"0","max":"2500","defaultValue":"600"}}
```

```json
{"kind":"simulation.range.configure","deviceId":"1001","pointId":"1002","simulationRange":{"min":"0","max":"3000","defaultValue":"0"}}
```

两个例子的 ID 均来自保存回执 `tempRefMap` 或点表。宿主按已保存标量取段、协议偏移、类型、位偏移和长度。仿真配置只写 `simulation.json`，原设备点位和页面绑定沿用。三个量程值传十进制字符串，默认值必须在范围内。BOOL 和单个位只接受 0/1，整数受真实位宽和符号限制，模拟器的整数上界为有符号 64 位最大值。浮点可传 `floatSize`（0–6，默认 3）。新记录为 `static`，已有记录保留更新模式和周期。

例如用 UINT16 保存溶解氧的百分之一 mg/L 时，正常值 6.00 对应 `600`，演示最大值 25.00 对应 `2500`。模拟超限和恢复用到的数值都应落在量程内。布尔告警状态可用 0–1。组合高低字的寄存器负责存储原始字，按字的完整取值范围配置，组合后的工程值由 Lua 校验。通过一次提交回执确认保存，再在运行端检查实际的正常、超限和恢复读回。

## 独立仿真文件

当前工程在 manifest 同目录保存 `simulation.json`，不是放在单个设备的 fields，也不是在页面里放假实时值。存在该文件时，源加载器使用它覆盖旧项目内 collectInfoSimulations；新工程使用独立文件。

```json
{
  "schemaVersion": 1,
  "simulations": [
    {
      "deviceId": "0",
      "segment": "LW",
      "address": "0",
      "dataType": "UINT16",
      "length": 1,
      "bitStart": -1,
      "simType": "integer",
      "defaultValue": "25",
      "min": "0",
      "max": "100",
      "floatSize": 0,
      "charSize": 0,
      "freq": 1000,
      "mode": "static"
    }
  ]
}
```

地址标识与对应绑定保持一致。`deviceId`, `segment`, `address`, `dataType`, `simType`, `defaultValue`, `min`, `max`, `mode` 是字符串；`length`, `bitStart`, `floatSize`, `charSize`, `freq` 是数字。defaultValue/min/max 即使是数字文本也应保存字符串，编译器调用 toString，直接写 JSON number 可能丢值。

模拟外部整数寄存器时，可配置一条完整字记录，使用 `bitStart:-1`、`length:1` 和寄存器的整数类型。运行端从该值分解同设备、段、地址和类型的已绑定位域。单独配置了仿真值的位域继续使用自己的值。对共享整字的可写位域进行操作时，运行端只更新目标位，随后刷新整字及其余位域。仿真范围需覆盖预期的完整字，合并结果越界时保留原值。

freq 是更新间隔毫秒，不是赫兹；UI 范围 1…86400000，运行器用作 intervalMs。floatSize 0…16；字符串 charSize 1…4096，defaultValue 长度不能超过 charSize。数值 min 不得大于 max，默认值须处于指定范围；BOOL 默认只能为 "0"/"1"。

## 仿真写入也受范围约束

DSH的`--simulation`运行中，未显式配置仿真的已采集数值点会补成默认`static`记录，范围通常为
0..100（BOOL为0..1，浮点还有默认精度）。空`simulations:[]`不等于关闭这条自动补齐路径。
`static`只是停止自动生成变化，**不是取消写入钳制**：`writeSimulationValue`与地址写入分支仍调用
`coerceSimulationValue`按min/max和精度处理，然后发布。`ui:write`返回true不保证读回等于请求值。

需要写订单低字、累计量或大于100的工艺值时，先给相关真实点显式配置正确的仿真范围/精度，
不要降低需求数值、改成BOOL、关闭采样或改运行器默认值凑通过。原始UINT16字可按真实存储用途
用字符串`min:"0",max:"65535"`；业务数量范围仍在表单/逻辑独立校验。REAL32按实际工程量程
及所需`floatSize`配置，不机械套整数范围。先按设备/段/地址/长度匹配并保留其它记录，编译重跑
只验收受影响的写入/读回；已通过的纯表单拒绝分支不因这项范围修改而全量重测。

例如70000按低/高两个UINT16字存储时，低字4464若被0..100钳制，会读回65636；订单与批号低字
也可能同变100。这种明确的分界先检查仿真范围及coerce路径，不凭static模式排除它，也不先归因
于数值转换、图表、PLC通信或基础库。真正的原生UINT32点仍须按其完整类型/跨度另行验收。

## 类型和模式完整列表

simType 是 `integer`、`float` 或 `string`，与数据类型兼容。String 用 stringStatic；integer 使用 randomInteger；float 使用 randomFloat。数值模式公共集合：

| mode | 设计器显示含义 |
|---|---|
| static | 手动/固定值 |
| randomInteger / randomFloat | 随机整数 / 随机浮点 |
| jogPlus / jogMinus | 点动增 / 点动减 |
| cycleZeroToMax | 0 到上限循环 |
| cycleBidirectional | 下限到上限往返循环 |
| autoIncrease / autoDecrease | 自动增至上限 / 减至下限 |
| cycleCustom | 自定义范围循环 |
| periodicIncrease / periodicDecrease | 周期上升 / 周期下降 |
| loopJogPlus / loopJogMinus | 循环点动增 / 减 |
| stringStatic | 静态字符串，限 string |

不要生成 sine、triangle 等不存在的模式。数学波形需要按明确支持的脚本机制实现，而非伪造 mode。

## 仿真和真实采集边界

仿真配置证明的是地址数据可以由仿真提供，不证明目标 PLC 在线。保存 simulation.json 后仍需在设计器/运行器的对应仿真执行环境验收；不要自动启动真实设备或网络扫描。为外部设备示例保持禁用时，仿真与其真实启用状态要分别说明。

用 `stateMode:"fresh"` 检查本地保持区 `RW`、`RW_Bit` 的工程初值。验证保持性时，通过实际控件写入，再调用 `hmi_stop_project` 确认正常退出且 `dataCheckpoint.available` 为 `true`。用 `stateMode:"resume"` 恢复并读回原操作值。本次仿真的保持数据随检查点保存。文件缺失、哈希变化或检查点格式过旧时，报告恢复错误并保留现有数据。只有明确要按工程初值重新开始时才用 `fresh`。

本地 `BOOL` 点的运行时断言使用布尔 `true` 或 `false`。设置仿真初值和量程时仍使用字符串 `"0"`、`"1"`。

采集信息窗口显示缓存地址、实时值、错误状态和仿真标志；其“仅显示仿真”筛选、刷新动作、当前选中行是操作状态，不是当前 SourceDeviceStorage 支持的工程配置字段。不要往设备 JSON 发明 monitor/search/filter/status 为永久配置。

设备发现扫描范围、网卡、端口探测以及身份置信度是在线发现流程。最终添加设备后应保存 drivers-and-connections 所列连接/型号/属性；扫描是否成功不能由静态技能包证明。离线用户已经提供设备信息时可直接完成相同配置，不要求调用发现功能。

## 修改和移除

按 `deviceId`、`segment`、`address`、`bitStart`、`length` 查找仿真记录并更新，保留该记录的其他属性以及其他记录。`bitStart:-1` 表示整字或独立地址。同一寄存器的位域逐条按实际 `pointId` 配置。设计器「采集仿真」用位起点（Bit Start）区分各行，手工应用后继续按上述字段读回，然后启动全新仿真分别验证各位控件。单独移除仿真记录时，点位仍保留。

## 源码依据

- `src/document/SimulationConfigStorage.cpp`：filePath、serialize、load、save。
- `src/document/SourceProjectStorage.cpp`：独立 simulation.json 覆盖旧 collectInfoSimulations。
- `src/dc/CollectInfoToolWindow.cpp`：simulationJson、simulationRecord、numericModeOptions、validateSimulationRecord，完整字段和 UI 范围。
- `src/document/SourceProjectDataCompiler.cpp`：compileCollectInfoSimulations，字符串转换和 dc_dev_var_ui_sim 字段。
- `src/document/SourceProjectDataDocument.cpp`：旧 collectInfoSimulations 记录唯一性校验。
- `../tn_ai_app/src/service/virtual_plc_service.cpp`：仿真记录应用与 intervalMs=freq。
