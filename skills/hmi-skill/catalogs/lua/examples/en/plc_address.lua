-- Configuration controls: device_id, segment, address, write_value
-- Display controls: read_value, plc_status
function readPlcAddress()
    local deviceId = ui:get("device_id")
    local segment = ui:get("segment")
    local address = ui:get("address")
    if deviceId == "" or segment == "" or address == "" then
        ui:tip("Enter a device, segment, and address first")
        return
    end

    local value = ui:read(deviceId, segment, address, "UINT16", 1)
    if value == "" then
        ui:set("plc_status", "Read failed")
        ui:tip("PLC read failed: " .. ui:luaError())
        return
    end

    ui:set("read_value", value)
    ui:set("plc_status", "Read succeeded")
end

function writePlcAddress()
    local deviceId = ui:get("device_id")
    local segment = ui:get("segment")
    local address = ui:get("address")
    local value = ui:get("write_value")
    if deviceId == "" or segment == "" or address == "" or value == "" then
        ui:tip("Write parameters are incomplete")
        return
    end

    -- Order: device, segment, address, value, data type, length
    if not ui:write(deviceId, segment, address, value, "UINT16", 1) then
        ui:set("plc_status", "Write failed")
        ui:tip("PLC write failed: " .. ui:luaError())
        return
    end

    ui:set("plc_status", "Write succeeded")
    readPlcAddress()
end
