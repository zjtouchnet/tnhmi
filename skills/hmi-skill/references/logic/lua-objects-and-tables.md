# Lua 对象生命周期与表格流程

## 一次取得所需签名，不逐方法重复查询

`lua_api.py --search "CLuaTimelineUtil." --limit 30` 的结果已包含每个命中的全部发布重载、参数签名和返回类型（`signatures`），不是只有名称。已有明确语义时，不要再把每项各查一遍只是取同样签名；只有需要示例、重载选择、错误/生命周期语义时才查精确API。搜索仍保留1..30条上限和truncated标记，不能将截断列表当作完整命名空间或把声明当作已运行。

已知本轮需要的API可以合成一次上下文查询，例如：

```text
python scripts/authoring_context.py --tasks write-lua --lua CLuaGantUtil.getHelp CLuaGantUtil.setHelp CLuaGantUtil.getLinkHelp CLuaGantUtil.setLinkHelp CLuaTimelineUtil.setWnd CLuaTimelineUtil.setHelp CLuaTimelineUtil.size
```

不要跨包装器猜同名方法或返回值：`CLuaGantUtil.getHelp/getLinkHelp` 返回number，不是bool；`clear` 返回nil，不应写 `if not gant:clear()` 判失败。`CLuaTimelineUtil.setHelp/clear/resetToDesignerConfig` 则返回bool，`size` 返回number。0在Lua中是真值，空容器0行也是合法状态；结合绑定结果、实际行数和错误信息判断。修改后仍要核对真实控件数据与画面，不能只更新反馈标签。

更新现有甘特任务时，先用 `getHelp(rows)` 读到 `CSelectHelp`，用 `rows:valueString(row, "id")` 在从 0 起算的行中定位目标。调用 `rows:setValueString(row, "progress", tostring(progress))` 后，把完整的 `rows` 传给 `gant:setHelp(rows)`。检查返回值和 `gant:lastError()`，成功后读回同一任务的进度及依赖。初始化或调整计划图时，把需要持久化的任务与依赖作为控件属性保存。

## 对象从哪里来

`ui/cutil/db/ldb` 等由宿主注入；不要 `ui=...` 覆盖它们，也不手工 delete。`CIntent()`、`CSelectHelp()` 是 Lua 可构造的原生容器，不是普通 table；字段和方法按各自 owner 使用。`CLuaGridUtil` 是已存在表格控件的操作包装，不会创建 `.tui` 控件。

