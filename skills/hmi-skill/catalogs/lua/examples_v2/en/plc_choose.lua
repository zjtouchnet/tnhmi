function on_refresh_clicked()
    local pointId = '1001' -- 示例 pointId；替换为 device/*.json 文件中真实的 points[].pointId
    local value = ui:readByID(pointId)
    local readError = ui:luaError()
    if readError ~= '' then
        ui:warn('读取采集点失败：' .. readError)
        return
    end

    ui:set('status_text', tostring(value))
end
