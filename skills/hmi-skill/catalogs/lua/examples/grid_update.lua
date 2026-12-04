-- TODO: 如果表格控件编号不是 grid，请修改这里
local grid = ui:getGrid("grid")
local rows = CSelectHelp()
rows:addFieldMult("id,name,status")
rows:addStringLine3("A001", "示例记录", "正常")
grid:setHelp(rows)

local moreRows = CSelectHelp()
moreRows:addFieldMult("id,name,status")
moreRows:addStringLine3("A002", "追加记录", "待处理")
grid:addHelp(moreRows)

function updateSelectedRow()
    local row = grid:getSelectedRow()
    if row < 0 then
        ui:tip("请先选择一行")
        return
    end
    grid:setValue(row, "status", "已处理")
end

function deleteSelectedRow()
    if grid:getSelectedRow() < 0 then
        ui:tip("请先选择一行")
        return
    end
    grid:deleteCurRow()
end
