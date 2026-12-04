# Long Report with Busy State, Background Work, and Cleanup

Run a bounded read-only report in worker batches. allThreadStop is a cooperative worker query and does not cancel a task; the runtime cancels it when the page closes.

## When to Use

Use a paginated report template for long datasets. Prepare complete data before output; updating labels in a loop is not pagination.

## Designer Preparation

Prepare report_grid and status_text, then bind start_report to the report button. Use status_text as a nonmodal busy indicator so the page can still close. Use a stable task id to prevent duplicate work and check allThreadStop between worker batches. Page close triggers runtime cancellation; do not add a fake cancel button that invokes allThreadStop.

## Complete Script

```lua
local task_code = 'demo_long_report'

function start_report()
    if ui:isThreadRunning(task_code) then
        ui:tip('报表正在生成')
        return
    end
    ui:set('status_text', '正在生成报表')
    local worker = [[
        local processed = 0
        for batch = 1, 100 do
            if ui:allThreadStop() then return end
            processed = processed + batch
        end
        print('只读报表处理完成：' .. processed)
    ]]
    local finish = [[ui:set('status_text', '报表生成完成')]]
    local acceptedTask = ui:run(worker, finish, task_code)
    if acceptedTask == '' then
        ui:set('status_text', '报表任务未启动')
        ui:warn('报表任务未启动')
    end
end
```

## Event Wiring

Set status_text to a busy message and start ui:run. The worker performs bounded read-only work; the finish script updates status on the GUI thread. finishLuaScript is not guaranteed after cancellation.

## Results

On completion, clear the busy state. The page remains closeable, and closing it cancels any task that is still running.

## Common Problems

allThreadStop checks cancellation from the worker; it does not request cancellation. Calling it on the UI thread does not stop the report. Do not block page close with a modal waiting dialog. Any real database call must have a timeout and must not run synchronously on the GUI thread.

## Related APIs

`CUILuaUtil.isThreadRunning`, `CUILuaUtil.run`, `CUILuaUtil.allThreadStop`, `CUILuaUtil.set`
