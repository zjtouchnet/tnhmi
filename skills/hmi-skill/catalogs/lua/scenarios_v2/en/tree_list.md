# Tree, List, and ListView Binding, Fill, and Selection

Runtime Tree controls use a fixed five-column schema and stable node ids.

## When to Use

Runtime Tree controls use a fixed five-column schema and stable node ids.

## Designer Preparation

Prepare tree1 and list1. For runtime Tree controls through CLuaTreeUtil:setHelp, CSelectHelp is positional: name,id,parentId,isforder,img, with at least five columns; the headers are not pid/is_folder aliases. Use id as the stable node key. Returned node data uses name,id,parentId,isforder,img,row. CTNTreeUtil is a separate data helper whose setHelp accepts caller-supplied ID and parent-field names. List fields must match the list item template.

## Complete Script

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

## Event Wiring

Build the CSelectHelp rows in the fixed order, load the Tree, verify its size and parentId by stable id, then expand roots and select the list row. Obtain both wrappers from ui; do not assume globals.

## Results

tree1 shows one root and two children; looking up A001 returns parentId root; list1 receives the same rows and selects its first row.

## Common Problems

setHelp returns void, and the runtime silently leaves the Tree unchanged when fewer than five columns are provided. Verify with getNodeSize and getValueByName(id, field). Fix duplicate ids, invalid parent ids, and list-template field mismatches.

## Related APIs

`CUILuaUtil.getTree`, `CUILuaUtil.getListView`, `CLuaTreeUtil.setHelp`, `CLuaTreeUtil.getNodeSize`, `CLuaTreeUtil.getValueByName`, `CLuaTreeUtil.expandRootNodes`, `CLuaListViewUtil.setHelp`, `CLuaListViewUtil.setCurrent`, `CLuaListViewUtil.getCurrent`, `CSelectHelp.addFieldMult`, `CSelectHelp.addStringLine5`
