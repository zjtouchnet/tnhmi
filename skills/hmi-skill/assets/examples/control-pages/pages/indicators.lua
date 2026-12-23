local function show(progress, level, temperature)
    ui:set("completion",progress)
    ui:set("progress",progress)
    ui:set("fill",level)
    ui:set("temperature",temperature)
end
function onClickbatchA() show(68,54,42) end
function onClickbatchB() show(86,31,57) end
