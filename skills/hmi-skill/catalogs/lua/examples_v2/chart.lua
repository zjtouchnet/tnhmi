local chart = CLuaChartUtil()
chart:setWnd(ui:getDialogName(), 'chart1')

if not chart:isValid() then
    ui:warn('图表初始化失败：' .. chart:lastError())
    return
end

local rows = CSelectHelp()
rows:addFieldMult('x,value')
rows:addStringLine2('1', '20.5')
rows:addStringLine2('2', '22.0')

chart:setHelp(rows, '温度', 'x', 'value', 'line', 'straight', true)
if chart:lastError() ~= '' then
    ui:warn('图表数据失败：' .. chart:lastError())
    return
end

chart:setTitle('设备温度')
chart:appendPoint('温度', 3, 23.5)
chart:redraw()
