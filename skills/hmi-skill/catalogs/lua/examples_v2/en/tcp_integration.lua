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
