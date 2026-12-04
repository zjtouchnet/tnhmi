local infer = CTNLuaInfer()
if not infer:isSupported() then
    ui:tip('This runtime has no Lua inference backend; this example will not start inference')
    return
end
if not infer:setWnd(ui:getDialogName(), 'infer1') then
    ui:warn(infer:lastError())
    return
end

function startInference()
    if ui:getSetting('inference_enabled') ~= '1' then
        ui:warn('Inference is not enabled')
        return
    end
    if not ui:msgConfirm('Inference confirmation', 'Start the model and image source configured on this inference control?') then
        return
    end
    if not infer:start() then
        ui:warn(infer:lastError())
        return
    end
    ui:set('status_text', 'Inference start accepted; check state and errors shortly')
end

function readInferenceResult()
    if not infer:isRunning() then
        ui:tip('The inference worker is not running')
        return
    end
    local rows = CSelectHelp()
    if not infer:getClasses(rows) then
        ui:warn(infer:lastError())
        return
    end
    print(infer:getResult())
    for row = 0, rows:rows() - 1 do
        print(rows:valueString(row, 'label'), rows:valueString(row, 'confidence'))
    end
end

function stopInference()
    if not infer:stop() then
        ui:warn(infer:lastError())
        return
    end
    ui:set('status_text', 'Inference stopped')
end

ui:setClickEvent('start_inference', 'startInference')
ui:setClickEvent('read_inference', 'readInferenceResult')
ui:setClickEvent('stop_inference', 'stopInference')
