# 远程数据库新增、修改、删除和事务处理

将一组写操作作为服务端批次提交。

## 适用条件与选择建议

将一组写操作作为服务端批次提交。

## 设计器准备

配置测试数据库，并确认 demo_record 是允许测试写入的表。执行按钮必须设置明确的确认弹窗；生产项目还应根据实际数据库事务能力和权限补充回滚策略。

## 完整脚本

```lua
if not ui:msgConfirm('确认写入', '将更新测试数据，是否继续？') then
    return
end

if not db:isLogin() and not db:login() then
    ui:warn('远程数据库连接失败：' .. db:error())
    return
end

local batch = CSQLBatchStringHelp()

local insertParam = CParamString()
insertParam:add('A001')
insertParam:add('设备一')
batch:inSQL(
    'INSERT INTO demo_record(code,name) VALUES(:code<char[52]>,:name<char[100]>)',
    insertParam:toString()
)

local updateParam = CParamString()
updateParam:add('设备一（已更新）')
updateParam:add('A001')
batch:inSQL(
    'UPDATE demo_record SET name=:name<char[100]> WHERE code=:code<char[52]>',
    updateParam:toString()
)

local deleteParam = CParamString()
deleteParam:add('A001')
batch:inSQL(
    'DELETE FROM demo_record WHERE code=:code<char[52]>',
    deleteParam:toString()
)

local errorText = CTNString()
local ok = db:execSQLBatch(batch:toString(), errorText)
if not ok then
    ui:warn('数据库批次失败：' .. errorText:get())
    return
end

ui:tip('数据库批次执行完成')
```

## 事件挂接

用户确认后用 CSQLBatchStringHelp 逐条加入命名参数 SQL，再通过 batch:toString() 交给 db:execSQLBatch。任何一条失败都停止后续界面更新。

## 正常、空结果和错误结果

批次成功后提示完成；失败时显示错误对象内容，并不假设数据库已经部分成功。

## 常见错误与排查

本平台 SQL 参数使用 :name<char[100]> 格式，不使用 ?；不要把 toAllSQL 的内部拼接结果当成普通单条 SQL；实际项目应以运行端事务实现为准。

## 相关 API

`LuaICE.isLogin`, `LuaICE.login`, `CSQLBatchStringHelp.inSQL`, `CSQLBatchStringHelp.toString`, `LuaICE.execSQLBatch`, `CParamString.add`, `CTNString.get`, `CUILuaUtil.msgConfirm`
