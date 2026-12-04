# Validate Rows and Save Grid Changes as One Batch

Submit editable grid rows as one batch only after every row passes validation.

## When to Use

Submit editable grid rows as one batch only after every row passes validation.

## Designer Preparation

Prepare grid1 with code, name, and qty; validate against a test table.

## Complete Script

```lua
function save_all_rows()
    local grid = ui:getGrid('grid1')
    if not grid then
        ui:warn('未找到 grid1')
        return
    end
    local batch = CSQLBatchStringHelp()
    for row = 0, grid:rowCount() - 1 do
        local code = grid:getValue(row, 'code')
        local name = grid:getValue(row, 'name')
        local qty = tonumber(grid:getValue(row, 'qty'))
        if code == '' or name == '' or not qty or qty < 0 then
            ui:warn('第 ' .. (row + 1) .. ' 行数据无效')
            return
        end
        local parameter = CParamString()
        parameter:add(name)
        parameter:add(tostring(qty))
        parameter:add(code)
        batch:inSQL('UPDATE demo_record SET name=:name<char[100]>,qty=:qty<double> WHERE code=:code<char[52]>', parameter:toString())
    end
    if not ui:msgConfirm('批量保存', '确认保存全部有效行？') then
        return
    end
    local error_text = CTNString()
    if not db:execSQLBatch(batch:toAllSQL(), error_text) then
        ui:warn(error_text:get())
        return
    end
    ui:tip('批量保存完成')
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

`CUILuaUtil.getGrid`, `CUILuaUtil.msgConfirm`, `CUILuaUtil.tip`, `CUILuaUtil.warn`, `CLuaGridUtil.rowCount`, `CLuaGridUtil.getValue`, `CSQLBatchStringHelp.inSQL`, `CSQLBatchStringHelp.toAllSQL`, `CParamString.add`, `CParamString.toString`, `LuaICE.execSQLBatch`, `CTNString.get`
