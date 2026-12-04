# Timers, Background Tasks, Cancel, and GUI Callback

Run bounded work on a worker thread. allThreadStop is a cooperative query inside the worker; calling it from the UI does not cancel a task. The runtime marks tasks cancelled when the page closes.

## When to Use

Use a background task for slow computation or synchronous I/O. Keep GUI updates in the completion callback and respect object thread affinity.

## Designer Preparation

Prepare status_text and bind start_refresh to the refresh button. Use a stable task id and isThreadRunning to prevent duplicate work. Check allThreadStop inside each bounded worker step; the runtime cancels the task on page close. Do not add a UI cancel handler that only calls the query.

## Complete Script

```lua
local taskCode = 'refresh_task'

function start_refresh()
    if ui:isThreadRunning(taskCode) then
        ui:tip('刷新任务正在运行')
        return
    end

    local worker = [[
        local total = 0
        for index = 1, 10 do
            if ui:allThreadStop() then return end
            total = total + index
        end
        print('后台计算结果：' .. total)
    ]]
    local finished = [[
        ui:set('status_text', '刷新完成')
    ]]
    local acceptedTask = ui:run(worker, finished, taskCode)
    if acceptedTask == '' then ui:set('status_text', '后台任务未启动') end
end
ui:setClickEvent('refresh_button', 'start_refresh')
```

## Event Wiring

If the task is already running, return. Keep pure calculation in the worker and update status only in finishLuaScript on the GUI thread. allThreadStop is checked in the worker context; it is not a stop command.

## Results

The UI remains responsive and shows the result on success. Page close marks the task cancelled; a cancelled task is not guaranteed to run finishLuaScript.

## Common Problems

Do not access widgets or mutate shared globals in the worker. From the UI thread, allThreadStop only reports whether the page closed and does not stop work; do not present it as user cancellation. Native I/O still needs its own timeout.

## Related APIs

`CUILuaUtil.run`, `CUILuaUtil.isThreadRunning`, `CUILuaUtil.allThreadStop`, `CUILuaUtil.set`, `CUILuaUtil.setClickEvent`
