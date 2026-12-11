# 页面 Lua 与事件连接

新建按钮运行时业务优先按[按钮与脚本](script-and-button-workflow.md)使用页面 Lua，通过原生接口完成跳页、读写及其他系统动作。已有运行步骤沿用原事件挂接；同一业务只保留一个入口。

页面 `pages/<name>.tui` 与同名 `pages/<name>.lua` 配对。新脚本使用 UTF-8；编辑已有脚本先判断原始编码，避免因修改一段逻辑破坏 GBK 中文。脚本不是 React/浏览器代码，没有 DOM、JSX 或 React 生命周期。

中文源码直接保存实际 UTF-8 文字，不把 JSON/JavaScript 的 Unicode 转义串原样写入 Lua 字符串；JSON 序列化转义与 Lua 正文是不同层，语法通过也不证明中文显示正确。值源代码另按[完整 Lua chunk](value-source-expressions.md)显式返回结果，普通漏填/条件不满足用正常业务反馈处理。

Lua 保留字不能作为裸表键或点号字段。例如定时器地址表使用 `{input="200"}` 与 `a.input`，不能写 `{in="200"}`/`a.in`；若外部数据字段确实叫 in，必须写 `["in"]`/`a["in"]`。`hmi.py check` 的离线配置检查不执行 Lua 语法解析或回调，不能以其 success 声称脚本可运行。原生脚本装载错误应保留具体行号，先修该脚本，不重写设备或用假反馈绕过。

任意命名的 Lua 函数不会自动连接按钮。使用宿主注册 API 或 Interaction V2 的 `script.execute` 显式连接；保留现有工程所用方式，避免同一动作经两条路径重复执行。当前运行器也有精确命名约定自动注册（下文），不要将它误记成任意函数自动运行。

## 无设备写入的自动点击示例

先从页面取得真实按钮与标签 ID。以下示例的按钮 ID 是 `button_demo`，标签 ID 是 `label_demo`；使用时替换为实际 ID，保留 ID 自带的下划线，但不要在 `onClick` 与 ID 之间另加分隔符。

```lua
function onClickbutton_demo()
    if not ui:set("label_demo", "ACKNOWLEDGED") then
        return
    end
end
```

这是自动约定，不需另调用 `setClickEvent`。内部工具返回的 `expectedButtonClickHandlers[].functionName` 是按该页面实际 ID 生成的候选名，不是任意函数已经绑定或运行过的证明。

`ui:onClick("id", function() ... end)` **不是已发布的注册 API**，会在页面装载时因 nil 方法直接失败；不要套用浏览器或其他 Lua 框架的匿名回调写法。要么使用上面的普通全局函数命名约定，要么用下文真实的 `ui:setClickEvent("id", "全局函数名")`，不要靠 `if ui.onClick then` 跳过注册来掩盖按钮不可操作。

`function onClick_button_demo()` 也能通过 Lua 语法检查，但不会按此自动约定响应 `button_demo`。若使用这种任意函数名，必须显式 `ui:setClickEvent("button_demo", "onClick_button_demo")`；用户要求前缀直接拼接时遵循自动约定，不自行换成另一种绑定。保存后确认函数名/ID或显式注册；实际点击结果未经运行端验证时，不声称点击反馈已成功执行。

## 显式注册与设备读取示例

```lua
function onClick_refresh()
    local value = ui:read("1001", "4x", "0", "UINT16", 1)
    local readError = ui:luaError()
    if readError ~= "" then
        ui:tip(readError)
        return
    end
    local number = tonumber(value)
    if number == nil or number ~= number or number == math.huge or number == -math.huge then
        ui:tip("读取结果不是有效数值")
        return
    end
    if not ui:set("temperature", tostring(number)) then
        ui:tip("结果控件未能更新")
    end
end

ui:setClickEvent("refresh", "onClick_refresh")
```

示例需有 `refresh` 与 `temperature` 控件以及相应设备。宿主方法用冒号，函数注册传**函数名字符串**，不是执行返回值。显式注册的函数可以命名 `onClick_<widgetId>`；运行器自动约定却是前缀直接拼 ID，例如 ID=`refresh` 对应 `onClickrefresh`，没有自动插入下划线。

| 功能 | 注册方法 |
|---|---|
| 单击/双击 | `setClickEvent` / `setDoubleClickEvent` |
| 多控件单击共享回调 | `setClickEventMany("button_a,button_b", "handle_click")` |
| 按下/释放 | `setPressEvent` / `setReleaseEvent` |
| 得到/失去焦点 | `setFocusInEvent` / `setFocusOutEvent` |
| 值改变 | `setValueChangeEvent` |
| 选择改变 | `setSelChangeEvent` |
| Grid 单元格/行选择 | `setGridCellValueChangeEvent` / `setGridRowSelChangeEvent` |
| 右键菜单 | `setRightMenuClickEvent` |

通用注册形态为 `ui:<method>("controlId","handlerName")`。选择事件在 combobox/listbox/tree/tab 上支持；grid 专用注册只用于 grid。不要根据中文事件名称拼宿主 API。页面初始化保留模板已有顶层执行/初始化调用；不能凭函数名假设运行端会自动调用它。明确的 init/close/userTimer 生命周期脚本配置见 [页面生命周期](../pages/lifecycle.md)。

