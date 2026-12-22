local function writeLocal(address, value)
    return ui:executeAction("variable.write", {
        target = {deviceId="0", segment="LW", address=address, type="UINT16", length=1},
        ["write.algorithm"] = {type="writeConstant", config={
            writeValue={sourceType="constant", constant={value=value}}
        }}
    })
end


local function selectPosition(v)
    local ok = writeLocal("20", v)
    ui:set("result", ok and ("已请求档位  " .. tostring(v)) or "本地点位写入失败")
end

function onClickpick0() selectPosition(0) end
function onClickpick1() selectPosition(1) end
function onClickpick2() selectPosition(2) end
function onClickpick3() selectPosition(3) end
function onClickpick4() selectPosition(4) end
function onClickpick5() selectPosition(5) end
function onClickpick6() selectPosition(6) end
function onClickpick7() selectPosition(7) end
function onClickpick8() selectPosition(8) end
function onClickpick9() selectPosition(9) end
function onClickpick10() selectPosition(10) end
function onClickpick11() selectPosition(11) end
function onClickpick12() selectPosition(12) end
function onClickpick13() selectPosition(13) end
function onClickpick14() selectPosition(14) end
function onClickpick15() selectPosition(15) end
