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

local running, trip, phase = true, false, 0
function motion()
    phase=running and (phase%12+1) or 0
    local on=running and 1 or 0
    local ok=writeLocal("8",on) and writeLocal("10",running and (phase-1)%4+1 or 0)
        and writeLocal("12",on*1450) and writeLocal("14",on) and writeLocal("15",phase*30)
        and writeLocal("16",on*65)
    ui:set("rpm",on*1450 .." r/min")
    ui:set("fanState",trip and "故障" or (running and "运行" or "待机"))
    ui:set("beltState",running and "运行   0.6 m/s" or "已停止")
    ui:set("feedback",not ok and "本地写入失败" or trip and "风机故障，输送已停止，请复位" or (running and "输送线运行中" or "输送线已停，可重新启动"))
end
function onClickrun() running=not trip motion() end
function onClickstop() running=false motion() end
function onClicktrip() trip=true running=false motion() end
function onClickreset() trip=false motion() end
