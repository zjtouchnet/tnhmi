# 动作参数与业务操作

这些是设计器与运行端共享的动作契约。新业务优先由 Lua 调用支持的原生动作；依赖原生事件上下文、结果映射及专用触发流程时，用下面的类型化配置。现有挂接和条件按[按钮与脚本工作流](script-and-button-workflow.md)处理。

所有动作的 ID、参数类型、枚举、条件必填项来自 [interaction_actions_v2.json](../../catalogs/config/interaction_actions_v2.json)。先按 `actions[].id` 取该条，再生成其 `parameters`。例如目录键 `write.algorithm` 是 JSON 中带点的**完整键名**，不是 `write: {algorithm:...}`。

点号键的边界要区分：`"write.algorithm":{"type":"toggle","config":{}}`里的`type`是该对象的成员；`"write.algorithm.type":"toggle"`是另一个独立键，当前写控件不读取它，不能把它当兼容别名或对象路径。已有set_bit的批量修改用`{"changes":[{"id":"bit_control","props":{"write.algorithm":{"type":"toggle"}}}]}`，递归保留原config；保存后再次检查真实对象内type，而不只检查目录式扁平路径或工具成功。不要新增无效扁平键，已有未知字段仍按保留规则处理。控件写算法`setOn/toggle`与Interaction V2动作的`setOne/toggle01`是不同命名空间，按各自契约选择，不互相替换。

参数值的真实类型、对象/数组字段、静态限制、动态上下文和示例另见[参数值合同](../../catalogs/config/interaction_parameter_values_v2.json)：先取 `types[parameters[].type]`，再看 `actionKeyRules["<actionId>.<key>"]` 的例外和上下文要求。该目录由原生能力描述导出；37类的状态仍分complete/partial/unsupported，不把缺口改成任意JSON。内部模型也可从本轮 `interactionV2.parameterValueContracts` 一次取得这份合同，状态以当前原生版本为准。

用 `python scripts/catalog.py actions show-many <actionId...>` 查看指定动作的定义、`actionKeyRules`、原生运行效果和语义路由。只核对一个参数时，用 `python scripts/catalog.py actions show control.update --parameter property` 取得该参数的定义和值合同。需要全部引用的参数类型合同和编写状态时加 `--full`，或用 `--output <技能目录外的新JSON文件>` 保存完整结果。目录查询只读取技能包。

`--output` 需要已存在的父目录和尚未使用的文件名。若由本轮 `authoring_context.py` 创建父目录，等它完成再写文件。直接读取标准输出时，如有 `nextCursor`，保留已读的 `parts`，给原命令加 `--cursor <nextCursor>` 继续。命令返回 `success:false` 或非零退出码表示失败。

类型名不是 JSON 包装键。例如 `controlTarget` 是实际控件 ID **字符串**，不是 `{widgetId:...}` 对象；`controlPropertyName` 是已注册属性 ID 字符串。相同参数名在不同动作中可以有不同结构：`control.update.target` 是控件 ID，`variable.write.target` 才是设备地址对象。不要根据名字互相套用。

## 修改控件属性的完整步骤

先从当前页读出实际目标控件 ID，并核对属性对该控件类型可用。以下步骤只适用于实际存在且支持 `text` 属性的控件；替换占位 ID，不使用 displayName 或旧批次 tempRef：

```json
{
  "id": "set_status_text",
  "actionType": "control.update",
  "parameters": {
    "target": "<actual-label-widgetId>",
    "property": "text",
    "value": {"sourceType": "constant", "constant": {"value": "RUNNING"}}
  },
  "execution": {"onError": "stopEvent", "retryCount": 0, "retryDelayMs": 0}
}
```

