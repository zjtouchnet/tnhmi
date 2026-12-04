function load_detail()
    local master = ui:getGrid('master_grid')
    local detail = ui:getGrid('detail_grid')
    if not master or not detail then
        ui:warn('未找到主表或明细表')
        return
    end
    local row = master:getSelectedRow()
    if row < 0 then
        detail:deleteAllRow()
        return
    end
    local parameter = CParamString()
    parameter:add(master:getValue(row, 'id'))
    local rows = CSelectHelp()
    local count = db:select('SELECT item_code,item_name,qty FROM demo_detail WHERE master_id=:id<char[52]>', parameter:toString(), rows)
    if count < 0 then
        ui:warn(db:error())
        return
    end
    detail:setHelp(rows)
end
