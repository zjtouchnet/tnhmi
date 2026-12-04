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
