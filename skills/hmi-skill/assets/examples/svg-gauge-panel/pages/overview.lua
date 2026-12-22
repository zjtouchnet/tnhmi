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

function gaugeSample(start)
    phase = start or ((phase + 1) % 36)
    local wave = math.sin(phase * math.pi / 18)
    local pressure = math.floor(62.5 + 12 * wave)
    local load = math.floor(68.5 + 16 * wave)
    local speed = math.floor(4660.5 + 450 * wave)
    local ok1 = writeLocal("0", pressure)
    local ok2 = writeLocal("2", load)
    local ok3 = writeLocal("4", speed)
    if not (ok1 and ok2 and ok3) then
        ui:set("source", "本地点位写入失败")
    end
end
