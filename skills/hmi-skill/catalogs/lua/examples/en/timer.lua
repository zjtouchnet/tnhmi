local refreshing = false

-- Bind this function to a page user timer, for example every 1000 ms
function refreshStatus()
    if refreshing then
        return
    end
    refreshing = true

    local ok, err = pcall(function()
        local value = ui:readByID("demo_temperature")
        if value == "" then
            ui:set("refresh_status", "Read failed")
            ui:tip("Refresh failed: " .. ui:luaError())
            return
        end
        ui:set("temperature_text", value)
        ui:set("refresh_status", "Last refresh: " .. os.date("%H:%M:%S"))
    end)

    refreshing = false
    if not ok then
        ui:set("refresh_status", "Script error")
        ui:tip("Refresh script error: " .. tostring(err))
    end
end
