# Remote Insert, Update, Delete, and Transaction

Submit a write set as one server-side batch.

## When to Use

Submit a write set as one server-side batch.

## Designer Preparation

Configure a test DB and verify demo_record before clicking Save.

## Complete Script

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

## Event Wiring

Bind the named functions to page load, button, timer, or close events as described above. Do not run polling loops on the GUI thread.

## Results

- The operation completes and the UI/status is updated.
- Empty data is handled without indexing a missing row.
- Errors are displayed and subsequent writes or UI updates stop.

## Common Problems

Check control IDs, settings, return values, and luaError/lastError. Keep write switches disabled until the target is verified.

## Related APIs

`LuaICE.isLogin`, `LuaICE.login`, `CSQLBatchStringHelp.inSQL`, `CSQLBatchStringHelp.toString`, `LuaICE.execSQLBatch`, `CParamString.add`, `CTNString.get`, `CUILuaUtil.msgConfirm`
