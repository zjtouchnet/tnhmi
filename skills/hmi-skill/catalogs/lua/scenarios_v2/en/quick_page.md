# Create a Page Script in Five Minutes

Add first-load and button behavior to a page.

## When to Use

Add first-load and button behavior to a page.

## Designer Preparation

Add status_text, input edit1 and button cm1. Initialize UI on page load and use the actual onClickcm1 convention; do not duplicate it in V2 actions.

## Complete Script

```lua
ui:set('status_text', '页面已加载')

function onClickcm1()
    local code = ui:get('edit1')
    if code == '' then
        ui:tip('请输入设备编号')
        return
    end

    ui:set('status_text', '当前编号：' .. code)
end
```

## Event Wiring

The page chunk initializes status. Button cm1 discovers onClickcm1; on_page_load is not an automatic lifecycle hook.

## Results

- The operation completes and the UI/status is updated.
- Empty data is handled without indexing a missing row.
- Errors are displayed and subsequent writes or UI updates stop.

## Common Problems

Check control IDs, settings, return values, and luaError/lastError. Keep write switches disabled until the target is verified.

## Related APIs

`CUILuaUtil.get`, `CUILuaUtil.set`, `CUILuaUtil.tip`
