# 远程数据库参数化查询、空结果和错误处理

用于只读查询，不拼接用户输入。

## 适用条件与选择建议

用于只读查询，不拼接用户输入。

## 设计器准备

配置远程数据库连接，准备 cm1、grid1、status_text。查询条件来自 cm1；服务端 SQL 使用命名参数，不能把输入值直接拼入 SQL。

## 完整脚本

```lua
if not db:isLogin() and not db:login() then
    ui:warn('远程数据库连接失败：' .. db:error())
    return
end

local rows = CSelectHelp()
local sql = 'SELECT code,name,state FROM demo_record WHERE code=:code<char[52]>'
local parameter = CParamString()
parameter:add(ui:get('cm1'))

local count = db:select(sql, parameter:toString(), rows)
local grid = ui:getGrid('grid1')
if not grid then
    ui:warn('未找到表格 grid1')
    return
end

if count < 0 then
    ui:warn('查询失败：' .. db:error())
    return
end

if count == 0 then
    grid:deleteAllRow()
    ui:tip('没有符合条件的数据')
    return
end

grid:setHelp(rows)
ui:set('status_text', '查询成功：' .. count .. ' 行')
```

## 事件挂接

查询按钮读取条件并执行只读 select；负数表示失败，零表示空结果，正数才刷新表格。空结果应清空旧表格，避免用户误以为旧数据仍是本次查询结果。

## 正常、空结果和错误结果

成功显示查询行数；空结果清空 grid1 并提示；数据库错误显示 db:error，后续不访问 rows 中不存在的行。

## 常见错误与排查

先确认 db 登录状态和权限；参数必须使用 :code<char[52]> 这样的格式，不使用 ?；不要用固定客户表名替代项目实际表结构。

## 相关 API

`LuaICE.isLogin`, `LuaICE.login`, `LuaICE.select`, `LuaICE.error`, `CParamString.add`, `CLuaGridUtil.deleteAllRow`, `CLuaGridUtil.setHelp`
