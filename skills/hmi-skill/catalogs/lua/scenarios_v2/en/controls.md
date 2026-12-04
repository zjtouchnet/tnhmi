# Read, Write, Enable, Show, and Batch Controls

Initialize forms and coordinate several controls.

## When to Use

Initialize forms and coordinate several controls.

## Designer Preparation

Prepare cm1, cm2, and status_text with matching designer IDs.

## Complete Script

```lua
local code = ui:get('cm1')

ui:set('cm2', code)
ui:disable('cm1')
ui:enable('cm1')
ui:setReadOnly('cm2', true)
ui:setToolTip('cm2', '由 cm1 同步的设备编号')
ui:hide('status_text')
ui:set('status_text', '已同步：' .. code)
ui:show('status_text')
ui:focus('cm2')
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

`CUILuaUtil.get`, `CUILuaUtil.set`, `CUILuaUtil.enable`, `CUILuaUtil.disable`, `CUILuaUtil.show`, `CUILuaUtil.hide`, `CUILuaUtil.focus`, `CUILuaUtil.setReadOnly`, `CUILuaUtil.setToolTip`
