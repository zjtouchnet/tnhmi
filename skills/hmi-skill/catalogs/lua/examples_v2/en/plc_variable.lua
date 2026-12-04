function on_read_point_clicked()
    local value = ui:readByID('1001') -- 示例 pointId；替换为 device/*.json 文件中真实的 points[].pointId
    local readError = ui:luaError()
    if readError ~= '' then
        ui:warn('读取采集点失败：' .. readError)
        return
    end
    ui:set('status_text', tostring(value))
end

function on_write_point_clicked()
    if not ui:msgConfirm('写入确认', '确认修改测试设定值？') then
        return
    end

    local allowWrite = false
    if not allowWrite then
        ui:warn('写入安全开关未打开')
        return
    end

    local writeOk = ui:writeByID('1002', '25') -- 示例 pointId；替换为 device/*.json 文件中真实的可写 points[].pointId
    if not writeOk then
        local writeError = ui:luaError()
        if writeError == '' then
            ui:warn('写入采集点失败：writeByID 返回 false')
        else
            ui:warn('写入采集点失败：' .. writeError)
        end
        return
    end

    ui:set('status_text', '写入完成')
end
