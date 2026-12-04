# 按登录用户权限控制可见性和可编辑性

界面权限只负责交互限制，服务端写操作仍必须独立校验权限。

## 适用条件与选择建议

界面权限只负责交互限制，服务端写操作仍必须独立校验权限。

## 设计器准备

准备 edit_button、delete_button、price_edit；配置当前用户权限系统变量。

## 完整脚本

```lua
function apply_permissions()
    local can_edit = ui:getSysVar('permission.demo.edit') == '1'
    local can_delete = ui:getSysVar('permission.demo.delete') == '1'
    if can_edit then
        ui:enable('edit_button')
        ui:setReadOnly('price_edit', false)
    else
        ui:disable('edit_button')
        ui:setReadOnly('price_edit', true)
    end
    if can_delete then
        ui:show('delete_button')
    else
        ui:hide('delete_button')
    end
end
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

`CUILuaUtil.getSysVar`, `CUILuaUtil.enable`, `CUILuaUtil.disable`, `CUILuaUtil.setReadOnly`, `CUILuaUtil.show`, `CUILuaUtil.hide`
