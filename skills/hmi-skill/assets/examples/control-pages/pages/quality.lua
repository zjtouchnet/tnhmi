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
    if not draw("mix", [=[[{"x":"M-01","y":350,"y2":42,"y3":13},{"x":"M-02","y":337,"y2":26,"y3":12},{"x":"M-03","y":400,"y2":22,"y3":8},{"x":"M-04","y":336,"y2":34,"y3":17},{"x":"M-05","y":437,"y2":17,"y3":8},{"x":"M-06","y":315,"y2":29,"y3":9}]]=]) then ui:set("subtitle","图表更新失败，请重新选择") return end
    if not draw("rank", [=[[{"x":"M-02","y":172},{"x":"M-06","y":208},{"x":"M-04","y":216},{"x":"M-01","y":253},{"x":"M-03","y":258},{"x":"M-05","y":264}]]=]) then ui:set("subtitle","图表更新失败，请重新选择") return end
    ui:set("kpi0","90.2 %")
    ui:set("kpi1","170 件")
    ui:set("kpi2","67 件")
    ui:set("kpi3","1371 kWh")
    ui:set("subtitle","早班    06:00 – 14:00")
end

function onClicksecond()
    activeChoice("second")
   
    writeLocal("0",1)
    if not draw("mix", [=[[{"x":"M-01","y":309,"y2":34,"y3":13},{"x":"M-02","y":362,"y2":26,"y3":12},{"x":"M-03","y":391,"y2":22,"y3":8},{"x":"M-04","y":402,"y2":34,"y3":17},{"x":"M-05","y":345,"y2":17,"y3":8},{"x":"M-06","y":374,"y2":29,"y3":13}]]=]) then ui:set("subtitle","图表更新失败，请重新选择") return end
    if not draw("rank", [=[[{"x":"M-05","y":198},{"x":"M-01","y":211},{"x":"M-03","y":219},{"x":"M-02","y":237},{"x":"M-06","y":268},{"x":"M-04","y":295}]]=]) then ui:set("subtitle","图表更新失败，请重新选择") return end
    ui:set("kpi0","90.4 %")
    ui:set("kpi1","162 件")
    ui:set("kpi2","71 件")
    ui:set("kpi3","1428 kWh")
    ui:set("subtitle","中班    14:00 – 22:00")
end

