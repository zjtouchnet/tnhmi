local refreshing = false

-- 把本函数绑定到页面用户定时器，例如每 1000 ms 触发一次
function refreshStatus()
    if refreshing then
        return
    end
    refreshing = true

    local ok, err = pcall(function()
        local value = ui:readByID("demo_temperature")
        if value == "" then
            ui:set("refresh_status", "读取失败")
            ui:tip("刷新失败：" .. ui:luaError())
            return
        end
        ui:set("temperature_text", value)
        ui:set("refresh_status", "最近刷新：" .. os.date("%H:%M:%S"))
    end)

    refreshing = false
    if not ok then
        ui:set("refresh_status", "脚本异常")
        ui:tip("刷新脚本异常：" .. tostring(err))
    end
end
