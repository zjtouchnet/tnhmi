# Correct CSelectHelpLock Use Across Threads

Use the thread-safe container for shared structured data.

## When to Use

Use the thread-safe container for shared structured data.

## Designer Preparation

Use only for cross-task sharing; keep CSelectHelp for normal page data.

## Complete Script

```lua
local sharedRows = CSelectHelpLock()
sharedRows:addFieldMult('code,state')

function start_shared_worker()
    local worker = [[
        sharedRows:addStringLine2('A001', '运行')
    ]]
    local finished = [[
        ui:set('status_text', '共享数据行数：' .. sharedRows:size())
    ]]
    ui:run(worker, finished, 'shared_rows_task')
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

`CSelectHelpLock.addFieldMult`, `CSelectHelpLock.addStringLine2`, `CSelectHelpLock.size`, `CUILuaUtil.run`, `CUILuaUtil.set`
