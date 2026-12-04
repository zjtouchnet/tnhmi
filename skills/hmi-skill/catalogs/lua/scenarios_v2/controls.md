# 控件读取、写入、启用、显示和批量操作

适合表单初始化和多个控件联动。

## 适用条件与选择建议

适合表单初始化和多个控件联动。

## 设计器准备

准备 cm1、cm2 和 status_text。cm1、cm2 可以是输入控件，status_text 可以是只读文本控件。批量操作前先确认每个编号确实存在。

## 完整脚本

```lua
local code = ui:get('cm1')

ui:set('cm2', code)
ui:disable('cm1')
ui:enable('cm1')
ui:setReadOnly('cm2', true)
ui:setToolTip('cm2', '由 cm1 同步的设备编号')
ui:hide('status_text')
ui:set('status_text', '已同步：' .. code)
ui:show('status_text')
ui:focus('cm2')
```

## 事件挂接

读取 cm1 后写入 cm2；示例同时演示启用、禁用、显示、隐藏、聚焦、只读和提示设置。实际项目中保留需要的操作，避免无意义地来回切换状态。

## 正常、空结果和错误结果

cm2 显示 cm1 的值；status_text 显示处理结果；不存在的控件应在设计阶段修正编号。

## 常见错误与排查

get 只能读取控件当前文本；表格、树和列表应使用对应的 getGrid、getTree、getListView，而不是把它们当普通文本控件。

## 相关 API

`CUILuaUtil.get`, `CUILuaUtil.set`, `CUILuaUtil.enable`, `CUILuaUtil.disable`, `CUILuaUtil.show`, `CUILuaUtil.hide`, `CUILuaUtil.focus`, `CUILuaUtil.setReadOnly`, `CUILuaUtil.setToolTip`
