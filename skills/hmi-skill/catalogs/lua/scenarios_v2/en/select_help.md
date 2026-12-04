# CSelectHelp Fields, Rows, Lookup, Sort, Copy, and UI Transfer

Transfer structured data between DB and controls.

## When to Use

Transfer structured data between DB and controls.

## Designer Preparation

Prepare grid1 with columns matching the field names.

## Complete Script

```lua
local rows = CSelectHelp()
rows:addFieldMult('code,name,state')
rows:addStringLine3('A002', '设备二', '停止')
rows:addStringLine3('A001', '设备一', '运行')

local single = CSelectHelp()
single:addkv('code', 'A001')
print(single:toString())

rows:sort('code')

local selected = CSelectHelp()
if not rows:lookup('code', 'A001', selected) then
    ui:tip('没有找到 A001')
    return
end

local copied = CSelectHelp()
rows:copyLine(copied, 0)

local grid = ui:getGrid('grid1')
if not grid then
    ui:warn('未找到表格 grid1')
    return
end

grid:setHelp(rows)
print(selected:toString())
print(copied:toString())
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

`CSelectHelp.addFieldMult`, `CSelectHelp.addStringLine3`, `CSelectHelp.addkv`, `CSelectHelp.sort`, `CSelectHelp.lookup`, `CSelectHelp.copyLine`, `CSelectHelp.toString`, `CLuaGridUtil.setHelp`
