# 加载公共 Lua 模块并复用页面函数

公共函数登记在工程 commonFunctions，通过发布的函数名加载，不复制到每个页面。

## 适用条件与选择建议

公共函数登记在工程 commonFunctions，通过发布的函数名加载，不复制到每个页面。

## 设计器准备

在工程 commonFunctions 登记 moduleCode=common_helpers、functions=['format_state'] 和定义该全局函数的 luaSource；准备 state_text。ui:use 的 key 是 format_state，不是孤立文件名或模块代码。

## 完整脚本

```lua
if not ui:use('format_state') then
    ui:warn(ui:luaError())
    return
end

if type(format_state) ~= 'function' then
    ui:warn('公共脚本未定义 format_state')
    return
end

local ok, state = pcall(format_state, 'running')
if not ok then
    ui:warn(state)
    return
end
ui:set('state_text', state)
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

`CUILuaUtil.use`, `CUILuaUtil.luaError`, `CUILuaUtil.warn`, `CUILuaUtil.set`
