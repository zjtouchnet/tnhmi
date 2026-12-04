# Load a Common Lua Module and Reuse Page Functions

Register commonFunctions in the project and load by a published function name.

## When to Use

Register commonFunctions in the project and load by a published function name.

## Designer Preparation

Register moduleCode=common_helpers, functions=['format_state'], and luaSource defining that global function; add state_text. The use key is format_state, not an arbitrary file or module code.

## Complete Script

```lua
if not ui:use('format_state') then
    ui:warn(ui:luaError())
    return
end

if type(format_state) ~= 'function' then
    ui:warn('公共脚本未定义 format_state')
    return
end

local ok, state = pcall(format_state, 'running')
if not ok then
    ui:warn(state)
    return
end
ui:set('state_text', state)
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

`CUILuaUtil.use`, `CUILuaUtil.luaError`, `CUILuaUtil.warn`, `CUILuaUtil.set`
