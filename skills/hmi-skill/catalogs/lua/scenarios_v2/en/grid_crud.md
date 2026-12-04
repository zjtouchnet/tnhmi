# Grid Replace, Append, Update, Delete, and Selection

Refresh in-memory rows and perform row operations.

## When to Use

Refresh in-memory rows and perform row operations.

## Designer Preparation

Prepare grid1 with code, name, and state columns.

## Complete Script

```lua
local grid = ui:getGrid('grid1')
if not grid then
    ui:warn('未找到表格 grid1')
    return
end

local rows = CSelectHelp()
rows:addFieldMult('code,name,state')
rows:addStringLine3('A001', '设备一', '运行')
rows:addStringLine3('A002', '设备二', '停止')
grid:setHelp(rows)

local added = CSelectHelp()
added:addFieldMult('code,name,state')
added:addStringLine3('A003', '设备三', '待机')
grid:addHelp(added)

local selectedRow = grid:getSelectedRow()
if selectedRow >= 0 then
    local state = grid:getValue(selectedRow, 'state')
    grid:setValue(selectedRow, 'state', state == '运行' and '停止' or '运行')
end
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

`CUILuaUtil.getGrid`, `CSelectHelp.addFieldMult`, `CSelectHelp.addStringLine3`, `CLuaGridUtil.setHelp`, `CLuaGridUtil.addHelp`, `CLuaGridUtil.getSelectedRow`, `CLuaGridUtil.getValue`, `CLuaGridUtil.setValue`, `CLuaGridUtil.deleteRow`, `CLuaGridUtil.deleteAllRow`
