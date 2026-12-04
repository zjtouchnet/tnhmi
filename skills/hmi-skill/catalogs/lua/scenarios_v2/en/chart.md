# Chart Construction, setWnd, Full Data, and Live Append

Charts are not globals and must be constructed and bound.

## When to Use

Charts are not globals and must be constructed and bound.

## Designer Preparation

Prepare chart1.

## Complete Script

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

## Event Wiring

Bind the named functions to page load, button, timer, or close events as described above. Do not run polling loops on the GUI thread.

## Results

- The operation completes and the UI/status is updated.
- Empty data is handled without indexing a missing row.
- Errors are displayed and subsequent writes or UI updates stop.

## Common Problems

Check control IDs, settings, return values, and luaError/lastError. Keep write switches disabled until the target is verified.

## Related APIs

`CLuaChartUtil.setWnd`, `CLuaChartUtil.isValid`, `CLuaChartUtil.lastError`, `CLuaChartUtil.setHelp`, `CLuaChartUtil.appendPoint`, `CLuaChartUtil.redraw`, `CSelectHelp.addFieldMult`, `CSelectHelp.addStringLine2`
