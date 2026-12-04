# Page Timer Script and Close Cleanup

Configure a page-scoped timer for small UI refreshes; its callback runs on the UI thread and should stay short.

## When to Use

Use this for lightweight periodic text or control updates. Do not poll PLCs, databases, or networks or run expensive work in the timer script; use a bounded, cancellable path for that work.

## Designer Preparation

In Page Properties > lifecycle, enable Init Script, End Script, and User Timer Script and choose an appropriate interval (1000 ms here). Put page_init(), page_end(), and page_tick() in the three separate script fields. Add a status_text text control and a reset_timer button to the page; the button ID must be reset_timer.

## Complete Script

```lua
local tick_count = 0
local closing = false

function page_init()
    tick_count = 0
    closing = false
    ui:set('status_text', 'Ready')
end

function page_tick()
    if closing then return end
    tick_count = tick_count + 1
    ui:set('status_text', 'Page refresh count: ' .. tick_count)
end

function page_end()
    closing = true
end

function onClickreset_timer()
    tick_count = 0
    ui:set('status_text', 'Counter reset')
end
```

## Event Wiring

Define named functions in the page Lua script, then call them explicitly from the lifecycle script fields. The runtime discovers onClick<id> for registered controls, so reset_timer maps to onClickreset_timer. On an accepted close, the runtime stops the page timer; keep the end callback synchronous and do not start new work there.

## Results

The page shows Ready after initialization, increments the count on each timer callback, and resets it when reset_timer is clicked. No timer callback runs after the page closes successfully.

## Common Problems

Lifecycle functions are not attached by name; call each one from its corresponding Page Properties script field. Timer callbacks run on the UI thread, so do not put synchronous PLC, database, or network I/O, wait loops, or long calculations there. setClose only changes closeability; it does not register a close callback.

## Related APIs

`CUILuaUtil.set`
