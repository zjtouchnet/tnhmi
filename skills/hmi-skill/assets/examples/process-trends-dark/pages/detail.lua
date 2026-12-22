-- Sample history, one value pair per second. No field I/O.
local function sample(t)
    local flow = 40.5 + 1.8*math.sin(t/172) + 0.65*math.sin(t/58) + 2.7*math.exp(-((t-1020)/155)^2)
    local supply = flow
    local back = flow - 5.4 - 0.65*math.cos(t/113) - 0.3*math.sin(t/36)
    return supply, back
end

function showTrend(minutes)
    local chart = CLuaChartUtil()
    if not chart:setWnd("", "temperature") then
        ui:set("window", "曲线未初始化")
        return
    end
    local rows = {}
    local start = 1800 - minutes*60
    for t=start,1800 do
        local a,b = sample(t)
        rows[#rows+1] = string.format('{"xValue":%.6f,"y":%.2f,"y2":%.2f}',(t-start)/60,a,b)
    end
    if not chart:setOption("axis.x.max",tostring(minutes)) or
       not chart:setOption("axis.x.majorUnit",tostring(minutes == 30 and 5 or minutes == 15 and 3 or 1)) or
       not chart:setOption("value","["..table.concat(rows,",").."]") then
        ui:set("window","更新失败，请检查数据")
        return
    end
    chart:redraw()
    ui:set("window",string.format("08:%02d – 09:00    /    每秒采样    /    每条 %d 点",60-minutes,#rows))
end

function onClickrange5() showTrend(5) end
function onClickrange15() showTrend(15) end
function onClickrange30() showTrend(30) end
