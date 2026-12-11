# 浏览器握手、回调与三值消息

通过现有 CTNLuaWeb 和 Qt WebChannel 在可信网页与 Lua 回调之间交换 key、value1、value2。

## 适用条件与选择建议

需要让可信网页与页面 Lua 通过既有 Qt WebChannel 双向传值；它不是 HTTP 客户端。

## 设计器准备

准备当前页原生 `web` 控件和 `txtValue`。用 `hmi_capability_query` 查询 `web` 的字段，添加或编辑时按原生属性保存 `source` 和 `webBridge`，再按返回的 CID 绑定 Lua。网页需提供可信来源的 Qt `qwebchannel.js`，先连接 `emitSignalToWeb`，再发送 `__tn_ready`。

```json
{"webBridge":{"requireReady":true,"allowedKeys":["query"]}}
```

`allowedKeys` 是可传给 Lua 的业务消息键数组，握手消息由运行端处理。设置 `source` 后，该页面的同源地址已获准。如确有额外受信页面，`webBridge.allowedOrigins` 填协议、主机及端口构成的精确来源数组，例如 `["https://panel.example.com:8443"]`。保存后回读设置，从真正的网页发消息并核对接收结果。

## 完整脚本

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

-- The browser page must connect its signal before it sends __tn_ready.
ui:setClickEvent('web1', 'onBrowserMessage')
```

## 事件挂接

先绑定当前页的 web1 并注册 Lua 函数名。网页加载同源 qwebchannel.js，获得 qt_object_id，连接 emitSignalToWeb 后才发送 __tn_ready；随后以 query 消息读取 txtValue，Lua 再通过 data 消息返回 JSON。

## 正常、空结果和错误结果

严格握手模式下，未就绪的 Lua 发出消息会排队；ready/加载状态应从 webBridgeReady、webBridgeQueueDepth 和其他 webBridge 属性读取。sendValue 的 nil 返回不代表网页已处理。

## 常见错误与排查

CTNLuaWeb 操作必须在 GUI 脚本线程。跨来源页面不会自动获得桥接权限。消息大小、队列、频率和等待时间均有限制；无自动重试。__tn_result 只确认 Lua 回调执行，不代表 PLC 或其他业务成功；网页到 Lua 的业务确认需由业务代码另行设计。

## 限制与安全边界

- 保持既有 qt_object_id 与 key/value1/value2 信号契约。
- 单条消息上限 64 KiB；最多 64 条待处理/排队消息；入站速率每秒 100 条；等待超时 10 秒。

## 相关 API

`CTNLuaWeb.setWnd`, `CTNLuaWeb.sendValue`, `CUILuaUtil.setClickEvent`, `CUILuaUtil.luaError`, `CUILuaUtil.getProp`, `CIntent.set`, `CIntent.toJson`
