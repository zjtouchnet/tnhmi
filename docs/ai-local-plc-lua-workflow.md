# Local HMI 批量建点与 Lua 保存

本文记录 v222 的实测流程与耗时。当前技能的参数和保存方式见 [Local HMI 点位与 Lua](../skills/hmi-skill/references/local-plc-lua.md)。

## 适用场景

设计器的 AI 工程会话中，Local HMI 点位的名称、地址和数据类型已经明确。点位要用于本机仿真时，把实际业务需要的原始单位量程和初始值随点位一起提交。页面已有按钮和校验逻辑时，复用原有回调与控件。

## 两步保存流程

1. 调用 `hmi_local_plc_apply` 批量建点。工具读取当前工程，完成原生校验和事务提交。后续需要修改当前页 Lua 时同时传 `pageLua: {}`，回执会提供实际点位 ID、当前页脚本和控件。
2. 以回执中的源码为锚点，使用 `hmi_lua_apply` 提交局部 `edits`。如果保存是任务的最后一步，传 `finishAfterSave: true`。收到 `saveReadback: "passed"` 即确认保存成功。

### 示例建点参数

```json
{
  "operationId": "add-local-flow",
  "points": [
    {
      "name": "测试流量",
      "address": "LW81",
      "dataType": "UINT16",
      "simulationRange": {
        "min": "0",
        "max": "500",
        "defaultValue": "125"
      }
    }
  ],
  "pageLua": {}
}
```

`min`、`max` 和 `defaultValue` 是原始单位的十进制字符串。需要仿真量程时，在各点位上明确填写。使用连续 LW 地址时，独立 32 位点位各占两个字，64 位点位各占四个字。

后续 Lua 调用示例。使用本次回执 `points[].pointId` 的值替换示例变量：

```lua
local pointId = "1002"  -- 示例回执 ID，实际值由本次保存返回
local raw = ui:readByID(pointId)
local result, err = calculateValue(raw, ui:get("gain_input"))
-- 继续沿用页面原有的错误处理和结果控件
```

## 中断处理

- 点位已保存而页面上下文读取失败时，只补读页面上下文。
- 提交结果待确认时，使用原 `operationId` 查询回执。沿用已保存的点位 ID。
- 大型任务仍有待验证行为时，继续相应的运行验证。将最终 Lua 保存作为结束条件时才使用 `finishAfterSave`。

## 同一任务实测

正式 Qwen27B 在隔离工程中执行相同需求。保存时间从发送需求开始计算。查询次数统计模型可见的读取工具调用。

| 指标 | 优化前 | 本次复测 |
|---|---:|---:|
| 点位保存 | 134.3 秒 | 24.1 秒 |
| Lua 保存 | 216.4 秒 | 72.3 秒 |
| 建点前查询 | 5 次 | 1 次，加载技能入口 |
| 两次保存之间查询 | 0 次 | 0 次 |
| Lua 保存后查询 | 1 次 | 0 次 |

优化前，模型在建点前重复取材，读了页面脚本和两份说明。说明返回后到发出建点调用约 80 秒，宿主建点调用至保存回执约 2 秒。复测中，首个工程工具直接建点。原生运行器读到初始值 `125`，为原输入框设置倍率 `2` 后，通过原按钮得到 `250`。

优化前的对照记录来自 DSH `0.2.1-rc.5`。本次复测使用 DSH `0.2.2-rc.5`、TN HMI 技能库 `222` 和 Local HMI 仿真工程。表中的耗时是这两次运行的观测值。
