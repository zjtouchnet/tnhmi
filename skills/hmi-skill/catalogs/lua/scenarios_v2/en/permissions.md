# Control Visibility and Editing by User Permission

UI permissions constrain interaction but do not replace server-side authorization.

## When to Use

UI permissions constrain interaction but do not replace server-side authorization.

## Designer Preparation

Prepare edit_button, delete_button, price_edit, and current-user permission variables.

## Complete Script

```lua
function apply_permissions()
    local can_edit = ui:getSysVar('permission.demo.edit') == '1'
    local can_delete = ui:getSysVar('permission.demo.delete') == '1'
    if can_edit then
        ui:enable('edit_button')
        ui:setReadOnly('price_edit', false)
    else
        ui:disable('edit_button')
        ui:setReadOnly('price_edit', true)
    end
    if can_delete then
        ui:show('delete_button')
    else
        ui:hide('delete_button')
    end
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

`CUILuaUtil.getSysVar`, `CUILuaUtil.enable`, `CUILuaUtil.disable`, `CUILuaUtil.setReadOnly`, `CUILuaUtil.show`, `CUILuaUtil.hide`
