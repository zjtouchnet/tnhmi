-- Sample display only. Bind readback in the target project.
local function display(n)
    ui:set("pumpLamp", n)
    ui:set("tower", n)
    ui:set("pumpState", n == 1 and "运行" or "停止")
    ui:set("unitState", n == 1 and "工况 01" or "工况 00")
end
function onClickidle() display(0) end
function onClickactive() display(1) end
