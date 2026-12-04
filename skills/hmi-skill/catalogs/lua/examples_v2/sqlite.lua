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
