local grid = ui:getGrid('grid1')
if not grid then
    ui:warn('未找到表格 grid1')
    return
end

local rows = CSelectHelp()
rows:addFieldMult('code,name,state')
rows:addStringLine3('A001', '设备一', '运行')
rows:addStringLine3('A002', '设备二', '停止')
grid:setHelp(rows)

local added = CSelectHelp()
added:addFieldMult('code,name,state')
added:addStringLine3('A003', '设备三', '待机')
grid:addHelp(added)

local selectedRow = grid:getSelectedRow()
if selectedRow >= 0 then
    local state = grid:getValue(selectedRow, 'state')
    grid:setValue(selectedRow, 'state', state == '运行' and '停止' or '运行')
end
