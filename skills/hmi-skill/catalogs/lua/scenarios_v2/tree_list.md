# 树、列表和 ListView 的绑定、填充和选择

运行时 Tree 控件使用固定五列数据；树节点以 id 作为稳定标识。

## 适用条件与选择建议

运行时 Tree 控件使用固定五列数据；树节点以 id 作为稳定标识。

## 设计器准备

准备 tree1、list1。仅对于运行时 Tree 控件 CLuaTreeUtil:setHelp，CSelectHelp 按列位置解释为 name,id,parentId,isforder,img（至少五列）；列标题不是 pid/is_folder 别名。树节点以 id 作为稳定标识，查询字段使用 name,id,parentId,isforder,img,row。CTNTreeUtil 是独立数据辅助类，仍使用调用时显式传入的 ID 与父节点字段名。列表数据字段必须匹配列表项模板。

## 完整脚本

```lua
local rows = CSelectHelp()
rows:addFieldMult('name,id,parentId,isforder,img')
rows:addStringLine5('设备', 'root', '', '1', '')
rows:addStringLine5('设备一', 'A001', 'root', '0', '')
rows:addStringLine5('设备二', 'A002', 'root', '0', '')

local tree = ui:getTree('tree1')
if not tree then
    ui:warn('未找到树 tree1')
    return
end

tree:setHelp(rows, true)
if tree:getNodeSize() ~= 3 or tree:getValueByName('A001', 'parentId') ~= 'root' then
    ui:warn('树数据结构不符合预期')
    return
end
tree:expandRootNodes()

local list = ui:getListView('list1')
if not list then
    ui:warn('未找到列表 list1')
    return
end

list:setHelp(rows)
list:setCurrent(0)
print(list:getCurrent())
```

## 事件挂接

按固定顺序构造 CSelectHelp 并填充树；通过稳定 id 查询 parentId、校验节点数后展开根节点；列表再读取第一行。树和列表从 ui 获取，不假设是全局变量。

## 正常、空结果和错误结果

tree1 显示根节点和两个子节点；用 A001 查询 parentId 返回 root；list1 载入相同记录并选中第一行。

## 常见错误与排查

读取勾选叶节点时，空建 CSelectHelp 并传给 getSelectedNodes，再用 selected:valueString(i, "id") 逐行读取真实 ID，行号从 0 开始。不要给输出容器预填字段和样例行。getLine 的输出参数需要原生 table_line，Lua 的普通表无法作为输出参数。

setHelp 返回 void；字段少于五列时运行端不会加载数据，不能用返回值判断。加载后用 getNodeSize 与 getValueByName(id, field) 检查；重复 id、无效父 id 和列表模板字段不匹配都需修正。

## 相关 API

`CUILuaUtil.getTree`, `CUILuaUtil.getListView`, `CLuaTreeUtil.setHelp`, `CLuaTreeUtil.getNodeSize`, `CLuaTreeUtil.getValueByName`, `CLuaTreeUtil.expandRootNodes`, `CLuaListViewUtil.setHelp`, `CLuaListViewUtil.setCurrent`, `CLuaListViewUtil.getCurrent`, `CSelectHelp.addFieldMult`, `CSelectHelp.addStringLine5`
