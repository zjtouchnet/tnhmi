local device = ui:getSetting('demo_device_id')
if device == '' then
    ui:warn('未配置测试设备')
    return
end

local value = ui:read(device, 'DBW', '0', 'INT16', 1)
if value == nil then
    ui:warn('PLC 读取失败：' .. ui:luaError())
    return
end
ui:set('status_text', tostring(value))

if not ui:msgConfirm('PLC 写入确认', '确认写入测试地址？') then
    return
end

local allowWrite = false
if not allowWrite then
    ui:warn('写入安全开关未打开')
    return
end

if not ui:write(device, 'DBW', '0', '1', 'INT16', 1) then
    ui:warn('PLC 写入失败：' .. ui:luaError())
end
