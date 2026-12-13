# 查询表格脚本框架

一次性查询且原生动作能表达时，直接用[远端查询填表](database-actions.md)。需要搜索后重置分页、翻页、刷新、选择行联动或处理异步回包时，可生成 `query-grid` Lua 框架。数据源、查询 SQL 或服务、条件、结果字段、文案和业务动作都由目标工程提供。

## 生成与挂接

```text
python scripts/hmi_tasks.py template --name query-grid --params <params.json>
```

```json
{"functionName":"recordsPage","gridId":"records_grid","fetchFunction":"fetchRecords","keyFields":["record_key"],"pageSize":50,"onStateFunction":"showQueryState"}
```

把返回的 `lua` 合入配对页面脚本。以上名称只示意，替换成工程里的真实 CID、函数名和查询结果字段。支持复合键，`keyFields` 列出全部键字段。查询按钮调用 `recordsPage("search", filters)`，创建本次筛选的新表并在后续翻页期间按只读快照使用。刷新、上一页和下一页分别传 `"refresh"`、`"previous"` 和 `"next"`。查看明细时使用 `local key, reason = recordsPage("selectedKey")`。成功时第一个返回值就是键字段表，失败时第一个值为 `false`，第二个值为原因。键按原字符串传递，保留前导零和大整数。

## 工程实现四个接口点

1. 查询适配器 `fetchRecords(request, finish)` 接收 `request.filters`、0 基 `request.start`、`request.count`。成功调用 `finish(rows, hasMore)`，其中 `rows` 是包含键字段的 `CSelectHelp`。空结果也带结果列。可由数据源直接返回是否还有更多，或者多查一行，再删去探测行后提交。按真实唯一键设置稳定排序，并绑定实际查询参数。
2. 普通失败或超时时调用 `finish(nil, nil, reason)`，保留已展示的页和上次成功的查询条件。服务明确拒绝访问时统一调用 `finish(nil, nil, "permission_denied")`，框架清空行并作废旧页、筛选条件和选中键。适配器必须覆盖失败及超时出口，支持同步回调或在后台结果回到 GUI 后回调。相关约束见[Lua 线程和页面寿命](lua-threading.md)。
3. 可选的 `showQueryState(state, details)` 在 `loading` 时显示忙态，其余状态都要结束忙态。`ready`、`empty` 和 `cancelled` 带 `start/count/hasPrevious/hasMore`，`error` 带 `start/reason`，`idle` 表示已重置。按工程语言选择反馈。查询入口返回值表示调用已接受，实际验证以完成状态和表格读回为准。
4. 可选 `renderFunction` 接收 `(grid, rows)`，由工程执行填表并在应用成功时返回 `true`。默认调用有布尔回执的 `grid:FromSelectHelp(rows)`，它会重建列。按[原生表格规则](lua-objects-and-tables.md)核对运行中的标题、宽度和表头。现有[行回填](grid-to-control.md)可在取得有效位置后继续复用。导出时按所选动作区分当前页和数据源的完整筛选结果。

- 取消当前请求用 `recordsPage("cancel")`，保留上次成功页。有在途请求时才通知一次 `cancelled`，晚到回包失效。实际网络取消由适配器处理。
- 退出、切换账号或数据访问范围改变时，在页面仍有效时调用 `recordsPage("reset")`。它同时作废在途请求并清空表格，重新授权后需重新 `search`。清除失败会返回 `false, "query_grid_clear_failed"`。拒绝访问和重置时若 `details.gridCleared == false`，必须隐藏旧表格并停用关联操作。自定义详情和缓存由工程同步清理，后续业务操作须独立验权。

小规模有界查询可按以下方式分页。`source` 使用当前工程的 `ldb`（`LuaSQLite`），或在工程已经启用 TouchNet（ICE）并确认所用签名后使用中心 `db`。`buildQuery` 由工程实现，返回按唯一键稳定排序的参数化 SQL、序列化的绑定参数和结果字段名数组。本地查询用 `CParamString():add` 对应 SQL 占位符顺序添加参数，再以 `toString()` 传给 `selectTop`。保留宿主提供的 `ldb` 连接。耗时查询由后台适配器执行，结果回到页面线程后再调用 `finish`。需要查接口时，按 owner 和方法名查 `LuaSQLite.selectTop`、`CParamString.add/toString` 与 `CSelectHelp.deleteRow/addFieldMult`，也可把所需方法合入一次 `hmi_context_prepare.luaMethods`。

```lua
local source = ldb

function fetchRecords(request, finish)
    local sql, parameters, fields = buildQuery(request.filters)
    local rows = CSelectHelp()
    if source:selectTop(request.start, request.count + 1, sql, parameters, rows) < 0 then
        return finish(nil, nil, "query_failed")
    end
    local hasMore = rows:size() > request.count
    if hasMore and not rows:deleteRow(request.count) then
        return finish(nil, nil, "query_page_format_failed")
    end
    if rows:size() == 0 and rows:cols() == 0 then
        rows:addFieldMult(table.concat(fields, ","))
    end
    finish(rows, hasMore)
end
```

## 验证

依次验证首查、换条件、翻页、末页、真实空结果、读取失败和慢请求晚返回。取消后确认忙态结束。选中一行后模拟权限拒绝和账号切换，确认行已清空，`selectedKey` 和 `refresh` 返回 `false, "query_not_loaded"`，旧回包不会重填。检查失败或过期回包没有覆盖有效页，查询过程中按钮状态正确，选中行按完整键打开实际记录。业务 SQL、中心服务命令和后续写入由应用工程独立验收。
