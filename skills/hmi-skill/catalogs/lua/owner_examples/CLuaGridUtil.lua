-- 新脚本通过 ui:getGrid 取得表格，不再使用 CLuaGridUtil():SetGrid(...)
local grid = ui:getGrid("grid1")

local rows = CSelectHelp()
rows:addFieldMult("code,name,status")
rows:addStringLine3("A001", "设备一", "运行")
rows:addStringLine3("A002", "设备二", "停止")
grid:setHelp(rows)

local selectedRow = grid:getSelectedRow()
if selectedRow < 0 then
    ui:tip("请先选择一行")
    return
end

local code = grid:getValue(selectedRow, "code")
grid:setValue(selectedRow, "status", "已处理")
print("updated:", code)
