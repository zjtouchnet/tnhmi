# TCP Device Request, Timeout, and Response Handling

Use only test endpoints from settings and close the connection on every failure path.

## When to Use

Use only test endpoints from settings and close the connection on every failure path.

## Designer Preparation

Configure tcp_host and tcp_port; prepare request_text and response_text.

## Complete Script

```lua
function request_device()
    local allow_network = false
    if not allow_network then
        ui:warn('网络安全开关未打开')
        return
    end
    local client = CTNLuaTcpClient()
    local host = ui:getSetting('tcp_host')
    local port = tonumber(ui:getSetting('tcp_port'))
    if host == '' or not port then
        ui:warn('TCP 端点无效')
        return
    end
    client:setServer(port, host)
    if not client:login() then
        ui:warn('TCP 连接失败')
        return
    end
    local sent = client:sendMsg(ui:get('request_text'))
    if sent <= 0 then
        client:logout()
        ui:warn('TCP 发送失败')
        return
    end
    local response = CTNString()
    local received = client:recvMsgTimeout(response, 3000)
    client:logout()
    if received <= 0 then
        ui:warn('TCP 接收超时')
        return
    end
    ui:set('response_text', response:get())
end
```

## Event Wiring

Bind the named functions to page load, button, timer, or close events as described above. Do not run polling loops on the GUI thread.

## Results

- The operation completes and the UI/status is updated.
- Empty data is handled without indexing a missing row.
- Errors are displayed and subsequent writes or UI updates stop.

## Common Problems

Check control IDs, settings, return values, and luaError/lastError. Keep write switches disabled until the target is verified.

## Related APIs

`CUILuaUtil.getSetting`, `CUILuaUtil.get`, `CUILuaUtil.set`, `CUILuaUtil.warn`, `CTNLuaTcpClient.setServer`, `CTNLuaTcpClient.login`, `CTNLuaTcpClient.sendMsg`, `CTNLuaTcpClient.recvMsgTimeout`, `CTNLuaTcpClient.logout`, `CTNString.get`