`CSelectHelp`读取用`valueString(0基行号,"字段名")`，行数用`rows()/size()`；它没有发布`get(row,field)`或字典式`set(field,value)`。列表包装器、Grid、CIntent的相似方法不能移植到这里。查询方法把CSelectHelp作为输出时先空建容器，调用后再看实际返回值与行数，不预填期望行；树勾选集合的固定字段和模式语义见[树接口](../pages/property-navigation-editor.md#tree稳定-id-与层级)。Lua离线语法/check通过不能发现所有不存在的userdata方法，仍需实际调用验证。

`CLuaGridUtil()` 的公开 `.call` 绑定映射 `new_local` 并注册垃圾回收，适合在页面脚本保存一个 local 包装对象；调用 `setWnd(ui:getDialogName(),"samples_grid")` 关联当前页面现有控件。`setWnd` 返回 void，不写 `if not grid:setWnd(...)`。先核对 `.tui` ID/type，再通过 `colCount` 等实际状态判断是否绑定成功。

`ui:getGrid(id)` 不存在/类型不对时返回 nil。当前 C++ 实现会 new 包装对象，生成绑定只 pushusertype，未在这个返回位置注册 GC；不要在高频定时器里不断取得新对象并假定都会自动释放。优先复用页面级 `CLuaGridUtil()`；不要对自动回收对象手工 delete 后再使用。包装对象不会延长页面/QWidget 寿命，页面关闭后不能缓存到另一页或后台继续访问。

`ui:getGrid` 和 `CLuaGridUtil()+setWnd` 都是可用路径，不是新旧控件格式的区别。用户明确要求测试 getter 时只取得一次并缓存，不擅自替换其接口；未指定时优先使用有 GC 的构造路径。大写旧接口 `SetGrid` 的兼容性说明不能被类推成小写 `setWnd` 或整个 CLuaGridUtil 不可使用。

## 从容器到表格的完整链路

练习工程的 `load_sample_rows` 有三列 `.tui` 定义，列 field 必须与 CSelectHelp 一致：

```lua
local rows = CSelectHelp()
rows:addFieldMult("code,name,value")
rows:addStringLine3("A01", "温度演示", "21")
rows:addStringLine3("A02", "压力演示", "8")
grid:setHelp(rows)
if grid:rowCount() ~= 2 then
    ui:set("status_label", "表格行数不符合预期")
end
```

这里 `setHelp(CSelectHelp&)` 返回 **void**，不是 bool；另一个 `setHelp(string JSON)` 重载返回 bool。选用不同重载就要更换检查方式。`setHelp` 同步复制调用时的容器数据进控件，不持有随后自动联动的 rows；中文显示转换和容器改值须在调用前完成，之后只改 rows 不会刷新已显示单元格。不需要把 rows 变成全局对象永久保活。不要拿 `addHelp`（追加）替换 `setHelp`（重填），否则刷新重复行。

原生运行确认 `setHelp` 会重建列，之前 `.tui` 列标题/宽度可能被字段名和默认宽度替换。需要保留可读布局时在填表后调用 `setColName(零基列号,标题)` 与 `setColWidth(零基列号,像素宽度)`，练习已包含，不能仅凭设计器静态截图认为运行时列宽相同。

重建还可能丢掉原数值列右对齐和状态列居中，仅恢复标题/宽度不够。固定行集合只刷新数值时，优先 `grid:setValue(row, field, valueString)`（0基row、真实field）而不是setHelp；它返回void，不用 `if not setValue(...)`。核对该行稳定身份并用getValue回读实际值，保留原columns/宽度/对齐/样式。需要换行集合才重填，并按真实发布接口/属性恢复所需呈现；当前目录没有setColAlign，不能编造这个方法。静态表初始化时QWidget的value属性也可能未发布；检查真实单元格/PNG，不把value=null等同空表。

| API | 参数语义/第一返回值 |
|---|---|
| `CSelectHelp:addFieldMult(fields)` | 逗号分隔字段列表；先建列再加行 |
| `addStringLine3(a,b,c)` | 当前行的三个字符串值，顺序与字段一致 |
| `grid:rowCount()/colCount()` | 当前行/列数；0 可为合法空表 |
| `grid:getSelectedRow()` | 0 基行号，未选择返回 -1 |
| `grid:getValue(row,field)` | 指定 0 基行与字段名的字符串值 |
| `grid:getValueByCol(row,col)` | 0 基行列坐标的字符串值 |
| `grid:setHelp(rows)` | CSelectHelp 重载 void；当前数据替换 |
| `grid:lastError()` | 宿主错误文本；不是每个调用独立的清零结果 |

在行选择事件内先检查 `row>=0 and row<grid:rowCount()`，再查字段值。不要把“没有选中”默认成第 0 行；表格排序后行号会改变，业务关联使用 `code/id` 字段，不把行号存成持久业务 ID。单元格事件也没有自动传入 row/col；若任务需要准确的修改单元格载荷，必须读目标控件支持的专用属性/接口，不能拿当前选中格冒充所有改动事件的源格。

批量填表可能引发选择/值变化，使用短期 `updating` 标志防止自己的处理器递归回填；异常分支也要复位。练习给出了 pcall 包住批量更新的范式。没有稳定字段映射时，不自动做批量保存或数据库写入。

### 选中值的容器重载不是选中行集合

`grid:GetSelectedValue(help)` 的 `help` 必须是 `CSelectHelp()`，返回number（至多一行，成功1、无有效当前行或无输出列0），不是bool或多选行数。同名`GetSelectedValue(field)`和小写`getSelectedValue(field)`返回单个字符串，不能用它们代替指定的容器重载。`GetSelectedRow()`优先首个选中行，否则回退当前行；有当前索引不一定表示界面仍有选中行。

有有效行时先reset容器，按配置列的实际field顺序生成字段和一行字符串值；配置`visible:false`的字段名仍在，但值为空串。不要据此把工程中隐藏列的原值改空或擅自打开隐藏列。用户列偏好的视觉隐藏与配置visible不是同一状态，也不是权限/脱敏保证。

无有效行时，在reset之前就返回0；复用旧容器可能保留旧行。每次先空建容器，用`count>0 and help:rows()>0`守卫读取，不能先填示例行再查询，也不能在返回0时继续显示上次数据。`ui:gridGetSelectedValue(cid,help)`调用同一路径，但找不到控件时返回-1；`CLuaGridUtil`包装找不到控件时返回0，两者都不会因此清空旧容器。

```lua
local selected = CSelectHelp()
local count = grid:GetSelectedValue(selected)
if count > 0 and selected:rows() > 0 then
    ui:set("status_label", selected:valueString(0, "code"))
else
    ui:set("status_label", "未取得当前行")
end
```

示例要求当前grid已绑定且配置真实`code`字段，页面有status_label。`getSelectedItems(help)`是另一接口：先reset，输出固定`row/col`字段，每行是一个0基选中单元格坐标，返回记录数；不是当前行字段快照，不能拿它的计数当选中行数。普通/虚拟表路径和完整多选组合仍须分别实际验收。

完整签名：[Grid](../../catalogs/lua/api_examples_v2_src/CLuaGridUtil.json)、[CSelectHelp](../../catalogs/lua/api_examples_v2_src/CSelectHelp.json)、[CIntent](../../catalogs/lua/api_examples_v2_src/CIntent.json)。树等对象同样先读自身 owner，不能从 Grid 类推方法。源码依据：`runtime_lua_util.cpp::CUILuaUtil::getGrid/CLuaGridUtil::SetGrid/setHelp/getSelectedRow/getValue`、`runtime_lua_util_stub.cpp` 的 CLuaGridUtil 构造/GC 绑定。

## 每次追加10行

需要追加时用 [append_ten.lua](../../assets/examples/script-workflows/append_ten.lua)。它先扫描真实表格的code，避免第二次点击、排序或页面重开后重复编号；用addHelp的bool结果和前后行数验证。原load_sample_rows仍是两行替换，不能拿它作为追加示例。
