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
