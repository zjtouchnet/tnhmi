local taskCode = 'http_read'

function startHttpRead()
    if ui:getSetting('network_enabled') ~= '1' then
        ui:tip('网络请求尚未启用')
        return
    end
    if ui:getSetting('service_url') == '' then
        ui:warn('请先配置只读测试端点')
        return
    end
    if ui:isThreadRunning(taskCode) then
        ui:tip('HTTP 任务正在运行')
        return
    end

    local worker = [[
        local http = CTNHttpUtil()
        local function closeClient()
            local closed, closeError = http:close()
            if not closed then print('HTTP close failed: ' .. tostring(closeError)) end
        end
        local function stopWith(message)
            print(message)
            closeClient()
        end

        local url = ui:getSetting('service_url')
        if url == '' then
            stopWith('service_url is empty')
            return
        end

        local ok, err = http:setTimeout(3000, 1000)
        if not ok then
            stopWith('timeout setup failed: ' .. tostring(err))
            return
        end
        ok, err = http:setMaxResponseSize(1048576)
        if not ok then
            stopWith('response limit setup failed: ' .. tostring(err))
            return
        end
        ok, err = http:enableFollowRedirect(true, 3)
        if not ok then
            stopWith('redirect setup failed: ' .. tostring(err))
            return
        end
        ok, err = http:allowCrossOriginRedirect(false)
        if not ok then
            stopWith('origin policy setup failed: ' .. tostring(err))
            return
        end

        if ui:getSetting('http_auth_enabled') == '1' then
            if url:sub(1, 8):lower() ~= 'https://' then
                stopWith('refusing to send configured Basic credentials over non-HTTPS')
                return
            end
            ok, err = http:setAuth('basic', ui:getSetting('http_user'), ui:getSetting('http_password'))
            if not ok then
                stopWith('authentication setup failed: ' .. tostring(err))
                return
            end
        end

        local response, requestError = http:get(url)
        if not response then
            print('request was not sent: ' .. tostring(requestError))
        elseif not response:getBool('transportOk') then
            print('transport ' .. response:get('errorKind') .. ': ' .. response:get('error'))
        elseif not response:getBool('ok') then
            print('HTTP ' .. response:getInt('statusCode') .. ': ' .. response:get('error'))
        else
            local body = http:getBody(response)
            print('HTTP ' .. response:getInt('statusCode') .. ', body bytes=' .. #body)
        end
        closeClient()
    ]]
    local finished = [[ui:set('status_text', 'HTTP 任务结束；请查看 Lua 日志')]]
    local acceptedTask = ui:run(worker, finished, taskCode)
    if acceptedTask == '' then
        ui:warn('HTTP 后台任务未启动')
        return
    end
    ui:set('status_text', 'HTTP 请求已启动')
end

ui:setClickEvent('http_read_button', 'startHttpRead')
