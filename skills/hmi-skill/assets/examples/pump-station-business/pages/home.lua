-- 循环泵站监控 · 页面脚本
-- 约定：只访问本地 HMI（deviceId "0"），不进行真实 PLC 或网络读写。
-- 事件采用显式注册：ui:setClickEvent / ui:setValueChangeEvent 传全局函数名字符串。

local DEVICE_ID = "0"

-- 读取本地 UINT16 字地址，失败返回 nil（不把空读数伪装成演示数据）
local function readUint16(address)
    local raw = ui:read(DEVICE_ID, "LW", address, "UINT16", 1)
    if raw == nil or raw == "" then
        return nil
    end
    return tonumber(raw)
end

-- 刷新运行状态文本：ui:read 两个本地地址，ui:set 更新一个控件
function updateRunState()
    local runValue = readUint16("2")
    local pressureValue = readUint16("0")

    local stateText = "已停止"
    if runValue == 1 then
        stateText = "运行中"
    elseif runValue == nil then
        stateText = "未知"
    end

    local pressureText = "--"
    if pressureValue ~= nil then
        pressureText = tostring(pressureValue)
    end

    ui:set("run_state_label", "状态：" .. stateText .. " · 压力 " .. pressureText)
end

-- 显式注册的点击回调（无自动位置参数）
function onRefreshStatus()
    updateRunState()
end

-- 开关值变化回调：切换后回读本地 LW2
function onPumpSwitchChanged()
    updateRunState()
end

-- 事件注册：controlId 必须是本页真实 widgetId，函数必须是全局函数
ui:setClickEvent("refresh_status", "onRefreshStatus", ui)
ui:setValueChangeEvent("pump_switch", "onPumpSwitchChanged", ui)
