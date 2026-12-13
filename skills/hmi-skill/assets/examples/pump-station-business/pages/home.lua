-- 循环泵站监控 · 页面脚本
-- 约定：只访问本地 HMI（deviceId "0"），不进行真实 PLC 或网络读写。
-- 普通开关和刷新按钮均显式注册 click，传全局函数名字符串。

local DEVICE_ID = "0"

-- 读取本地 UINT16 字地址，失败返回 nil（不把空读数伪装成演示数据）
local function readUint16(address)
    local raw = ui:read(DEVICE_ID, "LW", address, "UINT16", 1)
    if raw == nil or raw == "" then
        return nil
    end
    return tonumber(raw)
end

-- LW2 只能回读本地命令。设备是否运行须另接独立反馈点。
function updateRunState()
    local runValue = readUint16("2")
    local pressureValue = readUint16("0")

    local stateText = "未知"
    if runValue == 1 then
        stateText = "启动"
    elseif runValue == 0 then
        stateText = "停止"
    end

    local pressureText = "--"
    if pressureValue ~= nil then
        pressureText = tostring(pressureValue)
    end

    ui:set("run_state_label", "命令回读：" .. stateText .. " · 压力 " .. pressureText)
end

-- 显式注册的点击回调（无自动位置参数）
function onRefreshStatus()
    updateRunState()
end

-- 开关点击回调，写入尝试后回读本地 LW2。被动刷新不会触发此回调。
function onPumpSwitchChanged()
    updateRunState()
end

-- 事件注册：controlId 必须是本页真实 widgetId，函数必须是全局函数
ui:setClickEvent("refresh_status", "onRefreshStatus", ui)
ui:setClickEvent("pump_switch", "onPumpSwitchChanged", ui)
