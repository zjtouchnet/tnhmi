-- overview.lua / 工艺总览：演示样本表与页面导航
-- 只改写本页面格内的演示数据；不写 PLC、历史、网络，不新增定时器。
-- 事件连接：运行端自动命名约定 onClick + widgetId。

local GRID_ID = "grid_samples"

-- 演示样本基线。刷新按次数做确定性变化，只影响本页表格，不改关键读数。
local SAMPLE_BASE = {
    { device = "离心泵 P-101", t = 28.5, p = 0.42, state = "运行" },
    { device = "储罐 T-201",   t = 24.0, p = 0.31, state = "备用" },
    { device = "换热器 E-301", t = 35.2, p = 0.58, state = "运行" },
}

local refresh_count = 0

-- 只对本页固定 3 行做单元格增量更新：不重建列，保留原有对齐、列宽、字体与只读设置。
-- 行身份按 device 字段匹配现有行，不用行号硬套。
local function fill_samples(round)
    local grid = CLuaGridUtil()
    grid:setWnd(ui:getDialogName(), GRID_ID)
    -- setWnd 返回 void，用实际列数判断是否已绑定到本页 grid_samples
    if grid:colCount() <= 0 then
        return nil, "表格控件未就绪"
    end

    local row_count = grid:rowCount()
    if row_count ~= #SAMPLE_BASE then
        return nil, "实际行数 " .. tostring(row_count) .. " 与预期 " .. tostring(#SAMPLE_BASE) .. " 不符"
    end

    for i = 1, #SAMPLE_BASE do
        local b = SAMPLE_BASE[i]

        local row = -1
        for r = 0, row_count - 1 do
            if grid:getValue(r, "device") == b.device then
                row = r
                break
            end
        end
        if row < 0 then
            return nil, "未找到行「" .. b.device .. "」"
        end

        local temp = string.format("%.1f", b.t + round * 0.5)
        local press = string.format("%.2f", b.p + round * 0.01)

        -- setValue(row, field, value) 返回 void，不能当成功标志，必须回读确认
        grid:setValue(row, "temperature", temp)
        grid:setValue(row, "pressure", press)
        grid:setValue(row, "state", b.state)

        local got_t = grid:getValue(row, "temperature")
        local got_p = grid:getValue(row, "pressure")
        local got_s = grid:getValue(row, "state")
        if got_t ~= temp or got_p ~= press or got_s ~= b.state then
            return nil, "第 " .. tostring(row) .. " 行回读不一致（温度 " .. tostring(got_t) ..
                " / 压力 " .. tostring(got_p) ..
                " / 状态 " .. tostring(got_s) .. "）"
        end
    end
    return row_count, nil
end

function onClickbtn_refresh_samples()
    refresh_count = refresh_count + 1
    local n, err = fill_samples(refresh_count)
    if err then
        ui:set("sample_status", "刷新失败：" .. err)
        return
    end
    ui:set("sample_status", "已刷新第 " .. tostring(refresh_count) .. " 次（" .. tostring(n) .. " 行演示样本）")
end

function onClickbtn_go_details()
    if not ui:executeAction("page.navigate", { target = "details", navigationMode = "replace" }) then
        ui:set("nav_status", "跳转「数据详情」未成功，请重试")
    end
end

function onClickbtn_back_home()
    if not ui:executeAction("page.navigate", { target = "home", navigationMode = "replace" }) then
        ui:set("nav_status", "跳转「首页」未成功，请重试")
    end
end