# Combined Filters, Parameterized Query, and Result State

Query list pages by code, state, and date with separate empty and error states.

## When to Use

Query list pages by code, state, and date with separate empty and error states.

## Designer Preparation

Prepare code_filter, state_filter, date_filter, grid1, and status_text.

## Complete Script

```lua
function query_records()
    local parameter = CParamString()
    parameter:add(ui:get('code_filter'))
    parameter:add(ui:get('state_filter'))
    parameter:add(ui:get('date_filter'))
    local rows = CSelectHelp()
    local sql = 'SELECT code,name,state FROM demo_record WHERE code LIKE :code<char[52]> AND state=:state<char[20]> AND work_date=:work_date<char[10]>'
    local count = db:select(sql, parameter:toString(), rows)
    if count < 0 then
        ui:warn(db:error())
        return
    end
    ui:getGrid('grid1'):setHelp(rows)
    ui:set('status_text', count == 0 and '没有符合条件的数据' or '共 ' .. count .. ' 行')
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

`CUILuaUtil.get`, `CUILuaUtil.getGrid`, `CUILuaUtil.set`, `CParamString.add`, `CParamString.toString`, `LuaICE.select`, `LuaICE.error`, `CLuaGridUtil.setHelp`