`value` 是原生属性值配置对象，此例使用完整 valueSource；不要直接填裸字符串，也不要把对象编码成 JSON 字符串。事件格式及触发器见 [交互](interactions.md)；内部 MCP 的完整写入例子见 [类型化差量](../mcp/typed-changes.md#控件事件配置)。这两个真实资源的后缀是 `.md`，不要猜同名 `.json`。离线动作目录中的 `authoringStatus:complete` 仅指已实现的原生 authoring 校验，不能当作运行端/硬件验收结果。

设备写值步骤示例；地址须换成工程中存在、可写的实际地址：

```json
{
  "id": "set_run",
  "actionType": "variable.write",
  "parameters": {
    "target": {"deviceId":"PLC1","segment":"4x","address":"10","type":"UINT16","length":1},
    "write.algorithm": {"type":"writeConstant","config":{
      "writeValue":{"sourceType":"constant","constant":{"value":1}}
    }}
  },
  "execution":{"onError":"stopEvent","retryCount":0,"retryDelayMs":0}
}
```

`setZero/setOne/toggle01` 不需要把写常量再放到 `config`；其他写算法如加减、长按点动、周期增减的边界/时间字段不同，查目录与包内对应写操作源契约。`target` 是写入目的地址，不能是表达式或常量。源的实际支持以本轮原生 valueSource 契约为准。`eventOutput` 虽出现在兼容 schema 中，当前原生编辑器不 author，不能据此生成它；事件的 `inputs/outputs/resultMapping` 是另一份契约，不等于 valueSource.eventOutput。

上述 deviceAddress 不限于外部 PLC：本地设备 `"0"` 的 `RECIPE` 段可写当前配方字段，仍使用相同 target 结构。精确地址、编辑镜像与保存记录的区别见 [当前配方字段的读写地址与保存](recipes.md#当前字段的读写地址与保存)，不要改成 `{recipeId,fieldName}` 或虚构 LW 地址。

动作选择：

| 请求 | 动作和关键字段 |
|---|---|
| 页面切换/返回 | `page.navigate(target,navigationMode,arguments)` / `page.back` |
| 打开页面或系统窗 | `window.open(targetKind,target,openMode,placement,sizeMode,...)`，系统窗 ID 随动作契约返回 |
| 关闭并返回结果 | `window.close(targetKind,target,results)`；打开侧 `waitForClose/resultMapping` |
| 更改控件 | `control.update(target,property,value)`、`control.batchUpdate(updates,stopOnError)`、`control.setFont` |
| 用户确认/提示/等待 | `ui.confirm`、`ui.message`、`ui.loading`；每项参数按目录 |
| 等待设备条件 | `variable.wait(monitor,comparison,expected/minimum/maximum,stableTimeMs,timeoutMs,infiniteWait,communicationFailure)` |
| 配方 CRUD/传输 | `recipe.manage(recipeId,command,selectionMode,selection)`，详见 [配方](recipes.md) |
| 自定义 Lua/公共函数 | `script.execute(code)`；发布的 cutil 函数使用 `function.call(functionId,inputs,outputs)`，完整签名见 [公共函数](functions.md) |
| 控件数据操作 | `grid.operate/tree.operate/selection.operate/grid.addRow`，各控件目标必须存在 |
| CSV 导出 | `chart.export_csv(target,destinationPath)`；`records.export_csv(destinationPath,headers,rows)`，见下方记录形状 |
| HTTP/远端数据库 | `remote.http.call`、`remote.database.*`，详见 [外部接口](external-services.md) |
| 其他系统操作 | [系统动作目录与参数](system-and-hmi.md#系统动作) |

主页面跳转或打开用户窗口时，先读调用页和目标页的实际 CID。`arguments[].value` 在调用页取值，`targetControlId/targetProperty` 写入目标页对应控件。以 `inputName` 传入命名值，目标页初始化可用 `ui:getDialogVar(name)` 读取。模态窗需要回传时，在 `window.open` 设置 `waitForClose:true`，由 `window.close.results` 提供 `name/value`，用打开侧的 `resultMapping[].output` 对应名称，并绑定调用页真实控件及属性。点击后核对目标页的初始化、属性、关闭结果及调用页继续动作。

配置工程按钮打开系统窗口时，调用 `hmi_capability_query {"actionIds":["window.open"]}`，从 `runtimeContracts.interactions.registry.systemInterfaces` 按名称选取 `id`。离线可查同一动作目录的 `systemInterfaces`。例如事件中心使用 `{"targetKind":"system","target":"system.event.center","openMode":"modal"}`，允许继续操作主画面时使用 `modeless`。保存后按实际 CID 读回 `interactions`，运行时点击该 CID 验证窗口的打开方式。

按钮弹出整数输入并把结果写回同页输入框时，查询 `input.user`，使用 `inputType:"integer"`、`outputToControl:true`、`outputControl` 为目标输入框的已保存 CID。只写控件时设 `outputToAddress:false`。目标和按钮同时新建时，先保存两个控件，再从 `tempRefMap` 读出正式 CID，用 `widget.setProperties` 挂接交互。确认输入应更新目标，取消应保留原值。

计算并写回点位或同页控件时，定向查 `calculator.open`。地址输出使用 `outputToAddress:true` 和完整的 `outputAddress`，包括地址段、存储地址、真实类型和长度。控件输出使用 `outputToControl:true` 和当前页的实际目标 CID。两种输出可以同时启用，设 `keepOpenAfterPaste:true` 可在一次打开中多次确认。除零、非有限结果和缺少操作数会在弹窗内显示错误，清除或重新输入后可以继续计算。

在获准的本机仿真中，给 `hmi_runtime_click` 或 `hmi_runtime_verify` 的 `click` 步骤提供 `calculatorKeys`，验证一个单独的 `calculator.open` 点击动作。使用 1–24 个真实按键，以 `enter` 或 `cancel` 结束。例如 `["6","+","7","enter"]` 确认 13，`["9","/","0","enter","cancel"]` 显示错误后退出。连续模式可用 `["6","+","7","enter","4","*","5","enter","cancel"]` 在同一弹窗确认两次。控件回显验收应指定同页明确且非敏感的目标。按键回执提供实际显示和窗口状态，再对照独立绑定的 LCD，或使用编辑框公开的长度及文本哈希核对写回。

按键保存窗口截图时，定向查动作 `capture.screen`。使用 `cropWindow:true` 可只截当前运行窗口，`grayscale:true` 可生成灰度图，`rotation:true` 可顺时针旋转 90°。这三个字段都是布尔值。保存到本机使用 `destination:"local"`，在 `fileName` 指定 PNG 文件名，运行端写入其 `ScreenHardcopy` 目录。验收时在隔离仿真中点击已保存的按钮，检查实际 PNG 的内容、像素尺寸和颜色。

工程按钮需要退出确认时，查询 `command.execute`，传 `{"commandId":"runtime.exit","confirmExit":true}`。分别验证点击「否」后原页面还能操作，以及点击「是」后本次运行关闭。Windows 上原生标题栏关闭和工程按钮各走自己的入口。

`ui.confirm` 是一个真实步骤；放在设备写入前并配置失败停止，才能使取消阻止后续操作。文字中的“请确认”不会产生此行为。对现有工程做样式修改时保留这些步骤。

组态按钮模拟按键时查询 `keyboard.send`，指定实际编辑框 CID 为 `target`。普通 `edit` 输入文字或编号时显式设置 `dataFormat:"string"`。原生默认 UINT16 会校验字符，`contentType:"text"` 只表示普通内容。用 `key:"text"` 传实际字符，用 `clear`、`left`、`backspace` 或 `enter` 传控制键。多行用 `mult_edit`，换行使用 `lineFeed`。在仿真中按已保存的源按钮，核对目标内容；只读目标要验证原值保持以及进入错误分支。

配置长操作提示时定向查 `ui.loading`。同一操作的 `show`、`update`、`close` 使用同一个 `loadingId`。在 `show` 设置进度模式、是否可取消、是否模态和超时，`update` 刷新文案或 `progress` 完成条件。例如 `progress` 使用 `{source: <valueSource>, condition: {type: ">=", value: "100"}}` 的结构。用真实点位或控件属性做来源。任务成功和失败都应关闭提示，超时可用于流程异常时回收。验收时实际显示、更新并关闭提示，再用相同 ID 开启下一次，确认上一轮的超时不会影响新提示。

`parameters` 内嵌字典/数组保留 JSON 类型；不要将 `valueSource`、`resultMapping`、`arguments`、表格数据整体编码为 JSON 字符串，除非该字段目录明确要求 string/json 文本。

## 记录 CSV 的真实结构

图表导出定向查 `chart.export_csv`。`target` 取同页已保存的图表 CID，`destinationPath` 使用 valueSource。相对路径以运行端程序目录为基准。本机验证用独立输出目录，点击后读回实际 UTF-8 CSV，核对行数、类别文本及 `y`、`y2` 等数据列。图例名称来自 `chart.series`，CSV 表头使用实际行字段。中文、逗号及引号也应在解码后的字段中逐个匹配。

`records.export_csv` 的 `headers` 是字符串数组；`rows` 是对象数组，每个对象的 `values` 是与列数一致的 valueSource 数组。`recordExportHeaders/recordExportRows` 是设计器参数编辑器类型，不是写入工程的新字段或 JSON 字符串。只读静态演示可以用常量来源；真实报警/历史字段必须先查其已发布 source ID，不凭列名猜系统变量。

```json
{
  "destinationPath": {"sourceType":"constant","constant":{"value":"records.csv"}},
  "headers": ["Name", "Amount"],
  "rows": [{"values":[
    {"sourceType":"constant","constant":{"value":"A,\"01\""}},
    {"sourceType":"constant","constant":{"value":21}}
  ]}]
}
```

示例路径不是自动执行授权；运行前换成用户允许的目的路径，现有文件可能被覆盖。输出是带 BOM 的 UTF-8 CSV，各字段加双引号，字段内双引号加倍转义。用 CSV 解析后的单元格核对数值，不把带引号的合法输出当作数据错误。列数不匹配、空行列表或缺少值来源不能通过设计器保存。修改既有配置保留未请求的参数、行对象和值来源附加字段。

源码依据：设计器 `assets/config/interaction_actions_v2.json`、`src/workspace/WriteOperationEditorWidget.cpp::value`；运行端 `../tn_ai_app/src/runtime/runtime_action_executor.cpp` 的动作分派和写算法执行。该源文件读取 `params.value("write.algorithm").toMap()`，证明点号键按字面存储。
