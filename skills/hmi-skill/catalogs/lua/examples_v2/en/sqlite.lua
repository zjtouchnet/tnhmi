local sqlite = CTNLuaSQLiteUtil()
if not sqlite:login(':memory:', true, false) then
    ui:warn('Could not open temporary SQLite: ' .. sqlite:lastError())
    return
end

if not sqlite:execSQL('CREATE TABLE demo_record(code TEXT PRIMARY KEY,name TEXT)', '') then
    ui:warn('Could not create the test table: ' .. sqlite:lastError())
    return
end

if not sqlite:begin() then
    ui:warn('begin failed: ' .. sqlite:lastError())
    return
end

local parameter = CParamString()
parameter:add('A001')
parameter:add('Device 1')
local ok = sqlite:execSQL(
    'INSERT INTO demo_record(code,name) VALUES(:code<char[52]>,:name<char[100]>)',
    parameter:toString()
)
if not ok then
    local writeError = sqlite:lastError()
    local rolledBack = sqlite:rollback()
    if rolledBack then
        ui:warn('Write failed; rollback returned success: ' .. writeError)
    else
        ui:warn('Write failed and rollback was not confirmed: ' .. writeError .. '; current error: ' .. sqlite:lastError())
    end
    return
end

if not sqlite:commit() then
    local commitError = sqlite:lastError()
    local rolledBack = sqlite:rollback()
    if rolledBack then
        ui:warn('Commit failed; rollback returned success: ' .. commitError)
    else
        ui:warn('Commit failed and rollback was not confirmed: ' .. commitError .. '; read back before retrying any write.')
    end
    return
end

local rows = CSelectHelp()
local count = sqlite:select('SELECT code,name FROM demo_record ORDER BY code', rows)
if count < 0 then
    ui:warn('Read-back after commit failed: ' .. sqlite:lastError())
    return
end
if count == 0 then
    ui:warn('Commit reported success, but read-back was empty; reconcile the state.')
    return
end
ui:tip('Read back ' .. count .. ' row(s): ' .. rows:valueString(0, 'code', true) .. ' / ' .. rows:valueString(0, 'name', true))
