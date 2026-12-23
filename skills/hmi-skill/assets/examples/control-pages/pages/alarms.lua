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

function setPressure(v)
    if writeLocal("0",v) then ui:set("pressure",v.." kPa") end
end
function onClickrise() setPressure(85) end
function onClicknormal() setPressure(65) end
