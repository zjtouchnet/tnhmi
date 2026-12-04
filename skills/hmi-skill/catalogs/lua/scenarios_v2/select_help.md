# CSelectHelp 字段、行、查询、排序、复制和控件传递

用于在数据库与控件之间传递结构化数据。

## 适用条件与选择建议

用于在数据库与控件之间传递结构化数据。

## 设计器准备

准备 grid1，表格列名与 code、name、state 一致。CSelectHelp 的 addkv 是给一条记录追加键值，不是替代 addFieldMult 的表格列定义。

## 完整脚本

```lua
local rows = CSelectHelp()
rows:addFieldMult('code,name,state')
rows:addStringLine3('A002', '设备二', '停止')
rows:addStringLine3('A001', '设备一', '运行')

local single = CSelectHelp()
single:addkv('code', 'A001')
print(single:toString())

rows:sort('code')

local selected = CSelectHelp()
if not rows:lookup('code', 'A001', selected) then
    ui:tip('没有找到 A001')
    return
end

local copied = CSelectHelp()
rows:copyLine(copied, 0)

local grid = ui:getGrid('grid1')
if not grid then
    ui:warn('未找到表格 grid1')
    return
end

grid:setHelp(rows)
print(selected:toString())
print(copied:toString())
```

## 事件挂接

先定义字段，再按字段顺序添加行；排序和 lookup 作用于结构化数据；copyLine 只复制指定行，最后才把完整结果交给表格。

## 正常、空结果和错误结果

rows 按 code 排序；selected 得到 A001 对应记录；copy 保存第一行副本；grid1 显示完整 rows。

## 常见错误与排查

字段名、字段顺序和表格列必须一致；addkv 的 key/value 适合单条键值记录，不能把 addkv('code','A001') 当作三列数据初始化。

## 相关 API

`CSelectHelp.addFieldMult`, `CSelectHelp.addStringLine3`, `CSelectHelp.addkv`, `CSelectHelp.sort`, `CSelectHelp.lookup`, `CSelectHelp.copyLine`, `CSelectHelp.toString`, `CLuaGridUtil.setHelp`
