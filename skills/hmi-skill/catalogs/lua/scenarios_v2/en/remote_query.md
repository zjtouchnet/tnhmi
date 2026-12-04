# Remote Parameterized Query and Empty/Error Handling

Run read-only queries without concatenating input.

## When to Use

Run read-only queries without concatenating input.

## Designer Preparation

Configure remote DB and prepare cm1, grid1, status_text.

## Complete Script

```lua
if not db:isLogin() and not db:login() then
    ui:warn('远程数据库连接失败：' .. db:error())
    return
end

local rows = CSelectHelp()
local sql = 'SELECT code,name,state FROM demo_record WHERE code=:code<char[52]>'
local parameter = CParamString()
parameter:add(ui:get('cm1'))

local count = db:select(sql, parameter:toString(), rows)
local grid = ui:getGrid('grid1')
if not grid then
    ui:warn('未找到表格 grid1')
    return
end

if count < 0 then
    ui:warn('查询失败：' .. db:error())
    return
end

if count == 0 then
    grid:deleteAllRow()
    ui:tip('没有符合条件的数据')
    return
end

grid:setHelp(rows)
ui:set('status_text', '查询成功：' .. count .. ' 行')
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

`LuaICE.isLogin`, `LuaICE.login`, `LuaICE.select`, `LuaICE.error`, `CParamString.add`, `CLuaGridUtil.deleteAllRow`, `CLuaGridUtil.setHelp`
