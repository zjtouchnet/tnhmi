# Redis 缓存读取、缺失回源和显式断开

缓存端点来自项目设置，示例默认禁止联网，缓存失败不冒充业务成功。

## 适用条件与选择建议

缓存端点来自项目设置，示例默认禁止联网，缓存失败不冒充业务成功。

## 设计器准备

配置 redis_host、redis_port、redis_password；准备 status_text。

## 完整脚本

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

## 事件挂接

按上面的说明把具名函数挂到页面加载、按钮、定时器或关闭事件；不要在 GUI 线程写轮询死循环。

## 正常、空结果和错误结果

- 操作成功并更新界面或状态。
- 空数据不会继续访问不存在的行。
- 错误会显示，后续写入或界面更新立即停止。

## 常见错误与排查

依次检查控件编号、项目设置、返回值和 luaError/lastError；目标未核对前保持写操作安全开关关闭。

## 相关 API

`CUILuaUtil.getSetting`, `CUILuaUtil.warn`, `CUILuaUtil.tip`, `CUILuaUtil.set`, `CTNRedisClient.setServer`, `CTNRedisClient.login`, `CTNRedisClient.get`, `CTNRedisClient.logout`, `CTNString.get`
