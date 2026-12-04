if not db:isLogin() and not db:login() then
    ui:warn('远程数据库连接失败：' .. db:error())
    return
end

local rows = CSelectHelp()
local sql = 'SELECT code,name,state FROM demo_record WHERE code=:code<char[52]>'
local parameter = CParamString()
parameter:add(ui:get('cm1'))

local count = db:select(sql, parameter:toString(), rows)
local grid = ui:getGrid('grid1')
if not grid then
    ui:warn('未找到表格 grid1')
    return
end

if count < 0 then
    ui:warn('查询失败：' .. db:error())
    return
end

if count == 0 then
    grid:deleteAllRow()
    ui:tip('没有符合条件的数据')
    return
end

grid:setHelp(rows)
ui:set('status_text', '查询成功：' .. count .. ' 行')
