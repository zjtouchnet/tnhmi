# Import Excel, Check Fields, and Preview Rows

Preview imported rows before any explicit database save.

## When to Use

Preview imported rows before any explicit database save.

## Designer Preparation

Prepare import_path and preview_grid; use project-relative data/import.xlsx.

## Complete Script

```lua
function preview_excel()
    local path = ui:get('import_path')
    if path == '' then
        path = 'data/import.xlsx'
    end
    local excel = CTNXExcel()
    if not excel:open(path) then
        ui:warn('无法打开导入文件')
        return
    end
    local rows = CSelectHelp()
    local count = excel:getSelectHelp(rows, true, 0, 0, -1, -1)
    if count < 0 then
        excel:close()
        ui:warn('读取 Excel 数据失败')
        return
    end
    excel:close()
    ui:getGrid('preview_grid'):setHelp(rows)
    ui:tip('已加载 ' .. rows:size() .. ' 行，请核对后再保存')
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

`CUILuaUtil.get`, `CUILuaUtil.getGrid`, `CUILuaUtil.tip`, `CUILuaUtil.warn`, `CTNXExcel.open`, `CTNXExcel.getSelectHelp`, `CTNXExcel.close`, `CSelectHelp.size`, `CLuaGridUtil.setHelp`
