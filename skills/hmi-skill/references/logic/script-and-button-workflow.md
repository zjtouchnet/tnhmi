# 脚本与按钮业务

新建按钮、输入或选择的运行时业务优先使用同页 Lua。复用现有界面和事件入口，按需求添加必要控件。原生采集、绑定、权限、报警规则和专用时序保留在工程配置中。具体对象和动作见[动作与设备读写速查](lua-action-quick-start.md)。

## 先选一条最短实现路径

| 需求 | 首选实现 | 接入已存在的工程 |
|---|---|---|
| 按钮文案、颜色、显隐、布局、图片 | 实际控件属性和完整图片preset | 普通设计修改不用Lua |
| 持续显示数值或状态 | 现有读绑定、格式和转换表达式 | 已有表达式/属性确实无法表达的计算；不加轮询脚本替代采集 |
| 页面跳转、返回、窗口、登录等系统入口 | 新按钮事件可在 Lua 回调内调用对应原生动作；明确要求配置原生单步动作时直接配置 | 沿用现有事件挂接与权限，只查用到的动作契约 |
| 一次设备写入、置位、切换、步进、按下/松开 | 一次读写优先 Lua 按登记点访问；专用写算法承担点动和持续控制 | 已验证的原生算法保持原触发器和联锁，地址来自真实点位 |
| 配方保存/传输、表格/树操作、导出 | Lua 调用对应对象或原生动作 | 复用原生配方、表格和导出服务 |
| 复杂校验、状态机、跨控件数据处理 | 用清晰的具名 Lua 函数 | 既有处理函数优先增量修改，初始化和事件各挂一次 |

按真实控件类型选择事件入口。已有业务函数只读相关正文和挂接，常用逻辑需要参考时先查一次脚本建议，再补精确方法签名。只有选定原生动作后才查询相应动作 ID。

## 一次定位，一份相关修改集

1. 从本会话工程与回复语言取得真实页面、按钮ID、目标控件/页面或设备点位；显示名不能代替ID。只读本轮按钮的props、对应事件/动作及相关Lua函数，缺函数依赖时再扩读。
2. 用 `hmi_lua_edit_context` 的 `event` 定位实际回调，检查同一触发器已有的专用按钮配置、`props.interactions`、自动命名回调、显式注册和生命周期。保留既有事件/步骤ID、权限、绑定及未请求行为。局部保存时传同一 `event`。
3. 原生配置分支直接改 `.tui`；Lua分支直接改现有配对 `.lua`，只在入口/初始化确实需要变化时同步 `.tui`。同一文件合并编辑，读写冲突时刷新该文件，不全页覆盖或反复查未变默认。
4. 写后核对真实差异与入口。在运行器触发实际按钮、输入或选择事件，检查目标值、反馈或失败分支。纯配置任务直接验收配置效果。同一业务只保留一条执行链。

仅跳页的按钮可沿用下面的原生 Interaction V2 配置，放到实际按钮的 `props.interactions`。`details` 须为真实目标页，已有事件和步骤用稳定 ID 合并。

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

此功能无需再加 `onClick`、`setClickEvent` 或 `.lua`。写值/配方等动作必须按[真实动作参数](actions.md)填写完整类型，不从上例推断它们也接受字符串target；已有权限与失败停止链保持。

## Lua入口：一个事件只挂一次

普通按钮ID为 `calculate` 时，自动入口精确为全局 `function onClickcalculate()`；ID为 `button_demo` 时是 `onClickbutton_demo`，前缀后不额外加下划线。不要把任意业务函数名当自动入口，也不要定义成local回调。

另一种合法方式是 `ui:setClickEvent("calculate", "calculate_result")`，传已定义的**全局函数名字符串**；注册本身须在页面脚本/已有初始化中实际执行。`ui:onClick(id,function...)` 未发布，不能使用。自动命名、显式注册、V2脚本调用择现有方式接入，不为同一逻辑再加第二条入口。

若现有V2已经调用具名业务函数，就修改那个函数或对应步骤；不要同时添加自动点击回调。回调不默认接收row/value等位置参数，按实际控件接口读值；`return false` 不等于取消后续原生动作。精确契约见[Lua事件](lua-events.md)。

