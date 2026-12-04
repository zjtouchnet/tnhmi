# 运行时绑定按钮、输入值和选择变化事件

适合根据页面状态动态挂接事件，同时避免把函数调用结果误当函数名。

## 适用条件与选择建议

适合根据页面状态动态挂接事件，同时避免把函数调用结果误当函数名。

## 设计器准备

准备 refresh_button、filter_text、state_box 和 status_text。

## 完整脚本

```lua
function refresh_status()
    local filter = ui:get('filter_text')
    local state = ui:getBoxSelName('state_box')
    ui:set('status_text', filter .. ' / ' .. state)
end

ui:setClickEvent('refresh_button', 'refresh_status')
ui:setValueChangeEvent('filter_text', 'refresh_status')
ui:setSelChangeEvent('state_box', 'refresh_status')
```

## 事件挂接

按上面的说明把具名函数挂到页面加载、按钮、定时器或关闭事件；不要在 GUI 线程写轮询死循环。

## 正常、空结果和错误结果

- 操作成功并更新界面或状态。
- 空数据不会继续访问不存在的行。
- 错误会显示，后续写入或界面更新立即停止。

## 常见错误与排查

依次检查控件编号、项目设置、返回值和 luaError/lastError；目标未核对前保持写操作安全开关关闭。

## 相关 API

`CUILuaUtil.get`, `CUILuaUtil.getBoxSelName`, `CUILuaUtil.set`, `CUILuaUtil.setClickEvent`, `CUILuaUtil.setValueChangeEvent`, `CUILuaUtil.setSelChangeEvent`
