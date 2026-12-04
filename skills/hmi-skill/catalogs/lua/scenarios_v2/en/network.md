# HTTP, TCP, FTP, Redis, and Serial Operations

Read endpoints from settings, use timeouts, and keep network disabled by default.

## When to Use

Read endpoints from settings, use timeouts, and keep network disabled by default.

## Designer Preparation

Configure service_url, tcp_host, ftp_host, redis_host, serial_port against test services.

## Complete Script

```lua
local allowNetwork = false
if not allowNetwork then
    ui:warn('网络安全开关未打开')
    return
end

local url = ui:getSetting('service_url')
local body = CTNString()
if url == '' or not cutil:httpGet(url, body, 3000) then
    ui:warn('HTTP 请求失败')
    return
end
print(body:get())

local redis = CTNRedisClient()
redis:setServer(
    ui:getSetting('redis_host'),
    tonumber(ui:getSetting('redis_port')) or 6379,
    ui:getSetting('redis_password')
)
if redis:login() then
    local value = CTNString()
    redis:get('lua_help:device:A001', value)
    print(value:get())
    redis:logout()
end

local tcp = CTNLuaTcpClient()
tcp:setServer(tonumber(ui:getSetting('tcp_port')) or 0, ui:getSetting('tcp_host'))
if tcp:login() then
    tcp:logout()
end

local ftp = CTNFtpUtil()
ftp:setServer(
    ui:getSetting('ftp_host'),
    tonumber(ui:getSetting('ftp_port')) or 21,
    ui:getSetting('ftp_user'),
    ui:getSetting('ftp_password')
)

local serial = Serial()
if serial:open(ui:getSetting('serial_port'), 9600, 8, 1, 0) then
    serial:close()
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

`cutil.httpGet`, `CTNString.get`, `CTNRedisClient.setServer`, `CTNRedisClient.login`, `CTNRedisClient.get`, `CTNRedisClient.logout`, `CTNLuaTcpClient.setServer`, `CTNLuaTcpClient.login`, `CTNLuaTcpClient.logout`, `CTNFtpUtil.setServer`, `Serial.open`, `Serial.close`
