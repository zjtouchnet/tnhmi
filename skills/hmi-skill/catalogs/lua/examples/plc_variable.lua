-- TODO: 替换为项目中的采集变量编号
local variableId = "demo_temperature"
local value = ui:readByID(variableId)
if value == "" then
    ui:tip("读取失败：" .. ui:luaError())
    return
end

-- 真实写入前必须由用户确认
if not ui:writeByID(variableId, "1") then
    ui:tip("写入失败：" .. ui:luaError())
end
