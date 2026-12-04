local function refresh()
    local grid = ui:getGrid('grid1')
    if not grid then
        error('未找到表格 grid1')
    end

    local rows = CSelectHelp()
    local count = db:select('SELECT code,name FROM demo_record', '', rows)
    if count < 0 then
        error(db:error())
    end

    grid:setHelp(rows)
    return count
end

function safe_refresh()
    local ok, result = xpcall(refresh, debug.traceback)
    if not ok then
        cutil:log(TN_ERR, result)
        ui:warn(result)
        return
    end

    ui:set('status_text', '刷新完成：' .. result .. ' 行')
end
