if not ui:use('format_state') then
    ui:warn(ui:luaError())
    return
end

if type(format_state) ~= 'function' then
    ui:warn('公共脚本未定义 format_state')
    return
end

local ok, state = pcall(format_state, 'running')
if not ok then
    ui:warn(state)
    return
end
ui:set('state_text', state)
