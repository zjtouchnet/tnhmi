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
