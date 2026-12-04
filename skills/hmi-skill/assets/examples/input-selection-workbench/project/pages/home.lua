-- home.lua / 输入与选择测试台
-- 仅本机界面状态演示：不写设备点位、不写历史、不新增定时器。
-- 事件连接方式：运行端自动命名约定 onClick + widgetId（btn_apply / btn_reset）。
-- 回调没有自动位置参数，输入值统一用 ui:get 读取。
-- 非法输入不改变已应用值；复位恢复初值并反馈。

-- 初值常量
local INIT_TEMP = "25.5"
local INIT_ALLOW = "1"
local INIT_MODE_MANUAL = "1"
local INIT_MODE_AUTO = "0"
local INIT_GEAR = "mid"
local INIT_SLIDER = "60"

-- 档位保存值到显示文字映射
local GEAR_TEXT = {
    low = "低档",
    mid = "中档",
    high = "高档",
    ["低档"] = "低档",
    ["中档"] = "中档",
    ["高档"] = "高档",
}

-- 应用：读取所有输入并校验，合法时回显，非法时提示且不改变已应用值
function onClickbtn_apply()
    -- 允许操作检查：未勾选时拒绝并提示，保持所有已应用结果
    local allow = ui:get("allow_op")
    if allow ~= "1" then
        ui:set("status_feedback", "未勾选允许操作，应用被拒绝")
        return
    end
    local allow_text = "允许"

    -- 读取温度（0-100，浮点）
    local temp_raw = ui:get("temp_input")
    local temp = tonumber(temp_raw)
    if not temp or temp ~= temp or temp < 0 or temp > 100 then
        ui:set("status_feedback", "温度非法：请输入 0 到 100 的数值")
        return
    end

    -- 读取运行模式（radiobutton，buttonGroup "run_mode"）
    local mode_manual = ui:get("mode_manual")
    local mode_auto = ui:get("mode_auto")
    local mode_text
    if mode_manual == "1" then
        mode_text = "手动"
    elseif mode_auto == "1" then
        mode_text = "自动"
    else
        mode_text = "未选择"
    end

    -- 读取控制档位（combobox，value 为保存值或显示文字）
    local gear = ui:get("gear_select")
    local gear_text = GEAR_TEXT[gear] or "未选择"

    -- 读取输出强度（slider，0-100）
    local slider_raw = ui:get("output_slider")
    local slider = tonumber(slider_raw)
    if not slider or slider ~= slider or slider < 0 or slider > 100 then
        ui:set("status_feedback", "输出强度非法：请输入 0 到 100 的数值")
        return
    end

    -- 全部合法，回显
    ui:set("result_temp", string.format("%.1f", temp))
    ui:set("result_allow", allow_text)
    ui:set("result_mode", mode_text)
    ui:set("result_gear", gear_text)
    ui:set("result_slider", tostring(slider))
    ui:set("status_feedback", "已应用")
end

-- 复位：恢复所有初值并反馈
function onClickbtn_reset()
    ui:set("temp_input", INIT_TEMP)
    ui:set("allow_op", INIT_ALLOW)
    ui:set("mode_manual", INIT_MODE_MANUAL)
    ui:set("mode_auto", INIT_MODE_AUTO)
    ui:set("gear_select", INIT_GEAR)
    ui:set("output_slider", INIT_SLIDER)
    -- 复位结果区
    ui:set("result_temp", "尚未应用")
    ui:set("result_allow", "尚未应用")
    ui:set("result_mode", "尚未应用")
    ui:set("result_gear", "尚未应用")
    ui:set("result_slider", "尚未应用")
    ui:set("status_feedback", "已复位到初值")
end

-- 档位轮换：低→中→高→低循环，只改草稿，应用后才更新结果区
function onClickbtn_gear_next()
    local current = ui:get("gear_select")
    local next
    if current == "low" or current == "低档" then
        next = "mid"
    elseif current == "mid" or current == "中档" then
        next = "high"
    elseif current == "high" or current == "高档" then
        next = "low"
    else
        next = "low"
    end
    ui:set("gear_select", next)
    ui:set("status_feedback", "档位已轮换为 " .. (GEAR_TEXT[next] or next) .. "（草稿，应用后生效）")
end
