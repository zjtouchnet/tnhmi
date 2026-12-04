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
