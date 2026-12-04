# Local SQLite Query, Write, Commit, and Rollback

Local SQLite Transaction: Check Each Write, Roll Back on Failure, and Read Back

## When to Use

Use only with an independently constructed SQLite object and a temporary :memory: database. The example does not use global ldb or write a project database file. Memory data disappears with the object and is not restart persistence.

## Designer Preparation

No external service or page control is required. Construct an independent CTNLuaSQLiteUtil() object. Call begin only when this connection has no existing transaction: its current implementation attempts commit before begin, so nested use is unsafe.

## Complete Script

```lua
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
```

## Event Wiring

When explicitly run, the example opens an in-memory database, creates a table, and checks begin, each execSQL, commit, and rollback result. It reads the committed row back with select. Any failed step stops subsequent writes.

## Results

On success, read back A001 / Device 1 and display the row count. On write failure, preserve the original error and check rollback's return. If commit fails, check rollback too; when rollback is not confirmed, do not claim the write was undone and read back before continuing.

## Common Problems

Treat begin/commit/rollback bools only as whether that operation reported success; a failure does not imply automatic rollback. Use lastError for local SQLite diagnostics. Do not pass LuaICE CSQLBatchStringHelp serialization as local execSQL parameters, and do not treat an in-memory database as persistent data.

## Related APIs

`CTNLuaSQLiteUtil.login`, `CTNLuaSQLiteUtil.execSQL`, `CTNLuaSQLiteUtil.begin`, `CTNLuaSQLiteUtil.commit`, `CTNLuaSQLiteUtil.rollback`, `CTNLuaSQLiteUtil.select`, `CTNLuaSQLiteUtil.lastError`, `CParamString.add`, `CParamString.toString`, `CSelectHelp.valueString`
