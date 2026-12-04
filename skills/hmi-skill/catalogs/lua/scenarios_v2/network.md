# HTTP、TCP、FTP、Redis 和串口操作

统一从设置读取端点并设置超时，示例默认不联网。

## 适用条件与选择建议

统一从设置读取端点并设置超时，示例默认不联网。

## 设计器准备

从项目设置读取 service_url、redis_host、redis_port、tcp_host、tcp_port、ftp_host 和 serial_port；只对测试服务启用网络开关。示例不保存账号、密码、固定 IP 或客户地址。

## 完整脚本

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

## 事件挂接

先检查 allowNetwork；HTTP、Redis、TCP、FTP 和串口分别初始化并检查返回值，使用完毕后登出或关闭。实际项目按需要保留对应部分，不要一次复制所有协议。

## 正常、空结果和错误结果

网络关闭时安全退出；测试服务可用时分别得到响应或连接状态；任何失败都停止当前协议流程并记录 lastError。

## 常见错误与排查

端点必须来自配置且经过校验；不得把超时、凭据或设备地址写死；网络示例不应在页面加载时无条件执行。

## 相关 API

`cutil.httpGet`, `CTNString.get`, `CTNRedisClient.setServer`, `CTNRedisClient.login`, `CTNRedisClient.get`, `CTNRedisClient.logout`, `CTNLuaTcpClient.setServer`, `CTNLuaTcpClient.login`, `CTNLuaTcpClient.logout`, `CTNFtpUtil.setServer`, `Serial.open`, `Serial.close`
