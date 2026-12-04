-- Keep the text input editable and apply only valid integer submissions.
-- @lua-template-config
local inputId, resultLabelId, statusLabelId = "quantity_input", "accepted_quantity", "validation_status"
local minimum, maximum = 1, 999
local acceptedText, rejectedText = "已应用", "请输入1到999的整数"
-- @lua-template-config-end

function onClickapply_button()
    local raw = ui:get(inputId)
    local value = type(raw) == "string" and string.match(raw, "^[0-9]+$") and tonumber(raw)
    if not value or value < minimum or value > maximum then
        ui:set(statusLabelId, rejectedText)
        return
    end
    ui:set(resultLabelId, tostring(value))
    ui:set(statusLabelId, acceptedText)
end
