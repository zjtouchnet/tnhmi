-- details.lua / 数据详情：入口/出口温度演示趋势
-- 静态演示样本，不是实时采集；不含定时器、采样间隔或历史查询。
-- 事件连接：运行端自动命名约定 onClick + widgetId。

local CHART_ID = "chart_temp"
local SERIES_IN = "入口温度"
local SERIES_OUT = "出口温度"

-- 初始 6 个递增样本点，与 .tui 静态 value 保持一致
local INITIAL_POINTS = {
    { n = 1, inlet = 28.5, outlet = 34.0 },
    { n = 2, inlet = 29.0, outlet = 35.2 },
    { n = 3, inlet = 30.4, outlet = 36.1 },
    { n = 4, inlet = 31.2, outlet = 37.5 },
    { n = 5, inlet = 30.1, outlet = 36.8 },
    { n = 6, inlet = 29.4, outlet = 35.9 },
}

local points = {}
for i = 1, #INITIAL_POINTS do
    local p = INITIAL_POINTS[i]
    points[i] = { n = p.n, inlet = p.inlet, outlet = p.outlet }
end

local function chart_error(chart)
    local err = chart:lastError()
    if err == nil or err == "" then
        return nil
    end
    return err
end

-- 用完整样本数组重建两条系列：追加时旧数据全部保留，只是多一行
local function rebuild_chart()
    local chart = CLuaChartUtil()
    chart:setWnd(ui:getDialogName(), CHART_ID)
    if not chart:isValid() then
        return nil, chart:lastError()
    end
    chart:clearData()
    chart:createSeries(SERIES_IN, "line")
    chart:createSeries(SERIES_OUT, "line")
    for i = 1, #points do
        local p = points[i]
        if not chart:appendPoint(SERIES_IN, p.n, p.inlet) then
            return nil, chart_error(chart) or "追加「" .. SERIES_IN .. "」失败"
        end
        if not chart:appendPoint(SERIES_OUT, p.n, p.outlet) then
            return nil, chart_error(chart) or "追加「" .. SERIES_OUT .. "」失败"
        end
    end
    chart:redraw()
    local err = chart_error(chart)
    if err then
        return nil, err
    end
    return #points, nil
end

-- 回显真实行数与最新一行的两条系列值
local function show_state(prefix)
    local last = points[#points]
    ui:set("chart_status", prefix .. "：当前 " .. tostring(#points) .. " 行（2 个系列）")
    ui:set("sample_summary", "最新一行：样本 " .. tostring(last.n) ..
        " · 入口 " .. string.format("%.1f", last.inlet) .. " ℃" ..
        " · 出口 " .. string.format("%.1f", last.outlet) .. " ℃")
end

function onClickbtn_append_sample()
    local last = points[#points]
    points[#points + 1] = { n = #points + 1, inlet = last.inlet + 0.6, outlet = last.outlet + 0.8 }
    local n, err = rebuild_chart()
    if err then
        ui:set("chart_status", "追加失败：" .. err)
        return
    end
    show_state("已追加样本")
end

function onClickbtn_restore_sample()
    points = {}
    for i = 1, #INITIAL_POINTS do
        local p = INITIAL_POINTS[i]
        points[i] = { n = p.n, inlet = p.inlet, outlet = p.outlet }
    end
    local n, err = rebuild_chart()
    if err then
        ui:set("chart_status", "恢复失败：" .. err)
        return
    end
    show_state("已恢复初始样本")
end

function onClickbtn_back_overview()
    if not ui:executeAction("page.navigate", { target = "overview", navigationMode = "replace" }) then
        ui:set("nav_status", "跳转「工艺总览」未成功，请重试")
    end
end