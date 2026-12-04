-- UTF-8. This example never writes a device or opens a network connection.
-- Public host calls use ':'; event handlers below are GLOBAL, without arguments.
local grid = CLuaGridUtil() -- new_local / GC-owned wrapper, reused for this page.
local updatingGrid = false

local function showStatus(message)
    if not ui:set("status_label", tostring(message)) then
        print("status_label unavailable: " .. tostring(message))
    end
end

-- Pure function: easy to test without a device, UI or installed TN program.
local function calculateValue(raw, gainText)
    local value, gain = tonumber(raw), tonumber(gainText)
    if value == nil then return nil, "原始值不是数字" end
    if gain == nil then return nil, "倍率不是数字" end
    if gain < 0 or gain > 100 then return nil, "倍率须在 0 到 100 之间" end
    return value * gain, nil
end

function refresh_local_value()
    local raw = ui:read("0", "LW", "0", "UINT16", 1)
    local result, err = calculateValue(raw, ui:get("gain_input"))
    if result == nil then
        ui:set("calculated_label", "读取/计算失败")
        showStatus(err .. "；不会用演示数据替代实际读数")
        return
    end
    local display = "LW0=" .. raw .. "；计算结果=" .. tostring(result)
    if not ui:set("calculated_label", display) then
        showStatus("计算完成，但结果控件更新失败")
        return
    end
    showStatus("本次只读本地值，没有写入任何地址")
end

local function macroResult(code, message)
    local result = CIntent()
    result:set("code", tostring(code))
    result:set("error", message or "")
    return result
end

-- 名称：示例批次名称
-- 功能：调用只读文本函数规范化批次名称，返回明确的 CIntent 状态。
function tn_demo_label()
    local ok, text = pcall(function()
        return cutil:trim(ui:get("name_input"), " \t")
    end)
    if not ok then
        showStatus("文本函数执行异常：" .. tostring(text))
        return macroResult(-1, "文本函数执行异常：" .. tostring(text))
    end
    if text == "" then
        showStatus("批次名称不能为空")
        return macroResult(-2, "批次名称不能为空")
    end
    if not ui:set("name_result", text) then
        showStatus("批次结果控件更新失败")
        return macroResult(-3, "批次结果控件更新失败")
    end
    local result = macroResult(0, "")
    result:set("value", text)
    showStatus("文本宏完成：" .. text)
    return result
end

function normalize_name()
    local result = tn_demo_label()
    local code = tonumber(result:get("code"))
    if code == nil or code < 0 then
        showStatus("宏未成功：" .. result:get("error"))
        return
    end
    showStatus("已检查 CIntent：code=" .. tostring(code) .. "，value=" .. result:get("value"))
end

function load_sample_rows()
    if updatingGrid then return end
    updatingGrid = true
    local ok, message = pcall(function()
        grid:setWnd(ui:getDialogName(), "samples_grid") -- void return
        if grid:colCount() ~= 3 then error("samples_grid 不存在或列定义不正确") end
        local rows = CSelectHelp()
        rows:addFieldMult("code,name,value")
        rows:addStringLine3("A01", "温度演示（非真实采集）", "21")
        rows:addStringLine3("A02", "压力演示（非真实采集）", "8")
        grid:setHelp(rows) -- CSelectHelp overload is void, NOT boolean.
        -- setHelp rebuilds columns; restore readable captions/widths afterwards.
        grid:setColName(0, "代码")
        grid:setColName(1, "演示名称")
        grid:setColName(2, "演示值")
        grid:setColWidth(0, 230)
        grid:setColWidth(1, 800)
        grid:setColWidth(2, 380)
        if grid:rowCount() ~= 2 then error("装载后的表格不是两行") end
        ui:set("selected_label", "请选择表格中的一行")
    end)
    updatingGrid = false -- Always reset, including the error path.
    if not ok then
        showStatus("填表失败：" .. tostring(message))
        return
    end
    showStatus("两行演示数据已装载；重复点击会替换数据，不会追加重复行")
end

function show_selected_row()
    if updatingGrid then return end
    local row = grid:getSelectedRow() -- No row argument is supplied to this callback.
    if row < 0 or row >= grid:rowCount() then
        ui:set("selected_label", "未选择行")
        return
    end
    local code = grid:getValue(row, "code")
    local name = grid:getValue(row, "name")
    local value = grid:getValue(row, "value")
    ui:set("selected_label", "行号=" .. tostring(row) .. "；" .. code .. " / " .. name .. " / " .. value)
end

ui:setClickEvent("refresh_button", "refresh_local_value")
ui:setClickEvent("normalize_button", "normalize_name")
ui:setClickEvent("macro_button", "tn_demo_label")
ui:setClickEvent("reload_button", "load_sample_rows")
ui:setGridRowSelChangeEvent("samples_grid", "show_selected_row")
-- Deliberately do not read a device in value-change callbacks or page load.
load_sample_rows()
