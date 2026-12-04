function query_records()
    local parameter = CParamString()
    parameter:add(ui:get('code_filter'))
    parameter:add(ui:get('state_filter'))
    parameter:add(ui:get('date_filter'))
    local rows = CSelectHelp()
    local sql = 'SELECT code,name,state FROM demo_record WHERE code LIKE :code<char[52]> AND state=:state<char[20]> AND work_date=:work_date<char[10]>'
    local count = db:select(sql, parameter:toString(), rows)
    if count < 0 then
        ui:warn(db:error())
        return
    end
    ui:getGrid('grid1'):setHelp(rows)
    ui:set('status_text', count == 0 and '没有符合条件的数据' or '共 ' .. count .. ' 行')
end
