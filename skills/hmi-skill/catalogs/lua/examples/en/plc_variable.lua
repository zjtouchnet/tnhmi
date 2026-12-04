-- TODO: replace with a collected-variable ID from this project
local variableId = "demo_temperature"
local value = ui:readByID(variableId)
if value == "" then
    ui:tip("Read failed: " .. ui:luaError())
    return
end

-- Require user confirmation before a real write
if not ui:writeByID(variableId, "1") then
    ui:tip("Write failed: " .. ui:luaError())
end
