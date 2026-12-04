# 页面周期脚本与关闭清理

为轻量页面刷新配置页面级计时器；计时回调在界面线程执行，应保持短小。

## 适用条件与选择建议

页面只需定期更新轻量文本或控件状态时使用。计时脚本不适合 PLC、数据库、网络轮询或耗时计算；这些工作需使用有界、可取消的专用路径。

## 设计器准备

在页面属性的生命周期设置中启用 Init Script、End Script 和 User Timer Script，将周期设为适合画面的值（示例 1000 ms）。把 page_init()、page_end()、page_tick() 分别填入三个脚本框。页面 Lua 放置 status_text 文本控件和 reset_timer 按钮；按钮控件 ID 必须是 reset_timer。

## 完整脚本

```lua
local tick_count = 0
local closing = false

function page_init()
    tick_count = 0
    closing = false
    ui:set('status_text', '就绪')
end

function page_tick()
    if closing then return end
    tick_count = tick_count + 1
    ui:set('status_text', '页面刷新次数：' .. tick_count)
end

function page_end()
    closing = true
end

function onClickreset_timer()
    tick_count = 0
    ui:set('status_text', '计数已重置')
end
```

## 事件挂接

页面 Lua 先定义具名函数；生命周期脚本框显式调用它们。运行端按已注册控件 ID 自动查找 onClick<id>，所以 reset_timer 对应 onClickreset_timer。成功关闭时运行端停止页面定时器；结束回调只做同步清理，不启动新任务。

## 正常、空结果和错误结果

页面打开后显示就绪；每次周期回调更新计数；点击 reset_timer 将计数归零；页面成功关闭后不再触发周期回调。

## 常见错误与排查

生命周期函数不会因名称自动挂接：必须在对应页面属性脚本框中调用。计时回调运行在界面线程，不能放同步 PLC/数据库/网络 I/O、等待循环或长计算。不要用 ui:setClose 注册关闭回调；它只改变页面是否可关闭。

## 相关 API

`CUILuaUtil.set`
