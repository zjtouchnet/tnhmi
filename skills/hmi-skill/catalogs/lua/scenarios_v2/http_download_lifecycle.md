# 有界、可续传的文件下载

从配置的测试端点下载到专用目标文件；显式确认写入，检查传输、HTTP 状态和最终文件提交。

## 适用条件与选择建议

需要将测试服务提供的文件下载到用户明确指定的专用目标。文件传输可能很慢，因此先在界面线程确认，再到 worker 中下载。

## 设计器准备

准备 download_button、status_text、network_enabled、download_enabled、download_url、download_target。目标必须是允许写入或替换的专用文件。

## 完整脚本

```lua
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
```

## 事件挂接

下载开关、URL 和目标路径都缺一不可。点击后提示目标可能被替换；确认后启动 worker。传输最大 50 MiB，总超时 60 秒、连接超时 5 秒，并启用续传。

## 正常、空结果和错误结果

成功必须同时满足 transportOk、ok 和 downloadComplete。文件先写入临时文件，完整的 2xx 响应后才提交目标。resume=true 时失败后可能保留 .part/.meta 供后续续传。

## 常见错误与排查

nil,error 表示请求准备失败或发送前取消；传输错误和 HTTP 非 2xx 仍由 CIntent 报告。路径必须是允许写入/替换的专用目标。检查 downloadComplete，不要用 getBody 判断文件是否保存。关闭客户端；不要把续传临时文件当作正式文件。

## 限制与安全边界

- 示例未写入真实端点或机器路径。
- 需要 network_enabled=1、download_enabled=1、已配置 URL/目标文件和用户确认。
- 续传失败后可能留下临时部分文件。

## 相关 API

`CTNHttpUtil.download`, `CTNHttpUtil.close`, `CUILuaUtil.msgConfirm`, `CUILuaUtil.run`, `CUILuaUtil.isThreadRunning`
