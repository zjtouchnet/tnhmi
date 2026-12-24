-- 仅供独立 LOCAL 示例。演练和恢复会改写示例点，迁移到生产画面时移除这两个入口及反馈写入。
local pipes = {"pw_supply_a","pw_supply_b","pw_exit","pw_return_a","pw_return_b","pw_return_c","pw_drop","pw_down","pw_tee","pw_intake","pw_lift","pw_discharge_a","pw_discharge_b"}
local moving, low, blocked
local function readLW(a)
    return tonumber(ui:read("0","LW",a,"UINT16",1))
end
local function writeLW(a,v)
    return ui:write("0","LW",a,tostring(v),"UINT16",1)
end
-- 仅模拟独立单泵回路的供回水压差。实测压差直接读点，不用本段推算，也不写传感器。
-- 500 ms 一次，按运行反馈向目标收敛。跳闸与正常停泵都卸压，恢复条件不建立压差。
local function updateDemoDP()
    local fb, dp = readLW("18"), readLW("8")
    if (fb~=0 and fb~=1) or not dp or dp>400 then return end
    local target = fb==1 and 215 or 0
    if dp==target then return end
    local nextDP = target + math.floor((dp-target)*0.4 + 0.5)
    if not writeLW("8",nextDP) then return false end
end
local function status()
    local trip,fail,press,level,fb = readLW("2"),readLW("4"),readLW("8"),readLW("16"),readLW("18")
    local run = fb == 1
    local reason
    if trip == nil or fail == nil or level == nil or level > 100 or (fb ~= 1 and fb ~= 0) then reason="等待有效反馈"
    elseif trip ~= 0 then reason="过载保护未复位"
    elseif fail ~= 0 or not press or press > 400 then reason="PT-01  压力信号无效"
    elseif level < 20 then reason="补水箱液位低" end
    if moving ~= run then
        local ok = true
        for _,id in ipairs(pipes) do
            local idle=id:find("pw_supply") and "#FF7515" or ((id:find("pw_discharge") or id=="pw_lift") and "#1288EF" or "#05BBE7")
            if ui:setProp(id,"pipe.flow_symbol_color_override",run and "#EBFFFF" or idle) ~= 1 then ok=false end
            if ui:setProp(id,"pipe.enable_flow",run and "true" or "false") ~= 1 then ok=false end
        end
        if ok then moving=run end
    end
    ui:set("pw_pump_status",run and "P-01    运行中" or (fb==0 and "P-01    已停止" or "P-01    未知"))
    ui:set("fa_pressure",fail==0 and press and press<=400 and ("压差  "..press.." kPa") or "--  kPa")
    ui:set("fa_level",level and level<=100 and (level.."%") or "--")
    local warning=level and level<20 or false
    if low ~= warning then
        ui:setProp("pw_sight","fillColor",warning and "#FAA822" or "#08ADC6")
        ui:setTextColor("fa_level",warning and 0xFFC94E or 0x6CE4FF)
        low=warning
    end
    ui:set("fa_lock",reason and "启动联锁" or "运行许可")
    ui:set("fa_reason",reason or (run and "运行反馈正常" or "条件满足，等待启动"))
    ui:set("request",run and "停止" or "启动")
    local disabled=not run and reason~=nil
    if disabled~=blocked then
        blocked=disabled
        if disabled then ui:disable("request") else ui:enable("request") end
    end
    if disabled then
        ui:setProp("request","backgroundColor","#374658")
    else
        ui:setProp("request","backgroundColor",run and "#842631" or "#08689F")
    end
    return run,reason
end
function pwInit() status() end
function pwTick()
    local updated = updateDemoDP()
    status()
    if updated==false then ui:set("fa_reason","压差模拟写入失败") end
end
local function sample(trip,loss,level)
    if not (writeLW("6",0) and writeLW("18",0) and writeLW("2",trip) and writeLW("4",loss)
        and writeLW("16",level)) then
        ui:set("fa_reason","本地样本写入失败")
        return
    end
    status()
end
function onClickinject() sample(1,1,16) end
function onClickrecover() sample(0,0,68) end
function onClickrequest()
    local run,reason = status()
    if not run and reason then return end
    local v=run and 0 or 1
    if not (writeLW("6",v) and writeLW("18",v)) then
        ui:set("fa_reason","本地命令写入失败")
        return
    end
    status()
end
