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
