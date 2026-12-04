# Export Query Results to Excel without Accidental Overwrite

Use a project-relative path, confirm overwrite, and keep writing disabled by default.

## When to Use

Use a project-relative path, confirm overwrite, and keep writing disabled by default.

## Designer Preparation

Prepare report_grid; target data/report.xlsx.

## Complete Script

```lua
function export_report()
    local path = 'data/report.xlsx'
    local files = CTNFileUtil()
    if files:fileExists(path) and not ui:msgConfirm('覆盖导出', 'report.xlsx 已存在，是否覆盖？') then
        return
    end
    local allow_write = false
    if not allow_write then
        ui:warn('导出安全开关未打开')
        return
    end
    local grid = ui:getGrid('report_grid')
    local excel = CTNXExcel()
    excel:newEmpty()
    excel:addSheet('报表')
    excel:set(0, 0, '编号')
    excel:set(0, 1, '名称')
    for row = 0, grid:rowCount() - 1 do
        excel:set(row + 1, 0, grid:getValue(row, 'code'))
        excel:set(row + 1, 1, grid:getValue(row, 'name'))
    end
    if not excel:save(path) then
        excel:close()
        ui:warn('导出失败')
        return
    end
    excel:close()
    ui:tip('报表已导出')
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

`CUILuaUtil.getGrid`, `CUILuaUtil.msgConfirm`, `CUILuaUtil.tip`, `CUILuaUtil.warn`, `CTNFileUtil.fileExists`, `CLuaGridUtil.rowCount`, `CLuaGridUtil.getValue`, `CTNXExcel.newEmpty`, `CTNXExcel.addSheet`, `CTNXExcel.set`, `CTNXExcel.save`, `CTNXExcel.close`
