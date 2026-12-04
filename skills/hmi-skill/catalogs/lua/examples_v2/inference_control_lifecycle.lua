local infer = CTNLuaInfer()
if not infer:isSupported() then
    ui:tip('此运行端没有 Lua 推理后端；本示例不会启动推理')
    return
end
if not infer:setWnd(ui:getDialogName(), 'infer1') then
    ui:warn(infer:lastError())
    return
end

function startInference()
    if ui:getSetting('inference_enabled') ~= '1' then
        ui:warn('推理操作尚未启用')
        return
    end
    if not ui:msgConfirm('推理确认', '将启动当前推理控件的已配置模型和图像源，是否继续？') then
        return
    end
    if not infer:start() then
        ui:warn(infer:lastError())
        return
    end
    ui:set('status_text', '推理启动请求已接受；稍后检查状态和错误')
end

function readInferenceResult()
    if not infer:isRunning() then
        ui:tip('推理工作线程尚未运行')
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
    ui:set('status_text', '推理已停止')
end

ui:setClickEvent('start_inference', 'startInference')
ui:setClickEvent('read_inference', 'readInferenceResult')
ui:setClickEvent('stop_inference', 'stopInference')
