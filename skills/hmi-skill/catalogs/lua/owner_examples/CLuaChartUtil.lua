-- chart 不是全局变量：先构造对象，再绑定设计器中的图表控件
local chart = CLuaChartUtil()
if not chart:setWnd(ui:getDialogName(), "chart1") then
    ui:tip("绑定图表失败：" .. chart:lastError())
    return
end

local rows = CSelectHelp()
rows:addFieldMult("x,y")
rows:addStringLine2("1", "12.5")
rows:addStringLine2("2", "18.0")
rows:addStringLine2("3", "15.2")

if not chart:setHelp(
    rows,
    "运行趋势",
    "x",
    "y",
    "line",
    "",
    true) then
    ui:tip("更新图表失败：" .. chart:lastError())
end
