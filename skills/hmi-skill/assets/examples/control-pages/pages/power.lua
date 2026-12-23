local function activeChoice(id)
    ui:setProp("first","backgroundColor",id=="first" and "#B6DCFF" or "#E2ECF9")
    ui:setProp("second","backgroundColor",id=="second" and "#B6DCFF" or "#E2ECF9")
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

-- Both views and totals use one selected dataset. Local example only.
local function draw(id,data)
    local chart=CLuaChartUtil()
    if not chart:setWnd("",id) or not chart:setOption("value",data) then return false end
    chart:redraw()
    return true
end

function onClickfirst()
    activeChoice("first")
   
    writeLocal("0",0)
    if not draw("usage", [=[[{"x":"06","y":108},{"x":"07","y":154},{"x":"08","y":196},{"x":"09","y":184},{"x":"10","y":142},{"x":"11","y":182},{"x":"12","y":221},{"x":"13","y":184}]]=]) then ui:set("subtitle","图表更新失败，请重新选择") return end
    if not draw("share", [=[[{"x":"生产","y":392},{"x":"待机","y":62},{"x":"停机","y":26}]]=]) then ui:set("subtitle","图表更新失败，请重新选择") return end
    ui:set("kpi0","221 kW")
    ui:set("kpi1","392 min")
    ui:set("kpi2","62 min")
    ui:set("kpi3","26 min")
    ui:set("subtitle","早班    06:00 – 14:00")
end

function onClicksecond()
    activeChoice("second")
   
    writeLocal("0",1)
    if not draw("usage", [=[[{"x":"14","y":170},{"x":"15","y":193},{"x":"16","y":154},{"x":"17","y":174},{"x":"18","y":213},{"x":"19","y":196},{"x":"20","y":171},{"x":"21","y":157}]]=]) then ui:set("subtitle","图表更新失败，请重新选择") return end
    if not draw("share", [=[[{"x":"生产","y":364},{"x":"待机","y":76},{"x":"停机","y":40}]]=]) then ui:set("subtitle","图表更新失败，请重新选择") return end
    ui:set("kpi0","213 kW")
    ui:set("kpi1","364 min")
    ui:set("kpi2","76 min")
    ui:set("kpi3","40 min")
    ui:set("subtitle","中班    14:00 – 22:00")
end

