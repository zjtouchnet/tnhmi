# Choose PLC Binding, Direct Address, Variable, or sync_plc

Prefer bindings for display, Lua for actions, and sync_plc for blocks.

## When to Use

Prefer bindings for display, Lua for actions, and sync_plc for blocks.

## Designer Preparation

First configure the device, collected points, and bindings in the designer. Example pointId 1001 is illustrative; replace it with an actual points[].pointId from a device/*.json file (Local HMI points are in device/local_hmi.json). Prefer control bindings for periodic display, ui:read or ui:readByID for an on-demand button action, and the native sync_plc control for PLC-to-PLC block transfer.

## Complete Script

```lua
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
```

## Event Wiring

Bindings refresh the displayed value. Run the on-demand read only from the refresh button; do not create fake chart/grid globals or a polling loop on the GUI thread.

## Results

Use the mechanism that fits the job: bindings for periodic display, Lua for on-demand logic, and sync_plc for configured block transfer. readByID returns a string; an empty string can be valid, so check luaError immediately after the call.

## Common Problems

Do not simulate periodic binding refresh in a script. readByID must receive a pointId registered in this project, not a device id, name, control id, or address. Point IDs are stored in points[].pointId in device/*.json files; Local HMI points are in device/local_hmi.json. Read ui:luaError() immediately after the call; an empty return string alone does not prove failure.

## Related APIs

`CUILuaUtil.readByID`, `CUILuaUtil.luaError`, `CUILuaUtil.set`, `CUILuaUtil.warn`
