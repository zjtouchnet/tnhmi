# 逐行校验并批量保存表格修改

用于可编辑表格一次提交多行，任一行无效时不执行数据库写入。

## 适用条件与选择建议

用于可编辑表格一次提交多行，任一行无效时不执行数据库写入。

## 设计器准备

准备 grid1，字段 code、name、qty；仅在测试表验证。

## 完整脚本

```lua
function save_all_rows()
    local grid = ui:getGrid('grid1')
    if not grid then
        ui:warn('未找到 grid1')
        return
    end
    local batch = CSQLBatchStringHelp()
    for row = 0, grid:rowCount() - 1 do
        local code = grid:getValue(row, 'code')
        local name = grid:getValue(row, 'name')
        local qty = tonumber(grid:getValue(row, 'qty'))
        if code == '' or name == '' or not qty or qty < 0 then
            ui:warn('第 ' .. (row + 1) .. ' 行数据无效')
            return
        end
        local parameter = CParamString()
        parameter:add(name)
        parameter:add(tostring(qty))
        parameter:add(code)
        batch:inSQL('UPDATE demo_record SET name=:name<char[100]>,qty=:qty<double> WHERE code=:code<char[52]>', parameter:toString())
    end
    if not ui:msgConfirm('批量保存', '确认保存全部有效行？') then
        return
    end
    local error_text = CTNString()
    if not db:execSQLBatch(batch:toAllSQL(), error_text) then
        ui:warn(error_text:get())
        return
    end
    ui:tip('批量保存完成')
end
```

## 事件挂接

按上面的说明把具名函数挂到页面加载、按钮、定时器或关闭事件；不要在 GUI 线程写轮询死循环。

## 正常、空结果和错误结果

- 操作成功并更新界面或状态。
- 空数据不会继续访问不存在的行。
- 错误会显示，后续写入或界面更新立即停止。

## 常见错误与排查

依次检查控件编号、项目设置、返回值和 luaError/lastError；目标未核对前保持写操作安全开关关闭。

## 相关 API

`CUILuaUtil.getGrid`, `CUILuaUtil.msgConfirm`, `CUILuaUtil.tip`, `CUILuaUtil.warn`, `CLuaGridUtil.rowCount`, `CLuaGridUtil.getValue`, `CSQLBatchStringHelp.inSQL`, `CSQLBatchStringHelp.toAllSQL`, `CParamString.add`, `CParamString.toString`, `LuaICE.execSQLBatch`, `CTNString.get`
