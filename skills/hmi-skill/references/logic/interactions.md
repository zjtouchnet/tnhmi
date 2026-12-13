# 控件交互与触发器

AI直接编辑本页的`.tui`配置即可使用已有原生动作，不需要打开设计器点菜单，也不必先创建Lua。按钮已有专用写算法或正常事件时优先保留；确需业务脚本再按[按钮与脚本工作流](script-and-button-workflow.md)挂接一次，不因新增一段Lua同时保留重复副作用。

按需再读 [动作参数](actions.md)、[Lua 事件](lua-events.md)。本文操作页面 `.tui` 的 `widgets[].props.interactions`，不是工程 `.tnp` 的报警 `events`。

交互对象格式来自包内 [Interaction V2 schema](../../catalogs/config/interaction_model_v2.schema.json)：

```json
{
  "schemaVersion": 2,
  "events": [{
    "id": "open_details",
    "enabled": true,
    "trigger": {"type": "click", "parameters": {}},
    "steps": [{
      "id": "navigate_details",
      "actionType": "page.navigate",
      "parameters": {"target": "details", "navigationMode": "replace"},
      "execution": {"onError": "stopEvent", "retryCount": 0, "retryDelayMs": 0}
    }]
  }]
}
```

`target` 使用实际存在的页面 `uiCode`；上例仅在工程确有 `details` 页面时成立。`navigationMode` 的支持值以 [动作目录](../../catalogs/config/interaction_actions_v2.json) 为准；修改已有导航时保留其容器/标签页语义。

每个事件须有稳定 `id/trigger/enabled/steps`；步骤须有稳定 `id/actionType/parameters/execution`。增量编辑按 ID 修改，不能每次追加相同事件。输入/输出契约可附加 `callable`、`inputs`、`outputs`；字段含 `name/dataType/required/default`。被调用事件必须显式设置 `callable:true`。先保存目标，再从原生回读取得同页事件 ID，使用 `hmi_capability_query` 按 `actionIds:["event.invoke"]` 查看调用契约。`arguments[].inputName` 对应已声明输入，`arguments[].value` 使用完整的 valueSource。未传入的有默认值字段使用 `default`。目标事件可以用 `ui:getDialogVar(name)` 读取入参，用 `ui:setIt(name, value)` 写出结果。调用端使用 `resultMapping` 把已声明的 `output` 写到真实 `targetControlId` 的 `targetProperty`。没有输入输出的目标事件也要显式允许调用。

设计器触发器名称：`click`、`doubleClick`、`press`、`release`、`focusIn`、`focusOut`、`valueChanged`、`selectionChanged`、`cellChanged`、`rowSelectionChanged`、`rightClick`。仅给控件支持的事件配置动作：例如表格单元格改变对应 grid；选择事件对应实际支持选择的控件。Lua 注册事件名采用另一组 snake_case 名称，见 Lua 文档。

`execution.onError`：`stopEvent` 终止当前事件；`continue` 继续后续步骤；`errorBranch` 执行当前步骤的 `branches.error`。错误分支结构为 `{"afterHandling":"stopEvent","steps":[...]}`，`afterHandling` 可为 `continue`。运行时将重试次数限制到 0–10、重试等待到 0–5000 ms；写设备等非幂等动作不要无意重复。

`flow.condition` 的 `parameters.condition` 是 valueSource；运行时亦读取同一 parameters 中的 `thenSteps/elseSteps` 作为步骤数组。条件为假且无分支时结束当前序列。`flow.stop` 控制停止范围。页面替换可能排队执行并结束当前事件，涉及导航前后的处理不要假设原页面控制对象一直存在。

编辑完成检查事件/步骤 ID、目标页面和控件、必填参数、错误分支、权限和写地址。直接生成这些 JSON 不需要 MCP，也不需要启动设计器。

源码依据：设计器 `src/workspace/InteractionEventPropertyPage.cpp::triggerName`、`src/interaction/InteractionRegistry.cpp`；运行端 `../tn_ai_app/src/runtime/runtime_action_dispatcher.cpp::executeInteractionSteps` 及交互 dispatch，`runtime_action_executor.cpp::execute`。包内 schema 与动作目录是本版本可离线读取的规范快照。
