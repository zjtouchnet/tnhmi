# 图表构造、setWnd、全量数据和实时追加

图表不是全局变量，必须构造并绑定。

## 适用条件与选择建议

图表不是全局变量，必须构造并绑定。

## 设计器准备

准备图表控件 chart1，并确认当前页面或对话框名称可由 ui:getDialogName() 获取。图表不是全局变量，必须 local chart = CLuaChartUtil() 后再 setWnd。

## 完整脚本

```lua
local chart = CLuaChartUtil()
chart:setWnd(ui:getDialogName(), 'chart1')

if not chart:isValid() then
    ui:warn('图表初始化失败：' .. chart:lastError())
    return
end

local rows = CSelectHelp()
rows:addFieldMult('x,value')
rows:addStringLine2('1', '20.5')
rows:addStringLine2('2', '22.0')

chart:setHelp(rows, '温度', 'x', 'value', 'line', 'straight', true)
if chart:lastError() ~= '' then
    ui:warn('图表数据失败：' .. chart:lastError())
    return
end

chart:setTitle('设备温度')
chart:appendPoint('温度', 3, 23.5)
chart:redraw()
```

## 事件挂接

构造并绑定图表后检查 isValid；用 CSelectHelp 提供完整数据；实时数据到达时 appendPoint，再 redraw。曲线名称、xField、yField 必须与数据字段一致。

## 正常、空结果和错误结果

成功显示温度曲线并追加一个点；绑定失败或数据字段错误时显示 lastError，不继续调用图表操作。

## 常见错误与排查

不要写 local chart = chart，也不要把 chart 当成全局变量；如果 chart1 不是当前页面的图表，setWnd 会失败。

## 相关 API

`CLuaChartUtil.setWnd`, `CLuaChartUtil.isValid`, `CLuaChartUtil.lastError`, `CLuaChartUtil.setHelp`, `CLuaChartUtil.appendPoint`, `CLuaChartUtil.redraw`, `CSelectHelp.addFieldMult`, `CSelectHelp.addStringLine2`
