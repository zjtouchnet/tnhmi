# 表格查询、编辑、保存和重新加载闭环

适合数据库表格维护页面。

## 适用条件与选择建议

适合数据库表格维护页面。

## 设计器准备

准备 grid1、cm1、status_text 和保存按钮。数据库表 demo_record 仅作为项目测试表名示例，正式项目必须替换为实际表结构，并为查询和写入准备对应权限。

## 完整脚本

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

## 事件挂接

页面加载调用 load_rows；保存按钮调用 save_selected；新增、删除按钮分别调用 add_record、delete_selected。每次写入成功后重新查询，避免界面快照与数据库不一致。

## 正常、空结果和错误结果

查询失败时保留原表格并显示 db:error；没有选中行时不写数据库；新增、修改、删除成功后都重新加载表格。

## 常见错误与排查

不要拼接用户输入，也不要使用问号参数；参数顺序必须与 SQL 中命名参数出现的顺序一致。真实维护页面还应补充主键重复、并发修改和权限错误提示。

## 相关 API

`LuaICE.select`, `LuaICE.execSQL`, `LuaICE.error`, `CParamString.add`, `CUILuaUtil.get`, `CUILuaUtil.msgConfirm`, `CLuaGridUtil.getSelectedRow`, `CLuaGridUtil.getValue`, `CLuaGridUtil.setHelp`
