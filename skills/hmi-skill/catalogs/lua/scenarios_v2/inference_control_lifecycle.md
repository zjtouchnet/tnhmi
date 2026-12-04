# 现有推理控件的启动、状态与结果读取

CTNLuaInfer 绑定设计器中已有的推理控件；它不创建摄像头对象，模型和输入源仍由控件配置管理。

## 适用条件与选择建议

需要从 Lua 控制设计器中已有的推理控件；摄像头/图像源、模型与绑定仍由控件配置管理。

## 设计器准备

准备 infer1、status_text、start_inference、read_inference、stop_inference 按钮和 inference_enabled 设置。此示例使用项目内静态图像源；若配置实时相机，控件可在页面显示时启动源采集。

## 完整脚本

```lua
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
```

## 事件挂接

先检查 isSupported 并绑定 infer1。示例用项目内静态图像源，启动按钮先做显式确认；结果按钮读取当前快照，停止按钮调用 stop。

## 正常、空结果和错误结果

Linux 运行端可能启动实际推理 worker；start 成功表示启动请求被接受，模型或输入源仍可能异步失败。isRunning、lastError、getResult 和 getClasses 反映运行状态与最近快照。

## 常见错误与排查

Windows 当前 isSupported=false，其他 CTNLuaInfer 方法是兼容空操作；不要据此声称摄像头已打开。实时相机源可能在控件显示时就开始采集，即使 Lua 尚未调用 start；只在已授权的测试页配置并验证。Lua 没有独立摄像头控制类。

## 限制与安全边界

- 本例使用项目内静态图像源，不访问摄像头。
- 控件显示时可能启动已配置的实时源；无设备练习时使用图像源，并关闭实时源。
- Lua 绑定导出 CTNLuaInfer 和 CTNLuaPlayer，没有 CTNLuaAudio 或 CTNLuaCamera。

## 相关 API

`CTNLuaInfer.isSupported`, `CTNLuaInfer.setWnd`, `CTNLuaInfer.start`, `CTNLuaInfer.isRunning`, `CTNLuaInfer.getResult`, `CTNLuaInfer.getClasses`, `CTNLuaInfer.lastError`, `CTNLuaInfer.stop`, `CSelectHelp.rows`, `CSelectHelp.valueString`, `CUILuaUtil.msgConfirm`, `CUILuaUtil.setClickEvent`
