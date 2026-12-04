# Video File Playback, Pause, Seek, and Stop

Bind CTNLuaPlayer to an existing video control, operate playback with a project file, and read errors. Confirm backend support on the target platform.

## When to Use

A page needs to operate an existing video control. The Lua helper does not own the control; file path and operations must match its configuration and target backend.

## Designer Preparation

Prepare video1, status_text, seek_seconds, and the open_video, pause_video, resume_video, stop_video, and seek_video buttons. video_file must point to a test clip inside the project. RK3506 camera-only builds do not support file playback.

## Complete Script

```lua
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
```

## Event Wiring

After binding video1, the Open button reads a project-relative path from settings and calls setFile (which switches to file mode and starts playback immediately). Bind pause, resume, stop, and seek to buttons; read lastError immediately after failure.

## Results

A valid binding exposes playback state and position. A successful setFile means the command started, not that the backend, decoder, and file will continue working. Check lastError or the control failure state for later playback failures.

## Common Problems

The helper and player methods require the GUI thread; the QPointer binding becomes invalid when the control is destroyed. seek applies only to seekable file sources. RK3506 camera-only builds reject setFile. There is no separate CTNLuaAudio or CTNLuaCamera Lua class; video audio is handled by the video control backend.

## Limits and Safety

- Use a project-contained test clip and a backend that supports file playback.
- File playback is unsupported in the RK3506 camera-only build.
- A successful Lua call is not device/media-backend acceptance.

## Related APIs

`CTNLuaPlayer.setWnd`, `CTNLuaPlayer.setFile`, `CTNLuaPlayer.pause`, `CTNLuaPlayer.play`, `CTNLuaPlayer.stop`, `CTNLuaPlayer.seek`, `CTNLuaPlayer.lastError`, `CUILuaUtil.setClickEvent`, `CUILuaUtil.getSetting`
