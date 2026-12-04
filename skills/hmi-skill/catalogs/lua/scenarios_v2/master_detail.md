# 主表选择后加载明细表

适合任意主表选中一行后，按主键刷新下方明细表的页面。

## 适用条件与选择建议

适合任意主表选中一行后，按主键刷新下方明细表的页面。

## 设计器准备

准备 master_grid、detail_grid；主表字段包含 id、code。

## 完整脚本

```lua
function load_detail()
    local master = ui:getGrid('master_grid')
    local detail = ui:getGrid('detail_grid')
    if not master or not detail then
        ui:warn('未找到主表或明细表')
        return
    end
    local row = master:getSelectedRow()
    if row < 0 then
        detail:deleteAllRow()
        return
    end
    local parameter = CParamString()
    parameter:add(master:getValue(row, 'id'))
    local rows = CSelectHelp()
    local count = db:select('SELECT item_code,item_name,qty FROM demo_detail WHERE master_id=:id<char[52]>', parameter:toString(), rows)
    if count < 0 then
        ui:warn(db:error())
        return
    end
    detail:setHelp(rows)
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

`CUILuaUtil.getGrid`, `CLuaGridUtil.getSelectedRow`, `CLuaGridUtil.getValue`, `CLuaGridUtil.deleteAllRow`, `CLuaGridUtil.setHelp`, `CParamString.add`, `CParamString.toString`, `LuaICE.select`, `LuaICE.error`
