# HTTP 请求、结果分层与客户端关闭

用只读测试端点演示同步 HTTP 语义、超时、重定向、可选认证、错误区分和关闭。

## 适用条件与选择建议

页面按钮需要访问一个只读测试接口，且请求可能等待网络；把阻塞请求放在 ui:run 的 worker 中，并在该 worker 内创建 CTNHttpUtil。

## 设计器准备

准备 http_read_button、status_text，以及 network_enabled、service_url 设置；若启用 Basic 认证，再配置 http_auth_enabled、http_user、http_password。

## 完整脚本

```lua
local taskCode = 'http_read'

function startHttpRead()
    if ui:getSetting('network_enabled') ~= '1' then
        ui:tip('网络请求尚未启用')
        return
    end
    if ui:getSetting('service_url') == '' then
        ui:warn('请先配置只读测试端点')
        return
    end
    if ui:isThreadRunning(taskCode) then
        ui:tip('HTTP 任务正在运行')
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
    local finished = [[ui:set('status_text', 'HTTP 任务结束；请查看 Lua 日志')]]
    local acceptedTask = ui:run(worker, finished, taskCode)
    if acceptedTask == '' then
        ui:warn('HTTP 后台任务未启动')
        return
    end
    ui:set('status_text', 'HTTP 请求已启动')
end

ui:setClickEvent('http_read_button', 'startHttpRead')
```

## 事件挂接

点击 http_read_button 后先检查开关和端点，再启动唯一的后台任务。worker 设置总超时/连接超时和最大响应大小，允许有限的重定向但拒绝跨 origin 跳转；可选 Basic 凭据只在 HTTPS 端点启用。

## 正常、空结果和错误结果

准备错误或发送前取消返回 nil,error；请求一旦执行就返回 CIntent。先看 transportOk，再看 ok/statusCode；只有传输成功且 HTTP 为 2xx 时 code 才是 1。成功正文用 getBody 取出并按字节计数，最后关闭客户端。

## 常见错误与排查

HTTP 4xx/5xx 是带 statusCode、errorKind=http 的 CIntent，不是 nil,error。DNS、连接、TLS、超时和取消看 transportOk、errorKind、error。跨 origin 跳转默认拒绝；显式允许时仍会剥离认证、客户端证书、Cookie 和私有请求头。worker 取消是协作式的；已发送请求可能已产生远端副作用。

## 限制与安全边界

- Lua 请求同步执行；较慢操作放入 ui:run。
- CTNHttpUtil 必须在实际使用它的 worker 线程内创建。
- 默认总/连接超时为 120000/10000 毫秒；本例使用 3000/1000 毫秒。
- Basic 用户名和密码从项目设置读取，只对 HTTPS 测试端点启用。

## 相关 API

`CTNHttpUtil.get`, `CTNHttpUtil.setTimeout`, `CTNHttpUtil.setMaxResponseSize`, `CTNHttpUtil.enableFollowRedirect`, `CTNHttpUtil.allowCrossOriginRedirect`, `CTNHttpUtil.setAuth`, `CTNHttpUtil.getBody`, `CTNHttpUtil.close`, `CUILuaUtil.run`, `CUILuaUtil.isThreadRunning`
