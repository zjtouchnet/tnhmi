# Logging, Exception Handling, Return Checks, and Diagnostics

Create one error boundary for page scripts.

## When to Use

Create one error boundary for page scripts.

## Designer Preparation

Prepare status_text and bind safe_refresh to a button or timer.

## Complete Script

```lua
local function refresh()
    local grid = ui:getGrid('grid1')
    if not grid then
        error('未找到表格 grid1')
    end

    local rows = CSelectHelp()
    local count = db:select('SELECT code,name FROM demo_record', '', rows)
    if count < 0 then
        error(db:error())
    end

    grid:setHelp(rows)
    return count
end

function safe_refresh()
    local ok, result = xpcall(refresh, debug.traceback)
    if not ok then
        cutil:log(TN_ERR, result)
        ui:warn(result)
        return
    end

    ui:set('status_text', '刷新完成：' .. result .. ' 行')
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

`LuaICE.select`, `LuaICE.error`, `cutil.log`, `debug.traceback`, `CUILuaUtil.warn`, `CLuaGridUtil.setHelp`
