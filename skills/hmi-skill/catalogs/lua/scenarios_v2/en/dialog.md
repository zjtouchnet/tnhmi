# Dialog Input, Result, and Cancel Handling

Open an editor dialog and distinguish accept from cancel.

## When to Use

Open an editor dialog and distinguish accept from cancel.

## Designer Preparation

Prepare demo_dialog with code and name input/output fields.

## Complete Script

```lua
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

`CIntent.set`, `CIntent.get`, `CUILuaUtil.openDialog`, `CUILuaUtil.dialogOK`, `CUILuaUtil.set`
