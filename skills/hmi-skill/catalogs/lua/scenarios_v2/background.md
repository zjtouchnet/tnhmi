# 页面定时器、后台任务、取消和 GUI 回调

将有界计算放到后台任务；allThreadStop 只在 worker 内协作检查，UI 调用它不会取消任务。页面关闭时 runtime 自动标记任务取消。

## 适用条件与选择建议

将有界计算放到后台任务；allThreadStop 只在 worker 内协作检查，UI 调用它不会取消任务。页面关闭时 runtime 自动标记任务取消。

## 设计器准备

准备 status_text 和 refresh_button；脚本末尾用 setClickEvent 显式登记 start_refresh。用稳定任务编号防重复；worker 查询 allThreadStop；不添加假取消回调。

## 完整脚本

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

## 事件挂接

点击刷新时若同一任务仍运行就返回；纯计算放在 worker；只有 finishLuaScript 回到 GUI 线程更新状态。allThreadStop 必须在 worker 执行上下文查询，不是停止命令。

## 正常、空结果和错误结果

运行时界面仍可响应；完成时显示结果。页面关闭会标记任务取消；已取消任务不保证运行 finishLuaScript。

## 常见错误与排查

不要在 worker 中访问控件或共享可变全局对象。allThreadStop 从 UI 线程调用只报告页面关闭状态，不会停止任务；不使用它伪装用户取消。长时间原生 I/O 仍须设置自身超时。

## 相关 API

`CUILuaUtil.run`, `CUILuaUtil.isThreadRunning`, `CUILuaUtil.allThreadStop`, `CUILuaUtil.set`, `CUILuaUtil.setClickEvent`
