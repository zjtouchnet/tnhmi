-- 时间线不是全局变量：先构造对象，再绑定当前页面中的状态时间线、事件时间线或里程碑控件。
local timeline = CLuaTimelineUtil()
if not timeline:setWnd(ui:getDialogName(), "timeline1") then
    ui:tip("绑定时间线失败：" .. timeline:lastError())
    return
end

-- 状态时间线字段：lane,start,end,state,color
-- 事件时间线字段：title,start,end,content,color
-- 里程碑字段：title,content,color（不使用时间，按数据顺序等分显示）
local rows = CSelectHelp()
rows:addFieldMult("title,start,end,content,color")
rows:addStringLine5(
    "报警开始",
    "2026-08-08 10:00:00",
    "2026-08-08 10:05:00",
    "温度超过上限",
    "#F04444")

if not timeline:setHelp(rows) then
    ui:tip("更新时间线失败：" .. timeline:lastError())
end

-- 公共属性以及当前时间线类型的专有属性都可通过 setOption 设置。
timeline:setOption("visualStyle", "cards")
timeline:setOption("showNow", "true")
