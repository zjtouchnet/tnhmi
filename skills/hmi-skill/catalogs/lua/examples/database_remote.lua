-- 控件约定：cm1=状态下拉框，grid1=结果表格，status_text=刷新状态
local grid = ui:getGrid("grid1")

function refreshRecords()
    local status = ui:get("cm1")
    if status == "" then
        ui:tip("请先选择状态")
        return
    end

    local rows = CSelectHelp()
    local sql = [[
        SELECT code, name, status
          FROM demo_record
         WHERE status = ?
         ORDER BY code
    ]]
    local count = ui:selectOrTip(
        sql,
        cutil:toParam1(status),
        rows,
        "没有符合条件的数据")
    if count == nil then
        ui:set("status_text", "查询失败")
        return
    end

    grid:setHelp(rows)
    ui:set("status_text", "已加载 " .. tostring(count) .. " 条记录")
end

function saveSelectedName()
    local row = grid:getSelectedRow()
    if row < 0 then
        ui:tip("请先选择一行")
        return
    end

    local code = grid:getValue(row, "code")
    local name = grid:getValue(row, "name")
    local sql = "UPDATE demo_record SET name = ? WHERE code = ?"
    if not ui:execOrTip(
        sql,
        cutil:toParam2(name, code),
        "保存失败：") then
        return
    end

    ui:tip("保存成功")
    refreshRecords()
end

-- 页面加载事件和页面用户定时器都可以调用 refreshRecords。
-- 定时器只负责触发一次刷新，不要在 GUI 线程中运行无限循环。
