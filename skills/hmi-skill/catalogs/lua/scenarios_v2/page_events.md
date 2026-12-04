# 页面加载、关闭和按钮事件

用于管理页面生命周期并在关闭前释放状态。

## 适用条件与选择建议

用于管理页面生命周期并在关闭前释放状态。

## 设计器准备

准备 status_text 和 cm1。在页面 lifecycle 中启用 enable_init_script、enable_end_script、enable_user_timer；initScriptBase64/closeScriptBase64/userTimerScriptBase64 分别保存 UTF-8 page_init()/page_end()/page_tick() 的 Base64，user_timer_interval_ms=1000。

## 完整脚本

```lua
local closing = false

function page_init()
    closing = false
    ui:set('status_text', '就绪')
end

function onClickcm1()
    ui:tip('按钮事件已触发')
end

function page_tick()
    ui:set('status_text', '定时刷新')
end

function page_end()
    if closing then
        return true
    end

    closing = true
    return true
end
```

## 事件挂接

页面脚本先定义函数，启用的生命周期脚本再显式调用它们；按钮使用 onClickcm1。ui:setClose 只设置可关闭性，不注册关闭事件。结束脚本中不启动新任务。

## 正常、空结果和错误结果

页面显示就绪状态；点击按钮可以看到事件提示；关闭流程不会重复执行。

## 常见错误与排查

关闭回调反复触发时检查 closing 状态；不要把 ui:setClose 当作普通控件隐藏接口。

## 相关 API

`CUILuaUtil.set`, `CUILuaUtil.tip`
