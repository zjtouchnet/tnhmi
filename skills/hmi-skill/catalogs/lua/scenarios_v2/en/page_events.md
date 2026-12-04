# Page Load, Close, and Button Events

Manage page lifecycle and release state before closing.

## When to Use

Manage page lifecycle and release state before closing.

## Designer Preparation

Add status_text and cm1. Set lifecycle enable_init_script, enable_end_script and enable_user_timer. Encode page_init(), page_end(), page_tick() as UTF-8 Base64 in initScriptBase64, closeScriptBase64, userTimerScriptBase64; user_timer_interval_ms=1000.

## Complete Script

```lua
local closing = false

function page_init()
    closing = false
    ui:set('status_text', '就绪')
end

function onClickcm1()
    ui:tip('按钮事件已触发')
end

function page_tick()
    ui:set('status_text', '定时刷新')
end

function page_end()
    if closing then
        return true
    end

    closing = true
    return true
end
```

## Event Wiring

The page defines functions; enabled lifecycle chunks call them. Button cm1 uses onClickcm1. setClose changes closeability, not event registration. Do not start work during teardown.

## Results

- The operation completes and the UI/status is updated.
- Empty data is handled without indexing a missing row.
- Errors are displayed and subsequent writes or UI updates stop.

## Common Problems

Check control IDs, settings, return values, and luaError/lastError. Keep write switches disabled until the target is verified.

## Related APIs

`CUILuaUtil.set`, `CUILuaUtil.tip`
