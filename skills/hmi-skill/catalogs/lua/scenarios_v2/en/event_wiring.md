# Bind Button, Value, and Selection Events at Runtime

Bind events dynamically while keeping named callbacks explicit.

## When to Use

Bind events dynamically while keeping named callbacks explicit.

## Designer Preparation

Prepare refresh_button, filter_text, state_box, and status_text.

## Complete Script

```lua
function refresh_status()
    local filter = ui:get('filter_text')
    local state = ui:getBoxSelName('state_box')
    ui:set('status_text', filter .. ' / ' .. state)
end

ui:setClickEvent('refresh_button', 'refresh_status')
ui:setValueChangeEvent('filter_text', 'refresh_status')
ui:setSelChangeEvent('state_box', 'refresh_status')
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

`CUILuaUtil.get`, `CUILuaUtil.getBoxSelName`, `CUILuaUtil.set`, `CUILuaUtil.setClickEvent`, `CUILuaUtil.setValueChangeEvent`, `CUILuaUtil.setSelChangeEvent`
