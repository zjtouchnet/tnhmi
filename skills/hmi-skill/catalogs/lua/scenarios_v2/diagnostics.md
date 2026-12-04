# 日志、异常捕获、返回值检查和问题定位

为页面脚本建立统一的错误边界。

## 适用条件与选择建议

为页面脚本建立统一的错误边界。

## 设计器准备

准备 grid1 和 status_text，把 safe_refresh 绑定按钮或定时器。异常边界只负责捕获和报告；业务函数仍需检查每个 API 的返回值。

## 完整脚本

```lua
local function refresh()
    local grid = ui:getGrid('grid1')
    if not grid then
        error('未找到表格 grid1')
    end

    local rows = CSelectHelp()
    local count = db:select('SELECT code,name FROM demo_record', '', rows)
    if count < 0 then
        error(db:error())
    end

    grid:setHelp(rows)
    return count
end

function safe_refresh()
    local ok, result = xpcall(refresh, debug.traceback)
    if not ok then
        cutil:log(TN_ERR, result)
        ui:warn(result)
        return
    end

    ui:set('status_text', '刷新完成：' .. result .. ' 行')
end
```

## 事件挂接

refresh 中先校验控件和数据库结果，异常统一由 xpcall 捕获；记录日志后提示用户，不继续使用不完整的 rows。

## 正常、空结果和错误结果

成功时显示行数；数据库或控件异常时记录 TN_ERR 并显示原因；脚本不会把错误当成正常数据刷新。

## 常见错误与排查

不要只用 print 代替错误处理；生产项目应避免把敏感 SQL 或凭据写入日志；luaError、lastError 和 db:error 要在错误发生后立即读取。

## 相关 API

`LuaICE.select`, `LuaICE.error`, `cutil.log`, `debug.traceback`, `CUILuaUtil.warn`, `CLuaGridUtil.setHelp`
