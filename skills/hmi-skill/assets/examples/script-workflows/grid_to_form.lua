-- Copy selected or first row to an existing form and clear the grid on request.
-- @lua-template-config
local gridId, statusId = "batch_grid", "status"
local fields, mapping = {"code", "quantity"}, "code=edit_code,quantity=edit_quantity"
local initialRows = {{"A001", "12"}, {"B002", "34"}}
local successText, invalidRowText = "已回填", "请选择有效行"
-- @lua-template-config-end

local function seedEmptyGrid()
    local grid = ui:getGrid(gridId)
    if not grid then return false end
    if grid:rowCount() ~= 0 then return true end

    local data = CSelectHelp()
    data:addFieldMult(table.concat(fields, ","))
    data:addEmptyRow(#initialRows)
    for index, row in ipairs(initialRows) do
        for column, field in ipairs(fields) do
            if not data:setValueString(index - 1, field, row[column]) then return false end
        end
    end
    grid:setHelp(data)
    return grid:rowCount() == #initialRows
end

if #initialRows > 0 and not seedEmptyGrid() then
    ui:set(statusId, "表格初始化失败")
end

local function fill(row)
    if ui:gridToControl(gridId, mapping, row) then
        ui:set(statusId, successText)
        return
    end
    local reason = ui:luaError()
    ui:set(statusId, reason == "grid_row_out_of_range" and invalidRowText or "回填失败")
end

function onClickfill_selected()
    fill(-1)
end

function onClickfill_first()
    fill(0)
end

function onClickclear_grid()
    local grid = ui:getGrid(gridId)
    if not grid then
        ui:set(statusId, "未找到表格")
        return
    end
    grid:deleteAllRow()
    if grid:rowCount() ~= 0 then ui:set(statusId, "清空失败") end
end
