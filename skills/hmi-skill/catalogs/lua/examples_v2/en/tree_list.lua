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
