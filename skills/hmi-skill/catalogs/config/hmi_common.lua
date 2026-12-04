local function make_result(code, error_message)
    local result = CIntent()
    result:set("code", tostring(code))
    result:set("error", error_message or "")
    return result
end

local function values_equal(expected, actual, tolerance)
    local expected_number = tonumber(expected)
    local actual_number = tonumber(actual)
    if expected_number ~= nil and actual_number ~= nil then
        return math.abs(expected_number - actual_number) <= tolerance
    end
    return tostring(expected) == tostring(actual)
end

-- 名称：稳定写入
-- 功能：向指定地址写入目标值，并通过回读和有限重试确认写入结果。
function tn_stable_write(device_id, segment, address, value, data_type, length,
                         retry_count, retry_interval_ms, tolerance)
    if device_id == nil or tostring(device_id) == ""
        or segment == nil or tostring(segment) == ""
        or address == nil or tostring(address) == ""
        or value == nil then
        return make_result(-1, "稳定写入参数不完整")
    end

    local attempts = math.max(1, math.min(tonumber(retry_count) or 3, 10))
    local interval = math.max(0, math.min(tonumber(retry_interval_ms) or 100, 1000))
    local value_type = data_type or "UINT16"
    local value_length = math.max(1, tonumber(length) or 1)
    local allowed_error = math.max(0, tonumber(tolerance) or 0)
    local last_error = "写入后回读值不一致"

    for attempt = 1, attempts do
        local write_ok = ui:write(device_id, segment, address, tostring(value),
                                  value_type, value_length)
        if write_ok then
            local actual = ui:read(device_id, segment, address, value_type, value_length)
            if actual ~= nil and actual ~= "" and values_equal(value, actual, allowed_error) then
                local result = make_result(0, "")
                result:set("attempts", tostring(attempt))
                result:set("value", tostring(actual))
                return result
            end
            last_error = actual == nil or actual == ""
                and "写入成功但回读失败"
                or "写入后回读值不一致"
        else
            last_error = "设备写入失败"
        end

        if attempt < attempts and interval > 0 then
            cutil:sleep(interval)
        end
    end

    local result = make_result(-2, last_error)
    result:set("attempts", tostring(attempts))
    return result
end
