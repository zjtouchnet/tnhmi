# 组合筛选、参数化查询和结果状态

用于列表页按编号、状态和日期查询，空结果与错误分开显示。

## 适用条件与选择建议

用于列表页按编号、状态和日期查询，空结果与错误分开显示。

## 设计器准备

准备 code_filter、state_filter、date_filter、grid1、status_text。

## 完整脚本

```lua
function query_records()
    local parameter = CParamString()
    parameter:add(ui:get('code_filter'))
    parameter:add(ui:get('state_filter'))
    parameter:add(ui:get('date_filter'))
    local rows = CSelectHelp()
    local sql = 'SELECT code,name,state FROM demo_record WHERE code LIKE :code<char[52]> AND state=:state<char[20]> AND work_date=:work_date<char[10]>'
    local count = db:select(sql, parameter:toString(), rows)
    if count < 0 then
        ui:warn(db:error())
        return
    end
    ui:getGrid('grid1'):setHelp(rows)
    ui:set('status_text', count == 0 and '没有符合条件的数据' or '共 ' .. count .. ' 行')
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

`CUILuaUtil.get`, `CUILuaUtil.getGrid`, `CUILuaUtil.set`, `CParamString.add`, `CParamString.toString`, `LuaICE.select`, `LuaICE.error`, `CLuaGridUtil.setHelp`
