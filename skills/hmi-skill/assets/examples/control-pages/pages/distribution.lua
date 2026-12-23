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
    if not draw("bins", [=[[{"x":"-9","y":1},{"x":"-7","y":1},{"x":"-5","y":4},{"x":"-3","y":70},{"x":"-1","y":74},{"x":"1","y":49},{"x":"3","y":32},{"x":"5","y":6},{"x":"7","y":2},{"x":"9","y":1}]]=]) then ui:set("subtitle","图表更新失败，请重新选择") return end
    if not draw("spread", [=[[{"x":" ","y":-4,"y2":-2.0,"y3":-1.5,"y4":0.0,"y5":1},{"x":" ","y":-3,"y2":-2.0,"y3":0.0,"y4":1.0,"y5":5},{"x":" ","y":-9,"y2":-2.0,"y3":0.5,"y4":3.0,"y5":6},{"x":" ","y":-6,"y2":-1.0,"y3":1.0,"y4":3.0,"y5":9}]]=]) then ui:set("subtitle","图表更新失败，请重新选择") return end
    ui:set("kpi0","0.01 μm")
    ui:set("kpi1","-9 μm")
    ui:set("kpi2","9 μm")
    ui:set("kpi3","4 件")
    ui:set("subtitle","样本 A    /    轴径偏差    ·    共 240 件")
end

function onClicksecond()
    activeChoice("second")
   
    writeLocal("0",1)
    if not draw("bins", [=[[{"x":"-9","y":0},{"x":"-7","y":0},{"x":"-5","y":6},{"x":"-3","y":27},{"x":"-1","y":76},{"x":"1","y":67},{"x":"3","y":38},{"x":"5","y":23},{"x":"7","y":3},{"x":"9","y":0}]]=]) then ui:set("subtitle","图表更新失败，请重新选择") return end
    if not draw("spread", [=[[{"x":" ","y":-4,"y2":-2.0,"y3":-1.0,"y4":0.0,"y5":3},{"x":" ","y":-3,"y2":-1.0,"y3":0.0,"y4":2.0,"y5":5},{"x":" ","y":-5,"y2":0.0,"y3":2.0,"y4":3.0,"y5":7},{"x":" ","y":-3,"y2":1.0,"y3":3.0,"y4":4.0,"y5":8}]]=]) then ui:set("subtitle","图表更新失败，请重新选择") return end
    ui:set("kpi0","1.02 μm")
    ui:set("kpi1","-5 μm")
    ui:set("kpi2","8 μm")
    ui:set("kpi3","3 件")
    ui:set("subtitle","样本 B    /    轴径偏差    ·    共 240 件")
end

