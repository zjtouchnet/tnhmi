# Load Detail Rows from the Selected Master Row

Refresh a detail grid by key whenever the selected master row changes.

## When to Use

Refresh a detail grid by key whenever the selected master row changes.

## Designer Preparation

Prepare master_grid and detail_grid; master rows contain id and code.

## Complete Script

```lua
function load_detail()
    local master = ui:getGrid('master_grid')
    local detail = ui:getGrid('detail_grid')
    if not master or not detail then
        ui:warn('未找到主表或明细表')
        return
    end
    local row = master:getSelectedRow()
    if row < 0 then
        detail:deleteAllRow()
        return
    end
    local parameter = CParamString()
    parameter:add(master:getValue(row, 'id'))
    local rows = CSelectHelp()
    local count = db:select('SELECT item_code,item_name,qty FROM demo_detail WHERE master_id=:id<char[52]>', parameter:toString(), rows)
    if count < 0 then
        ui:warn(db:error())
        return
    end
    detail:setHelp(rows)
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

`CUILuaUtil.getGrid`, `CLuaGridUtil.getSelectedRow`, `CLuaGridUtil.getValue`, `CLuaGridUtil.deleteAllRow`, `CLuaGridUtil.setHelp`, `CParamString.add`, `CParamString.toString`, `LuaICE.select`, `LuaICE.error`
