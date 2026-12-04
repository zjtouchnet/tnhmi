local taskCode = 'http_download'

function startHttpDownload()
    if ui:getSetting('network_enabled') ~= '1'
        or ui:getSetting('download_enabled') ~= '1' then
        ui:warn('网络下载未启用')
        return
    end
    if ui:getSetting('download_url') == '' or ui:getSetting('download_target') == '' then
        ui:warn('请配置下载端点和专用目标文件')
        return
    end
    if not ui:msgConfirm('下载确认', '将写入或替换项目设置中的目标文件，是否继续？') then
        return
    end
    if ui:isThreadRunning(taskCode) then
        ui:tip('下载任务正在运行')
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
    local finished = [[ui:set('status_text', '下载任务结束；请查看 Lua 日志')]]
    local acceptedTask = ui:run(worker, finished, taskCode)
    if acceptedTask == '' then
        ui:warn('下载后台任务未启动')
        return
    end
    ui:set('status_text', '下载任务已启动')
end

ui:setClickEvent('download_button', 'startHttpDownload')
