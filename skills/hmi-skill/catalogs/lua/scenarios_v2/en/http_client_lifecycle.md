# HTTP Request, Result Layers, and Client Cleanup

Use a read-only test endpoint to show synchronous HTTP semantics, timeouts, redirects, optional authentication, error classes, and cleanup.

## When to Use

A page action needs a read-only test endpoint and may wait on the network. Put the blocking request in a ui:run worker and construct CTNHttpUtil inside that worker.

## Designer Preparation

Prepare http_read_button, status_text, and the network_enabled and service_url settings. For optional Basic authentication, also configure http_auth_enabled, http_user, and http_password.

## Complete Script

```lua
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
```

## Event Wiring

On http_read_button, check the opt-in and endpoint before starting one background task. The worker sets total/connect timeouts and a response-size limit, allows a bounded number of redirects while rejecting cross-origin redirects, and enables optional Basic credentials only for HTTPS.

## Results

Preparation errors or cancellation before sending return nil,error; an executed request returns CIntent. Check transportOk, then ok/statusCode. code is 1 only when transport succeeds and the HTTP status is 2xx. Use getBody for the body and count its bytes, then close the client.

## Common Problems

HTTP 4xx/5xx is a CIntent with statusCode and errorKind=http, not nil,error. Inspect transportOk, errorKind, and error for DNS, connection, TLS, timeout, or cancellation failures. Cross-origin redirects are rejected by default; if explicitly allowed, credentials, client certificates, cookies, and private headers are still stripped. Worker cancellation is cooperative, and a sent request may already have caused remote effects.

## Limits and Safety

- Lua request calls are synchronous; use ui:run for slow network work.
- Create each CTNHttpUtil instance on the worker thread that will use it.
- Default total/connect timeouts are 120000/10000 ms; this example uses 3000/1000 ms.
- Basic credentials are read from project settings and are enabled only for an HTTPS test endpoint.

## Related APIs

`CTNHttpUtil.get`, `CTNHttpUtil.setTimeout`, `CTNHttpUtil.setMaxResponseSize`, `CTNHttpUtil.enableFollowRedirect`, `CTNHttpUtil.allowCrossOriginRedirect`, `CTNHttpUtil.setAuth`, `CTNHttpUtil.getBody`, `CTNHttpUtil.close`, `CUILuaUtil.run`, `CUILuaUtil.isThreadRunning`
