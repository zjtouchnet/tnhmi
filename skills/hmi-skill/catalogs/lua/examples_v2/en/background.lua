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
