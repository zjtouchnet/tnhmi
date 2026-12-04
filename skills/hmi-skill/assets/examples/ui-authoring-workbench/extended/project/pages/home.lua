-- home.lua / 页面脚本：净化单元 · UI交互演示
-- 仅做本机界面状态演示：不写设备点位、不写历史、不新增定时器。
-- 事件连接方式：运行端自动命名约定 onClick + widgetId（btn_start / btn_stop / btn_apply）。
-- 回调没有自动位置参数，输入值统一用 ui:get 读取。

-- 运行状态的小面积状态色由 run_state 开关承担，文字由 run_status 承担，颜色不单独表达含义。
local function apply_run_state(running)
    if running then
        ui:set("run_status", "运行（UI演示）")
        ui:set("run_state", 1)
    else
        ui:set("run_status", "停止（UI演示）")
        ui:set("run_state", 0)
    end
end

-- 启动：只改变界面显示状态，不启动任何设备
function onClickbtn_start()
    apply_run_state(true)
end

-- 停止：只改变界面显示状态，不停止任何设备
function onClickbtn_stop()
    apply_run_state(false)
end

-- 应用：读取输入并校验范围，合法回显数值，非法回显提示
function onClickbtn_apply()
    local raw = ui:get("input_value")
    local value = tonumber(raw)
    if not value or value ~= value or value < 0 or value > 100 then
        ui:set("apply_status", "请输入0到100的数值")
        return
    end
    ui:set("apply_status", "已应用: " .. tostring(value))
end

-- 重置输入：把输入框写回字符串 "0" 并回显已重置；不触碰 run_state / run_status
function onClickbtn_reset_input()
    ui:set("input_value", "0")
    ui:set("apply_status", "已重置")
end

-- 进入工艺总览：replace 方式替换当前页；返回 true 只代表已接受，仍需看实际页面
function onClickbtn_open_overview()
    if not ui:executeAction("page.navigate", { target = "overview", navigationMode = "replace" }) then
        ui:set("run_status", "跳转「工艺总览」未成功，请重试")
    end
end