修改已有控件事件时，给 `hmi_lua_edit_context` 和 `hmi_lua_apply` 传同一个 `event:{widgetId,eventType}`。`lua.eventEdit.handlerName` 给出当前函数名。显式注册优先于自动命名约定，也支持 Lua 的等价方括号方法调用。`setClickEventMany` 用逗号分隔控件 ID，运行器会去掉首尾空格与重复 ID。

若 `lua.eventEdit.strategy` 为 `split_shared_handler`，仅提交现有回调内部的精确编辑。设计器会为该控件创建独立回调，并保留原有共享函数和其他注册。若返回 `inspect_page_script`，按 `lua.nextRequest` 读取完整页面 Lua。多控件批量注册、依赖条件或变量的注册，以及无法确认归属的回调，需要结合生命周期检查执行顺序。已有原生动作时沿用其触发入口。

## 普通输入失焦与显式提交

`ui:focus("controlId")`是已发布的焦点接口，返回void，不叫`setFocus`，也不是可判断成功的布尔。传本页真实、启用且可聚焦的控件ID；需要确认时读取该控件的`focus`属性或核对实际事件，不以按钮被调用代替焦点变化。多行输入不保证Tab/Ctrl+Tab离开焦点；提交按钮可显式转移焦点，使原生FocusOut触发，而不是直接调用失焦处理函数或在按钮里伪加提交次数。

以下是显式注册方式，`memo_edit`、`name_edit`、`status`、`submit`均须替换为当前页真实ID：

```lua
function memo_committed()
    ui:set("status", ui:get("memo_edit"))
end

function initialize_input_events()
    ui:setFocusOutEvent("memo_edit", "memo_committed")
end

function onClicksubmit()
    ui:focus("name_edit")
end
```

必须让已有初始化流程实际调用`initialize_input_events()`；仅定义这个函数不会注册事件。使用原生生命周期时，调用文本经UTF-8 Base64写入`.tui.lifecycle.initScriptBase64`，并启用`.tui.lifecycle.enable_init_script`，不能把这两字段放到页面根层；编码与保存示例见[页面生命周期](../pages/lifecycle.md)。注册传全局函数名字符串，回调不自动接收参数，内容从`ui:get`读取。若沿用`onFocusOut`直接拼ID的自动约定，则不必再加显式初始化；按工程已有方式选择，不为同一业务另绑按钮执行同一处理逻辑。

## 回调参数与连接生效时间

上述普通原生控件回调在没有显式实参时以零参数调用，**不自动传入行列或新值**。浏览器 WebChannel 的 `click` 是明确例外：它传入 `widgetId, key, value, value2` 四个参数，例如 `function onClickwb1(widgetId, key, value, value2)`；不要把这条桥接契约推广到普通按钮或表格事件。不要写 `function changed(row,col,newValue)` 然后依赖这些值；它们会是 nil。输入变化用 `ui:get("input_id")`，选择变化用对应对象的选中查询，表格见 [对象与表格](lua-objects-and-tables.md)。宿主可接受脚本文本回调，但新工程优先传普通全局函数名字符串，便于离线检查和重构。回调名不能指向 local function，宿主用 lua_getglobal 查找。

页面加载先执行公共宏库，再执行同名页面脚本，随后自动补注册：前缀依次为 `onClick/onDoubleClick/onPress/onRelease/onFocusIn/onFocusOut/onValueChange/onSelChange/onGridRowSelChange/onGridCellValueChange/onRightMenuClick`，直接拼 widgetId；ID 须匹配 `[A-Za-z_][A-Za-z0-9_]*`，且该控件/事件尚无显式注册。最后进入已启用的生命周期脚本。普通函数名没有初始化含义，`init()` 要显式调用或配置生命周期。

回调前缀登记只负责连接函数。先核对控件实际派发的事件。普通 `switch` 和 `toggle_switch` 在操作拨动并尝试写入后派发 `click`，例如在 `onClickts1()` 中读取绑定点的实际值并更新反馈。拨动及被动绑定刷新都不会派发该控件的 `valueChanged`。本地即时写可在回调里直接核对 `ui:readByID` 和错误状态。外部采集或延时写的反馈以实际读回及数据质量为准。

`tn_` 开头的回调有额外宏返回契约，见 [值与失败处理](lua-values-and-errors.md)。一个点击处理器 return false 不等于 JavaScript preventDefault；若要停止后续动作，使用 Interaction V2 对应的执行/失败规则，不依赖未定义的事件返回协议。

完整无硬件写入案例：[脚本练习工程](../../assets/examples/script-workflows/README.md)。直接编辑 `.lua` 不经过内置 AI 的审批回执接口；那些接口属于设计器 AI 编辑工作流，不是源文件格式要求。完成检查包括 Lua 语法、控件 ID、注册是否重复、参数数量和类型。设备/网络功能最终是否成功需要运行环境验证，但这不妨碍离线生成代码。

实现见设计器 `src/document/PageLuaScriptService.cpp`、运行端 `src/runtime/tn_lua_old_function.cpp` 和 `src/runtime/runtime_page_host.cpp`。详尽宿主 API 查 [Lua API](lua-host-api.md)。
