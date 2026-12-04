# TCP 外部设备请求、超时和响应处理

只连接测试端点，所有地址来自项目设置，并在每条失败路径关闭连接。

## 适用条件与选择建议

只连接测试端点，所有地址来自项目设置，并在每条失败路径关闭连接。

## 设计器准备

配置 tcp_host、tcp_port；准备 request_text、response_text。

## 完整脚本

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

## 事件挂接

按上面的说明把具名函数挂到页面加载、按钮、定时器或关闭事件；不要在 GUI 线程写轮询死循环。

## 正常、空结果和错误结果

- 操作成功并更新界面或状态。
- 空数据不会继续访问不存在的行。
- 错误会显示，后续写入或界面更新立即停止。

## 常见错误与排查

依次检查控件编号、项目设置、返回值和 luaError/lastError；目标未核对前保持写操作安全开关关闭。

## 相关 API

`CUILuaUtil.getSetting`, `CUILuaUtil.get`, `CUILuaUtil.set`, `CUILuaUtil.warn`, `CTNLuaTcpClient.setServer`, `CTNLuaTcpClient.login`, `CTNLuaTcpClient.sendMsg`, `CTNLuaTcpClient.recvMsgTimeout`, `CTNLuaTcpClient.logout`, `CTNString.get`
