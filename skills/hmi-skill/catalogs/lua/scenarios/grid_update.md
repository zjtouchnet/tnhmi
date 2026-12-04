# 表格替换、追加、更新和删除

先确认已有表格 ID/type，再取得并缓存页面级包装器，使用 `CSelectHelp` 组织字段和行。`ui:getGrid("grid1")` 是公开可用接口，只取得一次，不放在周期刷新循环里反复调用；当前返回位置未注册 GC。没有指定 getter 的新脚本也可用 `local grid = CLuaGridUtil()` 加公开小写 `grid:setWnd(ui:getDialogName(),"grid1")`：构造对象有 GC，setWnd 返回 void，不能当作 bool。

- `setHelp`：替换全部表格数据。
- `addHelp`：追加数据。
- 更新前先读取选中行；没有选中行时直接提示。
- 字段名和字段顺序必须与表格列一致。

旧式大写 `SetGrid`、`FromSelectHelp` 和 `ui:gridSet` 不作为新脚本的首选。它们不等于当前有效的 `CLuaGridUtil()+setWnd` 路径；不要把整个 CLuaGridUtil 类误标为仅旧版可用。两种包装器都不能跨页面关闭后继续使用；用户明确指定接口时遵守该要求，不默默改用另一种。
