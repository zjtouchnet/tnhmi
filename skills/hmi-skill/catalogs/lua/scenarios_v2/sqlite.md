# 本地 SQLite 查询、写入、提交和回滚

本地 SQLite 显式事务：逐条检查、失败回滚与提交后回读

## 适用条件与选择建议

仅用于当前运行端可构造的独立 SQLite 对象和 :memory: 临时数据库。示例不使用全局 ldb，也不写项目数据库文件；内存数据随对象销毁而消失，不代表重启持久化。

## 设计器准备

无需外部服务或页面控件。示例用公开的 CTNLuaSQLiteUtil() 构造形式创建独立对象；只在该连接没有既有事务时调用 begin。begin 的当前底层实现会先尝试 commit 再 begin，因此不要嵌套调用。

## 完整脚本

```lua
local sqlite = CTNLuaSQLiteUtil()
if not sqlite:login(':memory:', true, false) then
    ui:warn('临时 SQLite 打开失败：' .. sqlite:lastError())
    return
end

if not sqlite:execSQL('CREATE TABLE demo_record(code TEXT PRIMARY KEY,name TEXT)', '') then
    ui:warn('建测试表失败：' .. sqlite:lastError())
    return
end

if not sqlite:begin() then
    ui:warn('begin 失败：' .. sqlite:lastError())
    return
end

local parameter = CParamString()
parameter:add('A001')
parameter:add('设备一')
local ok = sqlite:execSQL(
    'INSERT INTO demo_record(code,name) VALUES(:code<char[52]>,:name<char[100]>)',
    parameter:toString()
)
if not ok then
    local writeError = sqlite:lastError()
    local rolledBack = sqlite:rollback()
    if rolledBack then
        ui:warn('写入失败，rollback 返回成功：' .. writeError)
    else
        ui:warn('写入失败且 rollback 未确认：' .. writeError .. '；当前错误：' .. sqlite:lastError())
    end
    return
end

if not sqlite:commit() then
    local commitError = sqlite:lastError()
    local rolledBack = sqlite:rollback()
    if rolledBack then
        ui:warn('commit 失败；rollback 返回成功：' .. commitError)
    else
        ui:warn('commit 失败且 rollback 未确认：' .. commitError .. '；先回读核对，不要重试写入。')
    end
    return
end

local rows = CSelectHelp()
local count = sqlite:select('SELECT code,name FROM demo_record ORDER BY code', rows)
if count < 0 then
    ui:warn('提交后回读失败：' .. sqlite:lastError())
    return
end
if count == 0 then
    ui:warn('提交已报告成功，但回读为空；先核对状态。')
    return
end
ui:tip('回读 ' .. count .. ' 行：' .. rows:valueString(0, 'code', true) .. ' / ' .. rows:valueString(0, 'name', true))
```

## 事件挂接

示例在被显式运行时打开内存库、建表，检查 begin、每条 execSQL、commit 和 rollback 返回值；写入成功后再 select 回读。任何一步失败都停止后续写入。

## 正常、空结果和错误结果

成功时回读 A001/设备一并显示行数；写入失败时保存原始错误并检查 rollback 返回值。commit 失败时也检查 rollback；若回滚未确认，不声称数据已撤销，并要求先回读核对。

## 常见错误与排查

只把 begin/commit/rollback 的 bool 当作该操作是否报告成功；不能从一次失败推断自动回滚。lastError 用于读取本地 SQLite 错误。不要用 LuaICE 的 CSQLBatchStringHelp 序列化串替代本地 execSQL 参数，也不要把内存库当作持久数据。

## 相关 API

`CTNLuaSQLiteUtil.login`, `CTNLuaSQLiteUtil.execSQL`, `CTNLuaSQLiteUtil.begin`, `CTNLuaSQLiteUtil.commit`, `CTNLuaSQLiteUtil.rollback`, `CTNLuaSQLiteUtil.select`, `CTNLuaSQLiteUtil.lastError`, `CParamString.add`, `CParamString.toString`, `CSelectHelp.valueString`
