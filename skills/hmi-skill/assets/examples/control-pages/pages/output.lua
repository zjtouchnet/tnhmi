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
    if not draw("grouped", [=[[{"x":"M-01","y":420,"y2":405},{"x":"M-02","y":360,"y2":375},{"x":"M-03","y":480,"y2":430},{"x":"M-04","y":400,"y2":387},{"x":"M-05","y":450,"y2":462},{"x":"M-06","y":380,"y2":353}]]=]) then ui:set("subtitle","图表更新失败，请重新选择") return end
    if not draw("volume", [=[[{"x":"M-01","y":420,"y2":405},{"x":"M-02","y":360,"y2":375},{"x":"M-03","y":480,"y2":430},{"x":"M-04","y":400,"y2":387},{"x":"M-05","y":450,"y2":462},{"x":"M-06","y":380,"y2":353}]]=]) then ui:set("subtitle","图表更新失败，请重新选择") return end
    ui:set("kpi0","2490 件")
    ui:set("kpi1","2412 件")
    ui:set("kpi2","96.9 %")
    ui:set("kpi3","2 / 6 台")
    ui:set("subtitle","早班    06:00 – 14:00")
end

function onClicksecond()
    activeChoice("second")
   
    writeLocal("0",1)
    if not draw("grouped", [=[[{"x":"M-01","y":380,"y2":356},{"x":"M-02","y":425,"y2":400},{"x":"M-03","y":400,"y2":421},{"x":"M-04","y":475,"y2":453},{"x":"M-05","y":395,"y2":370},{"x":"M-06","y":430,"y2":416}]]=]) then ui:set("subtitle","图表更新失败，请重新选择") return end
    if not draw("volume", [=[[{"x":"M-01","y":380,"y2":356},{"x":"M-02","y":425,"y2":400},{"x":"M-03","y":400,"y2":421},{"x":"M-04","y":475,"y2":453},{"x":"M-05","y":395,"y2":370},{"x":"M-06","y":430,"y2":416}]]=]) then ui:set("subtitle","图表更新失败，请重新选择") return end
    ui:set("kpi0","2505 件")
    ui:set("kpi1","2416 件")
    ui:set("kpi2","96.4 %")
    ui:set("kpi3","1 / 6 台")
    ui:set("subtitle","中班    14:00 – 22:00")
end

