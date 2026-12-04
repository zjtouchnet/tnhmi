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

地址使用 `deviceId/segment/address/type/length`，可带 `bitStart`。`mode/manualOutput/statusOutput` 在 enabled 时需完整嵌套 address。当前验证器检查所有启用回路的 OUT 和 STATUS 写地址冲突；生成时也应检查与其他控制逻辑写同一执行器的冲突。

## 手自动、方向与本地闭环

`mode.enabled:true` 时，模式地址读0为手动、非0为自动；没有启用模式地址才采用`startupMode`。
可调手动输出还需`manualOutput.enabled:true`及其输入地址：服务读取该值并按`outMin/outMax`限幅后写`out`。
状态输出启用时写0禁用、1自动、2手动、3故障。Lua可写SP/模式/手动设定并读回结果，不另算一套PID或直接改OUT冒充原生输出。

当前原生误差定义为`direct: PV-SP`、`reverse: SP-PV`。根据“输出增大使PV升高还是降低”选择方向，不仅按英文名称猜测。
`sp.source:"device"`需完整`sp.address`，界面设定须写同一实际地址；已有频率/开度读值不自动等于可写执行器命令点。

LOCAL演示也需被控对象真实读取PID OUT后更新PV，PV/SP同值的static配置不能证明闭环。
PID服务属项目级，根页面replace不卸载它；但该页Lua周期器会随host关闭。跨导航继续的演示对象应由持久父页等真实机制唯一推进，
子页只刷新或发命令，见[页面容器](../pages/property-page-containers.md)。不能用返回页面时补算进度或复制多个推进器假装连续运行。

PV新鲜时间戳来自`runtimeAddressValueChanged`，超出`pvTimeoutMs`将报`pv_timeout`；静态值不变时的采集新鲜性须实际核验。
出现故障先保留实际模式、PV/OUT/状态与时间证据，不延长超时、伪造变化或反复写同值来掩盖问题；本段不代表该边界已完成运行验收。

运行端有输出限幅、积分和微分处理；不能根据字段存在就承诺整定稳定。离线可完整生成/编辑回路，但最后应在仿真或实际设备验证方向、量程、故障输出和采样周期，再启用实际控制。

源码依据：`src/document/PidLoopConfig.cpp::defaultLoop/validate`；`SourceProjectDataCompiler.cpp::compilePidLoops` 写入 `pid_loop`；运行端 `../tn_ai_app/src/service/pid_runtime_service.cpp::positionPidStep/incrementalPidStep/processLoops`。
