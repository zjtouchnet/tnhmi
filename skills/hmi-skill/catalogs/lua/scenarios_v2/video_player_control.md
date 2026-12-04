# 视频文件播放、暂停、定位与停止

CTNLuaPlayer 绑定现有 video 控件，通过项目文件路径操作播放器并读取错误；实际后端能力按目标平台确认。

## 适用条件与选择建议

页面要操作一个已经放置的视频控件；播放器对象不拥有控件，路径和操作需与该控件配置及目标平台后端匹配。

## 设计器准备

准备 video1、status_text、seek_seconds 和 open_video、pause_video、resume_video、stop_video、seek_video 按钮；video_file 指向项目目录内的测试视频。RK3506 camera-only 构建不支持文件播放。

## 完整脚本

```lua
local player = CTNLuaPlayer()
if not player:setWnd(ui:getDialogName(), 'video1') then
    ui:warn(player:lastError())
    return
end

function openVideo()
    local path = ui:getSetting('video_file')
    if path == '' then
        ui:tip('请配置项目内的视频文件')
        return
    end
    -- setFile switches to file mode and starts playback immediately.
    if not player:setFile(path) then
        ui:warn(player:lastError())
        return
    end
    ui:set('status_text', '视频已打开')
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
        ui:tip('请输入秒数')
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

## 事件挂接

绑定 video1 后，打开按钮从项目设置读取相对路径并调用 setFile（它会切到 file 模式并立即开始）。暂停、继续、停止和定位分别绑定按钮；每次失败立即读取 lastError。

## 正常、空结果和错误结果

有效绑定时读取播放状态和时间；setFile 成功表示命令已启动，不代表后端/解码/文件都能持续工作。稍后的异步播放故障通过 lastError 或控件错误状态查看。

## 常见错误与排查

helper 和播放器方法要求 GUI 线程；控件销毁后 QPointer 绑定失效。seek 只适用于可定位的文件源。RK3506 camera-only 构建拒绝 setFile；没有独立的 CTNLuaAudio 或 CTNLuaCamera Lua 类，视频声音由视频控件后端处理。

## 限制与安全边界

- 使用项目内测试视频，并确认目标后端支持文件播放。
- RK3506 camera-only 构建不支持文件播放。
- Lua 调用成功不等于设备或媒体后端验收通过。

## 相关 API

`CTNLuaPlayer.setWnd`, `CTNLuaPlayer.setFile`, `CTNLuaPlayer.pause`, `CTNLuaPlayer.play`, `CTNLuaPlayer.stop`, `CTNLuaPlayer.seek`, `CTNLuaPlayer.lastError`, `CUILuaUtil.setClickEvent`, `CUILuaUtil.getSetting`
