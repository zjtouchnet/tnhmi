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

local level, opened, running, fault = 55, true, true, false

function refresh(note)
    if not opened or fault or level >= 90 then running=false end
    local pump = running and 1 or 0
    local ok = writeLocal("0",level) and writeLocal("2",opened and 1 or 0)
        and writeLocal("4",pump) and writeLocal("6",pump*24)
    local feedback = tonumber(ui:read("0","LW","4","UINT16",1))
    local valve = tonumber(ui:read("0","LW","2","UINT16",1))
    local moving = ok and feedback==1 and valve==1
    for _,id in ipairs({"inlet","lineA","lineB"}) do
        if ui:setProp(id,"pipe.enable_flow",moving and "true" or "false")~=1 then note="管道更新异常" end
    end
    ui:set("ps","P-01    "..(fault and "故障" or (feedback==1 and "运行" or "停止")))
    ui:set("vs","XV-01    "..(valve==1 and "开启" or "关闭"))
    ui:set("ts","TK-01    缓冲罐")
    ui:set("levelValue",level.." %")
    ui:set("flowValue",moving and "24 m³/h" or "0 m³/h")
    if not ok or not feedback or not valve then note="本地反馈异常" end
    if note then ui:set("hint",note) end
end
function fillTick()
    if running then
        level=math.min(90,level+1)
        refresh(level>=90 and "达到 90% 高液位，已停止补水" or nil)
    end
end
function onClickopen() opened=true refresh("阀门已开启") end
function onClickclose() running=false opened=false refresh("泵已停，阀门关闭") end
function onClickstart()
    if fault then refresh("泵故障，请先解除故障")
    elseif not opened then refresh("阀门未开启，禁止补水")
    elseif level>=90 then refresh("水位已达上限，请先用水")
    else running=true refresh("正在补水，达到 90% 自动停止") end
end
function onClickstop() running=false refresh("已停止补水") end
function onClickdrain() level=math.max(0,level-20) refresh("用水后剩余 "..level.."%") end
function onClickfault() fault=not fault refresh(fault and "泵故障，已停止补水" or "故障解除，请手动启泵") end
