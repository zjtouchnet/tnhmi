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
