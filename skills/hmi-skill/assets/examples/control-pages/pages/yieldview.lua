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
    if not draw("funnel", [=[[{"x":"终检  1240","y":1240},{"x":"精加工  1320","y":1320},{"x":"成型  1470","y":1470},{"x":"投料  1600","y":1600}]]=]) then ui:set("subtitle","图表更新失败，请重新选择") return end
    if not draw("bubbles", [=[[{"x":34,"y":62,"y2":180},{"x":45,"y":86,"y2":320},{"x":51,"y":46,"y2":135},{"x":69,"y":75,"y2":230},{"x":83,"y":88,"y2":375}]]=]) then ui:set("subtitle","图表更新失败，请重新选择") return end
    ui:set("kpi0","1600 件")
    ui:set("kpi1","1240 件")
    ui:set("kpi2","360 件")
    ui:set("kpi3","77.5 %")
    ui:set("subtitle","批次 A    /    同批物料的各工序通过量")
end

function onClicksecond()
    activeChoice("second")
   
    writeLocal("0",1)
    if not draw("funnel", [=[[{"x":"终检  1190","y":1190},{"x":"精加工  1230","y":1230},{"x":"成型  1320","y":1320},{"x":"投料  1500","y":1500}]]=]) then ui:set("subtitle","图表更新失败，请重新选择") return end
    if not draw("bubbles", [=[[{"x":27,"y":52,"y2":120},{"x":42,"y":74,"y2":260},{"x":53,"y":40,"y2":150},{"x":66,"y":85,"y2":300},{"x":81,"y":55,"y2":360}]]=]) then ui:set("subtitle","图表更新失败，请重新选择") return end
    ui:set("kpi0","1500 件")
    ui:set("kpi1","1190 件")
    ui:set("kpi2","310 件")
    ui:set("kpi3","79.3 %")
    ui:set("subtitle","批次 B    /    同批物料的各工序通过量")
end

