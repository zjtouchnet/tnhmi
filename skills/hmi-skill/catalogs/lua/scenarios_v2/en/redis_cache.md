# Redis Cache Read, Miss Handling, and Explicit Logout

Read cache endpoints from settings, keep networking disabled by default, and surface failures.

## When to Use

Read cache endpoints from settings, keep networking disabled by default, and surface failures.

## Designer Preparation

Configure redis_host, redis_port, redis_password, and status_text.

## Complete Script

```lua
function read_cache()
    local allow_network = false
    if not allow_network then
        ui:warn('网络安全开关未打开')
        return
    end
    local client = CTNRedisClient()
    client:setServer(ui:getSetting('redis_host'), tonumber(ui:getSetting('redis_port')) or 6379, ui:getSetting('redis_password'))
    if not client:login() then
        ui:warn('Redis 登录失败')
        return
    end
    local value = CTNString()
    local ok = client:get('demo:equipment:A001', value)
    client:logout()
    if not ok then
        ui:tip('缓存未命中')
        return
    end
    ui:set('status_text', value:get())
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

`CUILuaUtil.getSetting`, `CUILuaUtil.warn`, `CUILuaUtil.tip`, `CUILuaUtil.set`, `CTNRedisClient.setServer`, `CTNRedisClient.login`, `CTNRedisClient.get`, `CTNRedisClient.logout`, `CTNString.get`
