-- ui 是设计器自动提供的全局变量，不要写 CUILuaUtil() 或 ui:new()
function init()
    ui:set("cm1", "1")
    ui:set("status_text", "页面已加载")
end

function click_refresh_btn()
    local value = ui:get("cm1")
    if value == "" then
        ui:tip("请选择状态")
        return
    end

    print("selected status:", value)
    ui:set("status_text", "刷新完成")
end
