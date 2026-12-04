-- TODO: change this value if the table control ID is not grid
local grid = ui:getGrid("grid")
local rows = CSelectHelp()
rows:addFieldMult("id,name,status")
rows:addStringLine3("A001", "Sample record", "Normal")
grid:setHelp(rows)

local moreRows = CSelectHelp()
moreRows:addFieldMult("id,name,status")
moreRows:addStringLine3("A002", "Appended record", "Pending")
grid:addHelp(moreRows)

function updateSelectedRow()
    local row = grid:getSelectedRow()
    if row < 0 then
        ui:tip("Select a row first")
        return
    end
    grid:setValue(row, "status", "Processed")
end

function deleteSelectedRow()
    if grid:getSelectedRow() < 0 then
        ui:tip("Select a row first")
        return
    end
    grid:deleteCurRow()
end
