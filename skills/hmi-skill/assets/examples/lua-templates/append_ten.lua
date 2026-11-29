-- Grid append callback. Read current rows on each click and append one batch.
-- @grid-append-config
local gridId = "samples_grid"
local codeField, nameField, valueField = "code", "name", "value"
local count, codePrefix, digits, namePrefix = 10, "N", 6, "演示行 "
local nameUsesSequence = true
-- @grid-append-config-end
local appendGrid = CLuaGridUtil()
local appending = false

function onClickappend_button()
    if appending then return end
    appending = true
    local ok, message = pcall(function()
        appendGrid:setWnd(ui:getDialogName(), gridId)
        if appendGrid:colCount() ~= 3 then error("追加目标表格的列已变化") end
        local before = appendGrid:rowCount()
        local last = 0
        for row = 0, before - 1 do
            local code = appendGrid:getValue(row, codeField)
            if type(code) == "string" and string.sub(code, 1, #codePrefix) == codePrefix then
                local suffix = string.sub(code, #codePrefix + 1)
                local number = string.match(suffix, "^[0-9]+$") and tonumber(suffix)
                if number and number > last then last = number end
            end
        end
        if last + count >= 10 ^ digits then error("编号已超出设定位数") end
        local rows = CSelectHelp()
        rows:addFieldMult(codeField .. "," .. nameField .. "," .. valueField)
        local format = "%0" .. tostring(digits) .. "d"
        for index = 1, count do
            local number = last + index
            local code = codePrefix .. string.format(format, number)
            local name = namePrefix .. (nameUsesSequence and tostring(number) or code)
            rows:addStringLine3(code, name, tostring(number))
        end
        if not appendGrid:addHelp(rows) then error(appendGrid:lastError()) end
        if appendGrid:rowCount() ~= before + count then error("追加后行数不符") end
    end)
    appending = false
    if not ok then ui:warn("追加失败：" .. tostring(message)) end
end

-- Runtime calls onClick<real-widgetId> automatically. For another ID, rename
-- this handler to match it; do not also register the same callback twice.
