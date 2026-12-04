-- 配置控件：device_id、segment、address、write_value
-- 显示控件：read_value、plc_status
function readPlcAddress()
    local deviceId = ui:get("device_id")
    local segment = ui:get("segment")
    local address = ui:get("address")
    if deviceId == "" or segment == "" or address == "" then
        ui:tip("请先填写设备、地址段和地址")
        return
    end

    local value = ui:read(deviceId, segment, address, "UINT16", 1)
    if value == "" then
        ui:set("plc_status", "读取失败")
        ui:tip("PLC 读取失败：" .. ui:luaError())
        return
    end

    ui:set("read_value", value)
    ui:set("plc_status", "读取成功")
end

function writePlcAddress()
    local deviceId = ui:get("device_id")
    local segment = ui:get("segment")
    local address = ui:get("address")
    local value = ui:get("write_value")
    if deviceId == "" or segment == "" or address == "" or value == "" then
        ui:tip("写入参数不完整")
        return
    end

    -- 参数顺序：设备、地址段、地址、值、数据类型、长度
    if not ui:write(deviceId, segment, address, value, "UINT16", 1) then
        ui:set("plc_status", "写入失败")
        ui:tip("PLC 写入失败：" .. ui:luaError())
        return
    end

    ui:set("plc_status", "写入成功")
    readPlcAddress()
end
