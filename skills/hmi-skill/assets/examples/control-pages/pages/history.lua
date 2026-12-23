local function activeChoice(id)
    ui:setProp("first","backgroundColor",id=="first" and "#B6DCFF" or "#E2ECF9")
    ui:setProp("second","backgroundColor",id=="second" and "#B6DCFF" or "#E2ECF9")
    ui:setProp("third","backgroundColor",id=="third" and "#B6DCFF" or "#E2ECF9")
end

-- One local sample per second. Both readouts share each LW word.
local phase = 0
local function writeLocal(address, value)
    return ui:executeAction("variable.write", {
        target = {deviceId="0", segment="LW", address=address, type="UINT16", length=1},
        ["write.algorithm"] = {type="writeConstant", config={
            writeValue={sourceType="constant", constant={value=value}}
        }}
    })
end

local buffer, window, tick = {}, 0, 0
local function sample(t)
    return math.floor(60.5+6*math.sin(t/5)+3*math.cos(t/2.8))
end
local function plot(n)
    window=n
    local rows, minimum, maximum = {}, math.huge, -math.huge
    local first,last=1,#buffer
    local cutoff=buffer[last].ts-n
    while first<=#buffer and buffer[first].ts<=cutoff-30 do first=first+1 end
    while last>0 and buffer[last].ts>cutoff do last=last-1 end
    for k=first,last do
        local v=buffer[k].value
        minimum,maximum=math.min(minimum,v),math.max(maximum,v)
        rows[#rows+1]=string.format('{"xValue":%d,"y":%d}',#rows,v)
    end
    if #rows==0 then ui:set("subtitle","当前时段无数据") return end
    local chart=CLuaChartUtil()
    if not chart:setWnd("","samples") or not chart:setOption("axis.x.min","0") or not chart:setOption("axis.x.max",tostring(#rows-1)) or not chart:setOption("axis.x.majorUnit",tostring(n==30 and 5 or 2)) or not chart:setOption("value","["..table.concat(rows,",").."]") then
        ui:set("subtitle","未能刷新压力记录") return
    end
    chart:redraw()
    ui:set("subtitle","压力采样    /    "..(n==0 and "最近 30 秒" or "前 "..n.."–"..(n+30).." 秒").."    /    "..buffer[first].time.." – "..buffer[last].time)
    ui:set("kpi0",buffer[last].value.." kPa")
    ui:set("kpi1",minimum.." kPa")
    ui:set("kpi2",maximum.." kPa")
    ui:set("kpi3",#rows.." 条")
end
function refreshHistory()
    tick=tick+1
    if not writeLocal("2",sample(tick)) then ui:set("subtitle","本地写入失败") return end
    local value=tonumber(ui:read("0","LW","2","UINT16",1))
    if not value then ui:set("subtitle","压力读回失败") return end
    local now=os.time()
    if #buffer>0 and buffer[#buffer].ts==now then table.remove(buffer) end
    buffer[#buffer+1]={ts=now,time=os.date("%H:%M:%S",now),value=value}
    while #buffer>90 or buffer[1].ts<=now-90 do table.remove(buffer,1) end
    plot(window)
end
function initialHistory()
    activeChoice("third")
    local now=os.time()
    for i=-89,-1 do buffer[#buffer+1]={ts=now+i,time=os.date("%H:%M:%S",now+i),value=sample(i+1)} end
    refreshHistory()
end
function onClickfirst()
    activeChoice("first")
    plot(60) end
function onClicksecond()
    activeChoice("second")
    plot(30) end
function onClickthird()
    activeChoice("third")
    plot(0) end
