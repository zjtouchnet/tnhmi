local rows = CSelectHelp()
rows:addFieldMult('code,name,state')
rows:addStringLine3('A002', '设备二', '停止')
rows:addStringLine3('A001', '设备一', '运行')

local single = CSelectHelp()
single:addkv('code', 'A001')
print(single:toString())

rows:sort('code')

local selected = CSelectHelp()
if not rows:lookup('code', 'A001', selected) then
    ui:tip('没有找到 A001')
    return
end

local copied = CSelectHelp()
rows:copyLine(copied, 0)

local grid = ui:getGrid('grid1')
if not grid then
    ui:warn('未找到表格 grid1')
    return
end

grid:setHelp(rows)
print(selected:toString())
print(copied:toString())
