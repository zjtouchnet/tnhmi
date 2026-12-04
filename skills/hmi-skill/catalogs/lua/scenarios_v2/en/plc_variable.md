# PLC Variable I/O and luaError

Use registered pointIds instead of repeating device addresses.

## When to Use

Use registered pointIds instead of repeating device addresses.

## Designer Preparation

Configure readable point 1001 and writable point 1002; both IDs are illustrative and must be replaced with actual points[].pointId values from device/*.json (Local HMI points are in device/local_hmi.json). Prepare status_text and bind the read and write functions to buttons. The example does not write during page initialization.

## Complete Script

```lua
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
```

## Event Wiring

Bind on_read_point_clicked and on_write_point_clicked to separate buttons. The write handler asks for confirmation, checks the default-off allowWrite guard, and checks the boolean returned by writeByID. Prefer control bindings for periodic display.

## Results

A successful read displays the returned string; a failed read displays luaError immediately. Writing is disabled by default and reports completion only after the guard is deliberately enabled and writeByID returns true.

## Common Problems

readByID/writeByID require a pointId registered in this project, not a device id, name, control id, or address. Point IDs are stored in points[].pointId in device/*.json files; Local HMI points are in device/local_hmi.json. readByID returns a string, so an empty string can be valid; check ui:luaError() immediately after the call. On write failure, check the boolean result and read luaError immediately.

## Related APIs

`CUILuaUtil.readByID`, `CUILuaUtil.writeByID`, `CUILuaUtil.luaError`, `CUILuaUtil.msgConfirm`, `CUILuaUtil.set`, `CUILuaUtil.warn`
