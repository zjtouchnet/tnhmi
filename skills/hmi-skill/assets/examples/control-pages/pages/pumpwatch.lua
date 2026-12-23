-- 循环泵监测。只读本地点，LW18 是运行反馈，LW6 是请求，补水支路无反馈。
local pipes = {"pw_supply_a","pw_supply_b","pw_exit","pw_return_a","pw_return_b","pw_return_c","pw_drop","pw_down","pw_tee","pw_intake","pw_lift","pw_discharge_a","pw_discharge_b"}
local moving, windowMin, tick, samples = nil, 1, 0, {}
local function readLW(a)
    local value = ui:read("0","LW",a,"UINT16",1)
    return tonumber(value)
end
local function status()
    local fb = readLW("18")
    local run = fb == 1
    local text = run and "●   P-01    运行中" or (fb == 0 and "○   P-01    已停止" or "○   P-01    等待反馈")
    if moving ~= run then
        local ok = true
        for _,id in ipairs(pipes) do
            if ui:setProp(id,"pipe.flow_symbol_color_override",run and "#EBFFFF" or "#436780") ~= 1 then ok=false end
            if ui:setProp(id,"pipe.enable_flow",run and "true" or "false") ~= 1 then ok=false end
        end
        if ok then moving=run else text="管路状态更新失败" end
    end
    ui:set("pw_pump_status", text)
end
local function draw()
    local chart = CLuaChartUtil()
    if not chart:setWnd("", "pw_chart") then ui:set("pw_window","曲线未初始化") return end
    local span = windowMin*60
    local rows,lo,hi={},nil,nil
    for i=math.max(1,#samples-span),#samples do
        local s=samples[i]
        if s.v~=nil then
            lo=math.min(lo or s.v,s.v)
            hi=math.max(hi or s.v,s.v)
            rows[#rows+1]=string.format('{"xValue":%d,"y":%d}',s.t-tick,s.v)
        end
    end
    local major=lo and math.max(1,math.ceil((hi-lo+4)/4)) or 20
    local ymin=lo and math.max(0, math.floor(((lo+hi)/2)/major-2)*major) or 0
    local ymax=ymin+major*5
    local ok=chart:setOption("axis.x.min",tostring(-span))
        and chart:setOption("axis.x.max","0")
        and chart:setOption("axis.x.majorUnit",tostring(span/6))
        and chart:setOption("axis.y.min",tostring(ymin))
        and chart:setOption("axis.y.max",tostring(ymax))
        and chart:setOption("axis.y.majorUnit",tostring(major))
        and chart:setOption("value","["..table.concat(rows,",").."]")
    if not ok then ui:set("pw_window","曲线更新失败") return end
    chart:redraw()
    local note=""
    if #samples==0 then note="等待采样"
    elseif samples[#samples].v==nil then note="压差反馈缺失"
    elseif #rows<2 then note="已采集首个读数"
    else note=string.format("最低 %d    /    最高 %d   kPa        时间 / s",lo,hi) end
    ui:set("pw_window",note)
end
local function selectWindow(m)
    windowMin=m
    for _,n in ipairs({1,5,30}) do
        ui:setProp("pw_range"..n,"backgroundColor",n==m and "#008CDD" or "#0D334F")
    end
    draw()
end
function pwInit() status() selectWindow(1) end
function pwTick()
    status()
    tick=tick+1
    local v=readLW("8")
    if v==nil then samples={} end  -- 无效读数断开本段，避免跨缺口连线
    samples[#samples+1]={t=tick,v=v}
    if #samples>1801 then table.remove(samples,1) end
    draw()
end
function onClickpw_range1() selectWindow(1) end
function onClickpw_range5() selectWindow(5) end
function onClickpw_range30() selectWindow(30) end
