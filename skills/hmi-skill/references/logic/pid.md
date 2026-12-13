# PID 回路

回路保存在 `.tnp.pidLoops` 数组，不是页面控件私有参数。字段与验证取 `src/document/PidLoopConfig.cpp`。

```json
{
  "id":"pid_temperature","name":"温度回路","enabled":false,"description":"温度控制",
  "algorithm":"position","cycleMs":500,"direction":"direct","startupMode":"auto",
  "pv":{"deviceId":"PLC1","segment":"4x","address":"0","type":"FLOAT","length":1},
  "sp":{"source":"constant","value":60,"address":{}},
  "out":{"deviceId":"PLC1","segment":"4x","address":"10","type":"FLOAT","length":1},
  "mode":{"enabled":false,"address":{}},
  "manualOutput":{"enabled":false,"address":{}},
  "statusOutput":{"enabled":false,"address":{}},
  "kp":1,"ti":0,"td":0,"derivativeFilter":0,"deadband":0,
  "spMin":0,"spMax":100,"outMin":0,"outMax":100,
  "pvTimeoutMs":1500,"failurePolicy":"hold"
}
```

示例地址和整定参数只用于结构说明，需要替换为现场范围和工程需求；默认关闭。即使关闭回路，源验证仍要求有效 PV/OUT 地址，不能用空对象暂代。

| 字段 | 合法取值/约束 |
|---|---|
| `id/name` | 全体回路中分别不区分大小写唯一，非空 |
| `algorithm` | `position` / `incremental` |
| `direction` | `direct` / `reverse` |
| `startupMode` | `auto` / `manual` |
| `cycleMs` | 100–60000 ms |
| `pvTimeoutMs` | 100–600000 ms |
| `failurePolicy` | `hold` / `manual` / `safe` |
| `sp.source` | `constant` 或 `device`，后者需 `sp.address` |
| `kp/ti/td/derivativeFilter/deadband` | 非负；时间参数按运行算法秒单位 |
| `spMin/spMax`、`outMin/outMax` | 严格下限小于上限 |

地址使用 `deviceId/segment/address/type/length`，可带 `bitStart`。`mode/manualOutput/statusOutput` 在 enabled 时需完整嵌套 address。
用 `project.set` 修改一条已保存回路时，先查询 `pidLoops`，按实际 `id` 找到零基下标 `i`。PV 和 OUT 直接存地址对象。
仅改 OUT 的存储地址使用 `path:[i,"out","address"]` 和字符串值，改类型使用 `path:[i,"out","type"]`。
状态输出的地址对象在 `statusOutput.address` 内，修改其中的地址字符串使用 `path:[i,"statusOutput","address","address"]`。
同一批可提交多条精确路径，只改所需字段。
启用回路的 OUT 和 STATUS 都占用写目标。同一设备同一存储区的相同目标，即使数据类型不同也会冲突。
本地 HMI 和 Modbus 还会检查实际寄存器跨度。本地 `LW_BIT`、`RW_BIT` 与对应整字使用同一存储区，相交的字和位不能同时占用。
禁用回路暂不占用写目标。若预检报冲突，保留已有回路，核对报错中的两个写入方，再按用户指定地址调整或禁用其中一条。生成时也应检查其他控制逻辑是否写同一执行器。

直接编辑 `project.tnp` 后，在技能目录执行 `python scripts/hmi.py check <工程目录>`。即使回路禁用，仍须填写有效的 `pv` 和 `out` 地址。离线检查会指出启用回路之间或同一回路内 `out` 与 `statusOutput.address` 的写入重叠。例如本地 `LW22` 的 `FLOAT` 还占用 `LW23`，会与 `LW_BIT` 的 `23.5` 冲突。检查不启动回路，也不能证明现场参数已调试。

## 手自动、方向与本地闭环

`mode.enabled:true` 时，模式地址读0为手动、非0为自动；没有启用模式地址才采用`startupMode`。
可调手动输出还需`manualOutput.enabled:true`及其输入地址：服务读取该值并按`outMin/outMax`限幅后写`out`。
状态输出启用时写0禁用、1自动、2手动、3故障。Lua可写SP/模式/手动设定并读回结果，不另算一套PID或直接改OUT冒充原生输出。
故障策略 `hold` 保持输出，`safe` 写 `outMin`。`manual` 在自动输入故障时沿用有效的手动设定并限幅；未启用手动幅值或无法读取时保持输出。
自动输入故障持续时，手动接管输出仍保留状态 3 和原故障诊断；输入恢复后按实际输出无扰切回自动。

当前原生误差定义为`direct: PV-SP`、`reverse: SP-PV`。根据“输出增大使PV升高还是降低”选择方向，不仅按英文名称猜测。
`sp.source:"device"`需完整`sp.address`，界面设定须写同一实际地址；已有频率/开度读值不自动等于可写执行器命令点。

回路初次进入自动或由手动切到自动时，以切换前的实际 OUT 做无扰切换。位置式纯比例回路可用输入阶跃验证。例如反作用、Kp=1、Ti=Td=0、SP=60，以 PV=25、OUT=0 启动，自动状态下先读到 OUT=0。保持参数和 SP，把 PV 降到 15 后应读到 OUT=10，恢复 PV=25 则应读到 OUT=0。核对实际状态和绑定值。

操作仿真输入后，按 `cycleMs` 和画面绑定刷新周期给 `hmi_runtime_verify` 的独立 `check` 步骤设置 `waitMs`，轮询只读 OUT、状态和设定值的独立反馈控件，并检查点位质量。
`hmi_runtime_status.state.pidLoops` 的 `pv/sp` 是最近一次成功自动计算使用的输入，进入手动前若没有自动计算会显示初始 0。手动、停用与故障期间核对实时输入时，读独立绑定的 PV/SP 显示控件。

LOCAL演示也需被控对象真实读取PID OUT后更新PV，PV/SP同值的static配置不能证明闭环。
PID服务属项目级，根页面replace不卸载它；但该页Lua周期器会随host关闭。跨导航继续的演示对象应由持久父页等真实机制唯一推进，
子页只刷新或发命令，见[页面容器](../pages/property-page-containers.md)。不能用返回页面时补算进度或复制多个推进器假装连续运行。

外部 PV 使用采集端最后一次成功样本的单调时间判断新鲜度。成功采样的值即使相同也会更新此时间，重复使用缓存值不会续期。
超出`pvTimeoutMs`报`pv_timeout`，没有可用样本时可报`pv_unavailable`。本地 HMI 使用当前内存读取时间。
测试时分别核对稳定采样与停止采样后的 PV、OUT、状态和诊断。

运行端有输出限幅、积分和微分处理；不能根据字段存在就承诺整定稳定。离线可完整生成/编辑回路，但最后应在仿真或实际设备验证方向、量程、故障输出和采样周期，再启用实际控制。

源码依据：`src/document/PidLoopConfig.cpp::defaultLoop/validate`；`SourceProjectDataCompiler.cpp::compilePidLoops` 写入 `pid_loop`；运行端 `../tn_ai_app/src/service/pid_runtime_service.cpp::positionPidStep/incrementalPidStep/processLoops`。
