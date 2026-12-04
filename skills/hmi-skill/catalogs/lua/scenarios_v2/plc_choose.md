# PLC 绑定、直接地址、采集变量和 sync_plc 的选择

周期显示优先绑定；按钮动作使用 Lua；块传输使用 sync_plc。

## 适用条件与选择建议

周期显示优先绑定；按钮动作使用 Lua；块传输使用 sync_plc。

## 设计器准备

先在设计器确认设备、采集点和绑定关系。示例 pointId 1001 仅供说明，替换为 device/*.json 文件中 points[].pointId 的实际值；Local HMI 点可见 device/local_hmi.json。周期显示优先使用控件绑定；按钮触发的一次性读取可使用 ui:read 或 ui:readByID；PLC 到 PLC 的连续块传输使用 sync_plc 原生控件。

## 完整脚本

```lua
function on_refresh_clicked()
    local pointId = '1001' -- 示例 pointId；替换为 device/*.json 文件中真实的 points[].pointId
    local value = ui:readByID(pointId)
    local readError = ui:luaError()
    if readError ~= '' then
        ui:warn('读取采集点失败：' .. readError)
        return
    end

    ui:set('status_text', tostring(value))
end
```

## 事件挂接

页面显示由绑定自动刷新；用户点击刷新按钮时才执行按需读取。脚本不创建虚假的 chart/grid 全局变量，也不在 GUI 线程写轮询死循环。

## 正常、空结果和错误结果

选择与场景匹配的机制：绑定负责周期显示，Lua 负责按需逻辑，sync_plc 负责配置化块传输。

## 常见错误与排查

不要用脚本模拟本应由绑定完成的周期刷新；readByID 参数必须是当前项目已注册的 pointId，而不是设备编号、名称、控件 ID 或地址。点位 ID 位于 device/*.json 文件的 points[].pointId 中；Local HMI 点位于 device/local_hmi.json。调用后立即读取 ui:luaError()；返回空字符串本身不一定表示失败。

## 相关 API

`CUILuaUtil.readByID`, `CUILuaUtil.luaError`, `CUILuaUtil.set`, `CUILuaUtil.warn`
