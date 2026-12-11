# Browser Handshake, Callback, and Three-Value Messages

Exchange key, value1, and value2 between a trusted page and a Lua callback through CTNLuaWeb and Qt WebChannel.

## When to Use

A trusted page and page Lua need bidirectional messages over the existing Qt WebChannel. This is not an HTTP client.

## Designer Preparation

Prepare a native `web` control and `txtValue` on the current page. Look up the `web` contract with `hmi_capability_query`. Save `source` and `webBridge` in the native properties, then bind Lua to the returned control ID. The web page must provide a trusted Qt `qwebchannel.js`, connect `emitSignalToWeb`, and then send `__tn_ready`.

```json
{"webBridge":{"requireReady":true,"allowedKeys":["query"]}}
```

`allowedKeys` lists incoming business messages. The runtime handles the handshake. The configured source origin is already trusted. Set `webBridge.allowedOrigins` only for additional exact trusted HTTP or HTTPS origins, including their ports when needed. Read back the saved settings and confirm receipt from the real page.

## Complete Script

```lua
local web = CTNLuaWeb()
web:setWnd(ui:getDialogName(), 'web1')
local bindError = ui:luaError()
if bindError ~= '' then
    ui:warn(bindError)
    return
end

function onBrowserMessage(cid, key, value1, value2)
    if key ~= 'query' then return end
    local payload = CIntent()
    payload:set('value', ui:get('txtValue'))
    web:sendValue('data', payload:toJson(), '')
    local sendError = ui:luaError()
    if sendError ~= '' then ui:warn(sendError) end
end

-- Connect the browser signal before the page sends __tn_ready.
ui:setClickEvent('web1', 'onBrowserMessage')
```

## Event Wiring

Bind web1 on the current page and register a Lua function name. The page loads same-origin qwebchannel.js, obtains qt_object_id, connects emitSignalToWeb, and only then sends __tn_ready. It can then send query; Lua reads txtValue and returns JSON in a data message.

## Results

In strict handshake mode, Lua messages sent before readiness are queued. Read readiness and delivery state from webBridgeReady, webBridgeQueueDepth, and the other webBridge properties. sendValue returns nil and does not prove that the page processed the message.

## Common Problems

CTNLuaWeb operations require the GUI script thread. Cross-origin pages do not automatically receive bridge access. Message size, queue, rate, and wait time are bounded; there are no automatic retries. __tn_result confirms Lua callback execution, not PLC or other business success; business acknowledgement from web to Lua must be designed separately.

## Limits and Safety

- Preserve the existing qt_object_id and key/value1/value2 signal contract.
- Maximum message size is 64 KiB; up to 64 queued/pending messages; inbound rate is 100 messages per second; timeout is 10 seconds.

## Related APIs

`CTNLuaWeb.setWnd`, `CTNLuaWeb.sendValue`, `CUILuaUtil.setClickEvent`, `CUILuaUtil.luaError`, `CUILuaUtil.getProp`, `CIntent.set`, `CIntent.toJson`
