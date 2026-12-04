local input = CIntent()
input:set('code', ui:get('cm1'))

local output = CIntent()
ui:openDialog('demo_dialog', input, output, '编辑设备')

if not ui:dialogOK(output) then
    ui:tip('用户已取消')
    return
end

ui:set('cm1', output:get('code'))
ui:set('status_text', output:get('name'))
