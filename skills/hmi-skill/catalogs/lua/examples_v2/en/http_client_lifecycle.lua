local taskCode = 'http_read'

function startHttpRead()
    if ui:getSetting('network_enabled') ~= '1' then
        ui:tip('Network access is not enabled')
        return
    end
    if ui:getSetting('service_url') == '' then
        ui:warn('Configure a read-only test endpoint first')
        return
    end
    if ui:isThreadRunning(taskCode) then
        ui:tip('The HTTP task is already running')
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
    local finished = [[ui:set('status_text', 'HTTP task finished; inspect the Lua log')]]
    local acceptedTask = ui:run(worker, finished, taskCode)
    if acceptedTask == '' then
        ui:warn('The HTTP background task did not start')
        return
    end
    ui:set('status_text', 'HTTP request started')
end

ui:setClickEvent('http_read_button', 'startHttpRead')
