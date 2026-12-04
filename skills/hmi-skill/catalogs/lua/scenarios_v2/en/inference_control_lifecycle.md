# Start, Inspect, and Stop an Existing Inference Control

CTNLuaInfer binds an inference control already configured in the designer. It does not create a camera object; the control owns its model and input-source configuration.

## When to Use

Lua needs to control an inference widget already configured in the designer. Camera or image source, model, and bindings remain owned by the widget configuration.

## Designer Preparation

Prepare infer1, status_text, the start_inference, read_inference, and stop_inference buttons, and inference_enabled. This example uses a project-contained still-image source; a live-camera source may start when the control becomes visible.

## Complete Script

```lua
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
```

## Event Wiring

Check isSupported and bind infer1 first. This example uses a still image inside the project. The Start button requires explicit confirmation; the result button reads the current snapshot and Stop calls stop.

## Results

A Linux runtime may start a real inference worker. A successful start means the request was accepted; the model or source can still fail asynchronously. isRunning, lastError, getResult, and getClasses expose state and the latest snapshot.

## Common Problems

On Windows, isSupported is false and the other CTNLuaInfer methods are compatibility no-ops; do not infer that a camera opened. A live camera source may start when its control becomes visible, before Lua calls start. Configure and validate it only on an authorized test page. Lua has no separate camera-control class.

## Limits and Safety

- This example uses a project-contained image source to avoid camera access.
- The configured control can start a live source on show; keep that source disabled or use an image for a no-device exercise.
- The Lua binding exposes CTNLuaInfer and CTNLuaPlayer, not CTNLuaAudio or CTNLuaCamera.

## Related APIs

`CTNLuaInfer.isSupported`, `CTNLuaInfer.setWnd`, `CTNLuaInfer.start`, `CTNLuaInfer.isRunning`, `CTNLuaInfer.getResult`, `CTNLuaInfer.getClasses`, `CTNLuaInfer.lastError`, `CTNLuaInfer.stop`, `CSelectHelp.rows`, `CSelectHelp.valueString`, `CUILuaUtil.msgConfirm`, `CUILuaUtil.setClickEvent`
