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

local done=300
function displayDone()
    if writeLocal("2",done/5) then ui:set("count",done.." / 500 件") end
end
function onClickrecord() done=math.min(500,done+25) displayDone() end
function onClickreset() done=300 displayDone() end
