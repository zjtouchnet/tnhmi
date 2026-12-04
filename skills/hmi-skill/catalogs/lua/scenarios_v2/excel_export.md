# 查询结果导出 Excel 并防止误覆盖

导出路径使用项目相对目录，覆盖前确认，并保持安全开关默认关闭。

## 适用条件与选择建议

导出路径使用项目相对目录，覆盖前确认，并保持安全开关默认关闭。

## 设计器准备

准备 report_grid；目标为 data/report.xlsx。

## 完整脚本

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

## 事件挂接

按上面的说明把具名函数挂到页面加载、按钮、定时器或关闭事件；不要在 GUI 线程写轮询死循环。

## 正常、空结果和错误结果

- 操作成功并更新界面或状态。
- 空数据不会继续访问不存在的行。
- 错误会显示，后续写入或界面更新立即停止。

## 常见错误与排查

依次检查控件编号、项目设置、返回值和 luaError/lastError；目标未核对前保持写操作安全开关关闭。

## 相关 API

`CUILuaUtil.getGrid`, `CUILuaUtil.msgConfirm`, `CUILuaUtil.tip`, `CUILuaUtil.warn`, `CTNFileUtil.fileExists`, `CLuaGridUtil.rowCount`, `CLuaGridUtil.getValue`, `CTNXExcel.newEmpty`, `CTNXExcel.addSheet`, `CTNXExcel.set`, `CTNXExcel.save`, `CTNXExcel.close`
