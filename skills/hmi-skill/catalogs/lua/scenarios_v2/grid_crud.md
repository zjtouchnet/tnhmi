# 表格替换、追加、更新、删除和选中行

用于内存数据刷新和行级操作。

## 适用条件与选择建议

用于内存数据刷新和行级操作。

## 设计器准备

准备表格 grid1，列名为 code、name、state。用户侧表格默认由脚本整体填充；如果允许编辑，应在设计器中明确打开编辑能力，并在保存时重新校验数据。

## 完整脚本

```lua
local grid = ui:getGrid('grid1')
if not grid then
    ui:warn('未找到表格 grid1')
    return
end

local rows = CSelectHelp()
rows:addFieldMult('code,name,state')
rows:addStringLine3('A001', '设备一', '运行')
rows:addStringLine3('A002', '设备二', '停止')
grid:setHelp(rows)

local added = CSelectHelp()
added:addFieldMult('code,name,state')
added:addStringLine3('A003', '设备三', '待机')
grid:addHelp(added)

local selectedRow = grid:getSelectedRow()
if selectedRow >= 0 then
    local state = grid:getValue(selectedRow, 'state')
    grid:setValue(selectedRow, 'state', state == '运行' and '停止' or '运行')
end
```

## 事件挂接

先用 setHelp 替换数据，再用 addHelp 追加数据；行级更新使用 setValue；删除前先判断选中行是否有效。deleteAllRow 只用于明确的整表刷新。

## 正常、空结果和错误结果

表格显示两行示例数据，随后演示更新、删除和整表清空接口。复制到项目时应删除不需要的演示操作，只保留对应业务动作。

## 常见错误与排查

表格控件编号为 grid 时按表格处理；不要用普通 ui:get 读取表格。字段名必须与列名一致，行号无效时不能调用 setValue 或 deleteRow。

## 相关 API

`CUILuaUtil.getGrid`, `CSelectHelp.addFieldMult`, `CSelectHelp.addStringLine3`, `CLuaGridUtil.setHelp`, `CLuaGridUtil.addHelp`, `CLuaGridUtil.getSelectedRow`, `CLuaGridUtil.getValue`, `CLuaGridUtil.setValue`, `CLuaGridUtil.deleteRow`, `CLuaGridUtil.deleteAllRow`
