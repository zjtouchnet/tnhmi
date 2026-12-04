# PLC 地址读取、写入确认、错误处理和设备限制

适合一次性直接地址操作，不用于周期刷新。

## 适用条件与选择建议

适合一次性直接地址操作，不用于周期刷新。

## 设计器准备

在设计器配置测试设备，并核对该设备允许的地址段、地址格式、数据类型和单次长度。示例使用安全读取；写入开关默认关闭，联调前必须由负责人确认。

## 完整脚本

```lua
local device = ui:getSetting('demo_device_id')
if device == '' then
    ui:warn('未配置测试设备')
    return
end

local value = ui:read(device, 'DBW', '0', 'INT16', 1)
if value == nil then
    ui:warn('PLC 读取失败：' .. ui:luaError())
    return
end
ui:set('status_text', tostring(value))

if not ui:msgConfirm('PLC 写入确认', '确认写入测试地址？') then
    return
end

local allowWrite = false
if not allowWrite then
    ui:warn('写入安全开关未打开')
    return
end

if not ui:write(device, 'DBW', '0', '1', 'INT16', 1) then
    ui:warn('PLC 写入失败：' .. ui:luaError())
end
```

## 事件挂接

读取按钮执行一次 read；确认弹窗通过且 allowWrite 被显式打开时才执行 write。设备、段、地址、类型必须与设备插件支持范围一致。

## 正常、空结果和错误结果

读成功显示值；读失败显示 luaError；写入默认不会执行，避免复制示例后误写现场设备。

## 常见错误与排查

直接地址不是采集变量编号；段名不能凭感觉填写；失败后读取 ui:luaError()，不要只判断返回值而丢失原因。

## 相关 API

`CUILuaUtil.read`, `CUILuaUtil.write`, `CUILuaUtil.luaError`, `CUILuaUtil.msgConfirm`, `CUILuaUtil.set`
