local taskCode = 'http_download'

function startHttpDownload()
    if ui:getSetting('network_enabled') ~= '1'
        or ui:getSetting('download_enabled') ~= '1' then
        ui:warn('Network downloads are not enabled')
        return
    end
    if ui:getSetting('download_url') == '' or ui:getSetting('download_target') == '' then
        ui:warn('Configure the download endpoint and a dedicated target file')
        return
    end
    if not ui:msgConfirm('Download confirmation', 'This may write or replace the configured target file. Continue?') then
        return
    end
    if ui:isThreadRunning(taskCode) then
        ui:tip('The download task is already running')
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

        local url = ui:getSetting('download_url')
        local target = ui:getSetting('download_target')
        if url == '' or target == '' then
            stopWith('download settings are incomplete')
            return
        end
        local response, requestError = http:download(url, target, {
            timeoutMs = 60000,
            connectTimeoutMs = 5000,
            maxDownloadBytes = 52428800,
            resume = true
        })
        if not response then
            print('download was not sent: ' .. tostring(requestError))
        elseif not response:getBool('transportOk') then
            print('download transport ' .. response:get('errorKind') .. ': ' .. response:get('error'))
        elseif not response:getBool('ok') then
            print('download HTTP ' .. response:getInt('statusCode') .. ': ' .. response:get('error'))
        elseif not response:getBool('downloadComplete') then
            print('download response was not committed to the target file')
        else
            print('download complete; status=' .. response:getInt('statusCode'))
        end
        closeClient()
    ]]
    local finished = [[ui:set('status_text', 'Download task finished; inspect the Lua log')]]
    local acceptedTask = ui:run(worker, finished, taskCode)
    if acceptedTask == '' then
        ui:warn('The download background task did not start')
        return
    end
    ui:set('status_text', 'Download task started')
end

ui:setClickEvent('download_button', 'startHttpDownload')
