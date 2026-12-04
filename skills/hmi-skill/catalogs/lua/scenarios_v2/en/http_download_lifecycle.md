# Bounded, Resumable File Download

Download from a configured test endpoint to a dedicated target; confirm the write and check transport, HTTP status, and final file commit.

## When to Use

A test service must provide a file for a dedicated target selected by the user. Transfer may be slow, so confirm on the GUI thread and download in a worker.

## Designer Preparation

Prepare download_button, status_text, network_enabled, download_enabled, download_url, and download_target. The target must be a dedicated file that may be written or replaced.

## Complete Script

```lua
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
```

## Event Wiring

The download opt-in, URL, and target path are all required. Prompt that the target may be replaced; only then start the worker. The transfer is limited to 50 MiB with 60-second total and 5-second connect timeouts, and resume is enabled.

## Results

Success requires transportOk, ok, and downloadComplete. Data is written to temporary files and the target is committed only after a complete 2xx response. With resume=true, a failed transfer may retain .part/.meta files for a later resume.

## Common Problems

nil,error means request preparation failed or cancellation happened before sending; transfer failures and non-2xx HTTP responses are reported in CIntent. Use only a dedicated target that may be written or replaced. Check downloadComplete; getBody does not tell whether the file was saved. Close the client and do not treat resume temporary files as the final file.

## Limits and Safety

- No endpoint or machine path is embedded.
- The example requires network_enabled=1, download_enabled=1, a configured URL and target, and user confirmation.
- A resumed partial download may remain in temporary files after failure.

## Related APIs

`CTNHttpUtil.download`, `CTNHttpUtil.close`, `CUILuaUtil.msgConfirm`, `CUILuaUtil.run`, `CUILuaUtil.isThreadRunning`
