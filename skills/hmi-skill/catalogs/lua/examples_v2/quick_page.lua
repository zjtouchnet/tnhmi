ui:set('status_text', '页面已加载')

function onClickcm1()
    local code = ui:get('edit1')
    if code == '' then
        ui:tip('请输入设备编号')
        return
    end

    ui:set('status_text', '当前编号：' .. code)
end
