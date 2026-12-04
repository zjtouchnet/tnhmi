# Grid Query, Edit, Save, and Reload

Build a database-backed grid editor.

## When to Use

Build a database-backed grid editor.

## Designer Preparation

Prepare grid1 and status_text; bind load_rows to load and save_selected to Save.

## Complete Script

```lua
local function load_rows()
    local grid = ui:getGrid('grid1')
    if not grid then
        ui:warn('未找到表格 grid1')
        return false
    end

    local rows = CSelectHelp()
    local sql = 'SELECT code,name,state FROM demo_record WHERE code=:code<char[52]>'
    local parameter = CParamString()
    parameter:add(ui:get('cm1'))

    local count = db:select(sql, parameter:toString(), rows)
    if count < 0 then
        ui:warn('查询失败：' .. db:error())
        return false
    end

    grid:setHelp(rows)
    ui:set('status_text', '共 ' .. count .. ' 行')
    return true
end

function save_selected()
    local grid = ui:getGrid('grid1')
    if not grid then
        ui:warn('未找到表格 grid1')
        return
    end

    local row = grid:getSelectedRow()
    if row < 0 then
        ui:tip('请选择一行')
        return
    end

    local sql = 'UPDATE demo_record SET name=:name<char[100]> WHERE code=:code<char[52]>'
    local parameter = CParamString()
    parameter:add(grid:getValue(row, 'name'))
    parameter:add(grid:getValue(row, 'code'))

    if not db:execSQL(sql, parameter:toString()) then
        ui:warn('保存失败：' .. db:error())
        return
    end

    load_rows()
end

function add_record()
    local code = ui:get('cm1')
    local name = ui:get('cm2')
    if code == '' or name == '' then
        ui:tip('请输入编号和名称')
        return
    end

    local parameter = CParamString()
    parameter:add(code)
    parameter:add(name)
    parameter:add('待机')
    local sql = 'INSERT INTO demo_record(code,name,state) VALUES(:code<char[52]>,:name<char[100]>,:state<char[32]>)'
    if not db:execSQL(sql, parameter:toString()) then
        ui:warn('新增失败：' .. db:error())
        return
    end

    load_rows()
end

function delete_selected()
    local grid = ui:getGrid('grid1')
    if not grid then
        ui:warn('未找到表格 grid1')
        return
    end

    local row = grid:getSelectedRow()
    if row < 0 then
        ui:tip('请选择要删除的行')
        return
    end
    if not ui:msgConfirm('删除确认', '确认删除当前记录？') then
        return
    end

    local parameter = CParamString()
    parameter:add(grid:getValue(row, 'code'))
    local sql = 'DELETE FROM demo_record WHERE code=:code<char[52]>'
    if not db:execSQL(sql, parameter:toString()) then
        ui:warn('删除失败：' .. db:error())
        return
    end

    load_rows()
end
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

`LuaICE.select`, `LuaICE.execSQL`, `LuaICE.error`, `CParamString.add`, `CUILuaUtil.get`, `CUILuaUtil.msgConfirm`, `CLuaGridUtil.getSelectedRow`, `CLuaGridUtil.getValue`, `CLuaGridUtil.setHelp`
