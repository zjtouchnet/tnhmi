# Project Settings, System Variables, and Localized Text

Read settings centrally and translate display text without hard-coded endpoints.

## When to Use

Read settings centrally and translate display text without hard-coded endpoints.

## Designer Preparation

Configure site_code and prepare site_text and status_text.

## Complete Script

```lua
function load_environment()
    local site = ui:getSetting('site_code')
    if site == '' then
        ui:warn(ui:trs('未配置站点编号'))
        return
    end
    ui:setSysVar('runtime.current_site', site)
    ui:set('site_text', site)
    ui:set('status_text', ui:trs('环境加载完成'))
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

`CUILuaUtil.getSetting`, `CUILuaUtil.setSysVar`, `CUILuaUtil.set`, `CUILuaUtil.trs`, `CUILuaUtil.warn`
