local player = CTNLuaPlayer()
if not player:setWnd(ui:getDialogName(), 'video1') then
    ui:warn(player:lastError())
    return
end

function openVideo()
    local path = ui:getSetting('video_file')
    if path == '' then
        ui:tip('Configure a video file inside the HMI project')
        return
    end
    -- setFile switches to file mode and starts playback immediately.
    if not player:setFile(path) then
        ui:warn(player:lastError())
        return
    end
    ui:set('status_text', 'Video opened')
end

function pauseVideo()
    if not player:pause() then
        ui:warn(player:lastError())
        return
    end
end

function resumeVideo()
    if not player:play() then
        ui:warn(player:lastError())
        return
    end
end

function stopVideo()
    if not player:stop() then
        ui:warn(player:lastError())
        return
    end
end

function seekVideo()
    local seconds = tonumber(ui:get('seek_seconds'))
    if not seconds then
        ui:tip('Enter a time in seconds')
        return
    end
    if not player:seek(seconds) then
        ui:warn(player:lastError())
        return
    end
end

ui:setClickEvent('open_video', 'openVideo')
ui:setClickEvent('pause_video', 'pauseVideo')
ui:setClickEvent('resume_video', 'resumeVideo')
ui:setClickEvent('stop_video', 'stopVideo')
ui:setClickEvent('seek_video', 'seekVideo')
