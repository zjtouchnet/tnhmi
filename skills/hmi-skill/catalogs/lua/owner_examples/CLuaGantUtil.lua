-- The Gantt control owns a dedicated runtime object; use ui:getGant instead of grid APIs.
local gant = ui:getGant("gant1")
if not gant then
    ui:tip("提示", "未找到甘特图 gant1")
    return
end

-- Appearance and timeline options use explicit methods rather than a generic property map.
gant:setAutoRange()
gant:setScaleUnit("week")
gant:setCellWidth(56)
gant:setTaskPanelWidth(280)
gant:setShowToday(true)
gant:setShowWeekend(true)
gant:setShowDependencies(true)
gant:setHeaderColor("#F3F6FA")
gant:setGridColor("#D7DEE8")

local tasks = CSelectHelp()
tasks:addFieldMult("id,task,start,end,progress,color,parent_id,type")
tasks:addStringLine8("P1", "项目准备", "2026-08-08", "2026-08-12", "50", "#2563EB", "", "summary")
tasks:addStringLine8("T1", "需求确认", "2026-08-08", "2026-08-09", "100", "#22C55E", "P1", "task")
tasks:addStringLine8("M1", "评审", "2026-08-12", "2026-08-12", "0", "#F59E0B", "P1", "milestone")

if not gant:setHelp(tasks) then
    ui:tip("提示", gant:lastError())
    return
end

local links = CSelectHelp()
links:addFieldMult("id,source,target,type,lag")
links:addStringLine5("L1", "T1", "M1", "finish_to_start", "0")
if not gant:setLinkHelp(links) then
    ui:tip("提示", gant:lastError())
end
