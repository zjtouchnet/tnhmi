# 用 CSelectHelp 更新图表、树和列表

`CSelectHelp` 是表格、树、列表和图表共用的结构化数据容器。先用 `addFieldMult` 定义字段，再逐行追加值，最后交给控件对象。

- 树：`ui:getTree('tree1'):setHelp(help)`，字段中应包含节点编号和父节点编号。
- 列表：`ui:getListView('list1'):setHelp(help)`，字段顺序要与列定义一致。
- 图表：优先在设计器配置序列；确需脚本批量更新时，使用 `chart:setHelp` 并明确 x/y 字段。

不同控件需要的字段语义不同。先在对应 API 页核对签名，不要直接照搬另一个控件的数据结构。
