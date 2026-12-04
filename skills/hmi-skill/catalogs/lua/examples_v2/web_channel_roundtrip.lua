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