`function_key` 选executeScript有特殊落盘要求：仅设置`functionKey.executeScript.functionName`不会让直接编辑的源工程自动生成运行动作，须按[功能键契约](../pages/property-buttons-state.md#功能键执行本页-lua属性配置与运行动作须同时保存)同步其实际V2步骤。`releaseOnUp`决定click或release，不能无条件再加click脚本；既有`script.call`不擅自换成另一种调用。

下面仅演示**已经确定需要Lua**后的函数顺序、输入检查和按钮入口，不表示简单倍率必须写脚本。实际页面须有 `calculate/input_value/result_value`，已有函数应合并，提示文本按本会话语言调整：

```lua
local function calculate_value(raw)
    local value = tonumber(raw)
    if value == nil or value ~= value or value == math.huge or value == -math.huge
        or value < 0 or value > 100 then
        return nil
    end
    return value * 3
end

function onClickcalculate()
    local value = calculate_value(ui:get("input_value"))
    if value == nil then
        ui:tip("请输入0到100之间的有效数值")
        return
    end
    if not ui:set("result_value", string.format("%.1f", value)) then
        ui:tip("结果未能更新，请检查目标控件")
    end
end
```

helper声明放在引用它的函数前；零是有效数值，不能用演示默认值掩盖读取/转换失败。实例方法用冒号；UI控件ID、点位ID、设备地址分开。`ui:get`返回string，`ui:set`返回bool；其它API可能为计数、void或CIntent，不能统一`if not result`。设备四个read/write接口之后立即保存`ui:luaError()`，不等另一次成功调用冲掉原错误；`pcall`不代表业务成功，也不能撤销已执行写入。详见[返回值与错误](lua-values-and-errors.md)。

多字段业务先校验各字段与相互约束，再进入零值/无数据等提前返回。例如总数0、不良数1仍违反“不良不超过总数”，必须先拒绝；只有合法的0/0才显示无数据。非法输入不得覆盖上一有效结果。数量整数解析同样先拒绝NaN与正负无穷，不能只用`n == math.floor(n)`判断整数（无穷也可能满足），复用上面的有限数守卫；精确范围按真实类型和业务要求确定，不用Lua浮点数假装支持任意大整数。

## 初始化、长任务和业务副作用

- 仅定义init/close/timer函数不会自动执行；需要时合并现有 `.tui.lifecycle` 启用位和真实调用，编码使用已有工具，保存后解码核对，不能手编Base64。只有按钮回调的任务不额外开启定时器，见[生命周期](../pages/lifecycle.md)。
- 页面加载只做已请求的初始化，不在Lua顶层自动写设备、提交配方、更新业务库或联网。原生动作已完成的操作不在Lua再执行一次。
- 一次点击应完成一次逻辑状态转换。耗时/可重复触发业务需要防重入、成功和失败都恢复状态；仅当确有长任务时使用已发布的线程/异步方式，遵守其对象生命周期与GUI线程边界，不套浏览器Promise或假设worker可任意改控件。
- 停机许可、权限和范围等要求在副作用前检查；按钮灰态或页面文字不是许可依据。写后按本轮需求读回或查真实结果，部分成功如实显示，不吞错误、不对结果未知的非幂等操作自动重试。
- 只有实际需要才查文件/数据库/网络接口。保存配方镜像、提交数据库、写实时点值是不同结果，不能换成标签“成功”冒充。现有接口足够时不增加依赖、宿主进程或独立协议客户端。

## 最小检查与真实操作

仅维护本技能时：检查路由、JSON示例、Lua语法和包一致性，不启动模型、设计器或旧案例。语法检查只能证明可解析，不证明函数挂接或业务结果。

实际修改工程时：先检查允许文件、真实ID、事件/函数匹配、无重复入口、参数类型和失败分支。`hmi.py check`不执行Lua，也不等同Lua语法检查；截图只能说明外观。

用户要求交互验收且已有授权环境时，按[DSH运行工具](../project/dsh-runtime.md)读取真实状态，合并一次受影响步骤：有效输入→真实点击→实际值/页面/记录变化；有新校验再补无效输入且无副作用。导航断言目标页，保存断言真实数据，计数对照动作前后，不能通过直接调用Lua或设置结果属性冒充按钮操作。只用控件实际发布的观察字段，不能给树附加表格行号。

已派发但结果未知时先读状态/回执，不再点击一次“试试看”；保留首次失败。用户暂停案例或禁止运行时，清楚列未验收行为，不自行恢复测试。
