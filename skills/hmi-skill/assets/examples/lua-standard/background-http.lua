-- Required controls: http_button, status_text. No duplicate V2 HTTP action.
-- Configure service_url and network_enabled=1 before using this example.
-- The shared result has one writer; the GUI reads it only after worker completion.
function onClickhttp_button()
    local taskCode = 'http_demo_task'
    if ui:isThreadRunning(taskCode) then ui:tip('请求正在处理') return end
    if type(CTNHttpUtil) ~= 'table' then ui:warn('当前运行器未发布新版HTTP接口') return end
    local url = ui:getSetting('service_url')
    if ui:getSetting('network_enabled') ~= '1' or url == '' then
        ui:warn('请先配置并启用服务地址')
        return
    end
    ui:set('status_text', '正在请求')
    local worker = 'local url = ' .. string.format('%q', url) .. '\n' .. [[
        local http = CTNHttpUtil() -- Created on this worker, never on the GUI thread.
        local configured, configError = http:setTimeout(5000, 1000)
        if not configured then
            http_demo_result = '配置失败：' .. tostring(configError)
            http:close()
            return
        end
        http:setMaxResponseSize(1048576)
        if ui:allThreadStop() then http:close() return end
        local response, preparationError = http:get(url)
        if not response then
            http_demo_result = '请求未完成：' .. tostring(preparationError)
        elseif not response:getBool('transportOk') then
            http_demo_result = '连接或传输未完成'
        elseif not response:getBool('ok') then
            http_demo_result = 'HTTP失败，状态码：' .. response:getInt('statusCode')
        else
            http_demo_result = '成功：' .. http:getBody(response):sub(1, 200)
        end
        http:close()
    ]]
    local finish = [[ui:set('status_text', http_demo_result or '请求已结束')]]
    if ui:run(worker, finish, taskCode) == '' then
        ui:set('status_text', '请求任务未启动')
    end
end
