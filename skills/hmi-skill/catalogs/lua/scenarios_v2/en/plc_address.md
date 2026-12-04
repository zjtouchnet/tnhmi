# PLC Address Read/Write Confirmation and Limits

Use for one-shot address I/O, not periodic refresh.

## When to Use

Use for one-shot address I/O, not periodic refresh.

## Designer Preparation

Configure demo_device and verify segment, address, type, and transfer limits.

## Complete Script

```lua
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
```

## Event Wiring

Bind the named functions to page load, button, timer, or close events as described above. Do not run polling loops on the GUI thread.

## Results

- The operation completes and the UI/status is updated.
- Empty data is handled without indexing a missing row.
- Errors are displayed and subsequent writes or UI updates stop.

## Common Problems

Check control IDs, settings, return values, and luaError/lastError. Keep write switches disabled until the target is verified.

## Related APIs

`CUILuaUtil.read`, `CUILuaUtil.write`, `CUILuaUtil.luaError`, `CUILuaUtil.msgConfirm`, `CUILuaUtil.set`
