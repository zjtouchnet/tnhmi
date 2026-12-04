-- Required controls: read_button, status_text.
-- sample_point_id is the actual points[].pointId, not a control/device name.
function onClickread_button()
    local pointId = ui:getSetting('sample_point_id')
    if pointId == '' then ui:warn('尚未配置采集点') return end
    local value = ui:readByID(pointId)
    local err = ui:luaError() -- Check immediately, before another host call.
    if err ~= '' then ui:warn('读取失败：' .. err) return end
    ui:set('status_text', tostring(value)) -- An empty string can be a valid value.
end
