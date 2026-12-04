# sync_plc Designer Configuration and Limits

Use the native control for PLC-to-PLC block transfer.

## When to Use

Use the native control for PLC-to-PLC block transfer.

## Designer Preparation

Add sync_plc and configure source/target device, segment, address, type, length, trigger, and timeout.

## Complete Script

> Configure this scenario in the designer; no polling Lua is required.

## Event Wiring

Bind the named functions to page load, button, timer, or close events as described above. Do not run polling loops on the GUI thread.

## Results

- The operation completes and the UI/status is updated.
- Empty data is handled without indexing a missing row.
- Errors are displayed and subsequent writes or UI updates stop.

## Common Problems

Check control IDs, settings, return values, and luaError/lastError. Keep write switches disabled until the target is verified.

## Related APIs

Native sync_plc control
