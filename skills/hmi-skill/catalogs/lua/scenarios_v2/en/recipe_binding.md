# Recipe Field Binding, Native Operations, and PLC Mapping

Use recipe_view and project recipe addresses to display, edit, or switch records; trigger PLC writes only through a verified native recipe workflow.

## When to Use

Use this to display or edit the selected recipe record and apply it to PLC targets configured by the project. Recipe addresses, recipe persistence, and ordinary collected variables are separate data layers.

## Designer Preparation

Verify the recipeId, field data types and lengths, records, and each PLC target mapping in project recipe configuration. recipe_view must use the matching recipeId; showModifyButton, showSwitchButton, and button position are control properties. Bind fields through RECIPE.<recipeId>.current.<field>.

## Complete Script

> Configure this scenario in the designer; no polling Lua is required.

## Event Wiring

Use recipe_view's native modify and switch operations and create current-field bindings with the designer's system variable picker. RECIPE.<recipeId>.sys.Selection is the zero-based selected record index, sys.Count is the record count, sys.Result is the last command result, and sys.Command is the writable command address.

## Results

recipe_view displays fields for the selected recipeId, and field bindings follow the current record. Use the configured native recipe workflow for edits, switching, or PLC transfer.

## Common Problems

sys.Command values 1–6 mean add, update, delete, delete all, write to PLC, and read from PLC. Delete commands and PLC transfer have real side effects. Do not trigger them from a page timer or copy-pasted Lua. Verify the recipe, record, field types, device targets, and operator rights first, and validate with an isolated test project.

## Related APIs

Native sync_plc control
