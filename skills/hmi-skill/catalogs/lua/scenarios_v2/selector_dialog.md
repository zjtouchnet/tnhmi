# 基础资料选择对话框的输入、取消和回填闭环

用于弹出候选列表、支持取消并把选中值回填到当前页面，不重复实现对话框交互。

## 适用条件与选择建议

用于弹出候选列表、支持取消并把选中值回填到当前页面，不重复实现对话框交互。

## 设计器准备

准备 selector_dialog、code_edit、name_edit，并约定返回 code、name。

## 完整脚本

```lua
function choose_record()
    local input = CIntent()
    input:set('keyword', ui:get('code_edit'))
    local output = CIntent()
    ui:openDialog('selector_dialog', input, output, '选择基础资料')
    if not ui:dialogOK(output) then
        return
    end
    ui:set('code_edit', output:get('code'))
    ui:set('name_edit', output:get('name'))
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

`CIntent.set`, `CIntent.get`, `CUILuaUtil.get`, `CUILuaUtil.openDialog`, `CUILuaUtil.dialogOK`, `CUILuaUtil.set`
