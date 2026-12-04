# 耗时报表的等待提示、后台执行和关闭清理

在后台分批执行有界只读报表；allThreadStop 只供 worker 协作检查，页面关闭时 runtime 自动取消任务。

## 适用条件与选择建议

在后台分批执行有界只读报表；allThreadStop 只供 worker 协作检查，页面关闭时 runtime 自动取消任务。

## 设计器准备

准备 report_grid、status_text，把 start_report 绑定到报表按钮。用 status_text 显示处理中，避免阻塞操作的模态等待框。稳定任务编号用于防重复；耗时批次之间在 worker 中检查 allThreadStop。页面关闭触发 runtime 取消，不提供调用 allThreadStop 的假取消按钮。

## 完整脚本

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

## 事件挂接

点击后用 status_text 显示处理中并调用 ui:run；后台只做有界只读计算；完成脚本在 GUI 线程更新状态。取消后 finishLuaScript 不保证执行。

## 正常、空结果和错误结果

报表完成后清除处理中状态；页面仍可关闭，关闭时 runtime 取消仍在运行的任务。

## 常见错误与排查

allThreadStop 在 worker 内查询取消状态，不会发出取消请求；UI 线程调用它不会停止报表。不要用模态等待框阻塞页面关闭。实际数据库调用必须有超时，不能在 GUI 线程同步执行。

## 相关 API

`CUILuaUtil.isThreadRunning`, `CUILuaUtil.run`, `CUILuaUtil.allThreadStop`, `CUILuaUtil.set`
