# Master-data Selector Input, Cancel, and Fill-back

Open a candidate list, handle cancel, and fill the selected values back into the page.

## When to Use

Open a candidate list, handle cancel, and fill the selected values back into the page.

## Designer Preparation

Prepare selector_dialog, code_edit, and name_edit returning code and name.

## Complete Script

```lua
function choose_record()
    local input = CIntent()
    input:set('keyword', ui:get('code_edit'))
    local output = CIntent()
    ui:openDialog('selector_dialog', input, output, '选择基础资料')
    if not ui:dialogOK(output) then
        return
    end
    ui:set('code_edit', output:get('code'))
    ui:set('name_edit', output:get('name'))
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

`CIntent.set`, `CIntent.get`, `CUILuaUtil.get`, `CUILuaUtil.openDialog`, `CUILuaUtil.dialogOK`, `CUILuaUtil.set`
