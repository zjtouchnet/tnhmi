-- Controls: cm1=status combo, grid1=result grid, status_text=refresh status
local grid = ui:getGrid("grid1")

function refreshRecords()
    local status = ui:get("cm1")
    if status == "" then
        ui:tip("Select a status first")
        return
    end

    local rows = CSelectHelp()
    local sql = [[
        SELECT code, name, status
          FROM demo_record
         WHERE status = ?
         ORDER BY code
    ]]
    local count = ui:selectOrTip(
        sql,
        cutil:toParam1(status),
        rows,
        "No matching data")
    if count == nil then
        ui:set("status_text", "Query failed")
        return
    end

    grid:setHelp(rows)
    ui:set("status_text", "Loaded " .. tostring(count) .. " records")
end

function saveSelectedName()
    local row = grid:getSelectedRow()
    if row < 0 then
        ui:tip("Select a row first")
        return
    end

    local code = grid:getValue(row, "code")
    local name = grid:getValue(row, "name")
    local sql = "UPDATE demo_record SET name = ? WHERE code = ?"
    if not ui:execOrTip(
        sql,
        cutil:toParam2(name, code),
        "Save failed: ") then
        return
    end

    ui:tip("Saved")
    refreshRecords()
end

-- Call refreshRecords from page load and from a page user timer.
-- A timer should trigger one refresh; never run an infinite loop on the GUI thread.
