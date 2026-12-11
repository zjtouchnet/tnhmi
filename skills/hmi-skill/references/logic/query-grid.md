# 查询表格脚本框架

一次性查询且原生动作能表达时，直接用[远端查询填表](database-actions.md)。需要搜索后重置分页、翻页、刷新、选择行联动或处理异步回包时，可生成 `query-grid` Lua 框架。数据源、查询 SQL 或服务、条件、结果字段、文案和业务动作都由目标工程提供。

## 生成与挂接

```text
python scripts/hmi_tasks.py template --name query-grid --params <params.json>
```

```json
{"functionName":"recordsPage","gridId":"records_grid","fetchFunction":"fetchRecords","keyFields":["record_key"],"pageSize":50,"onStateFunction":"showQueryState"}
```

把返回的 `lua` 合入配对页面脚本。以上名称只示意，替换成工程里的真实 CID、函数名和查询结果字段。支持复合键，`keyFields` 列出全部键字段。查询按钮调用 `recordsPage("search", filters)`，创建本次筛选的新表并在后续翻页期间按只读快照使用。刷新、上一页和下一页分别传 `"refresh"`、`"previous"` 和 `"next"`。查看明细时用 `recordsPage("selectedKey")` 取当前选中行的键字段对象，未选或键值缺失时返回 `false` 和原因。键按原字符串传递，保留前导零和大整数。

## 工程实现四个接口点

1. 查询适配器 `fetchRecords(request, finish)` 接收 `request.filters`、0 基 `request.start`、`request.count`。成功调用 `finish(rows, hasMore)`，其中 `rows` 是包含键字段的 `CSelectHelp`。空结果也带结果列。可由数据源直接返回是否还有更多，或者多查一行，再删去探测行后提交。按真实唯一键设置稳定排序，并绑定实际查询参数。
2. 查询失败或超时时调用 `finish(nil, nil, reason)`。框架保留已展示的页和上次成功的查询条件。适配器可以同步回调或在后台结果回到 GUI 后回调，必须覆盖失败及超时出口。`recordsPage("cancel")` 让当前回包失效，可合入页面关闭处理。网络取消由适配器处理。相关后台约束见[Lua 线程和页面寿命](lua-threading.md)。
3. 可选的 `showQueryState(state, details)` 接收 `loading`、`ready`、`empty` 或 `error`。成功时 `details` 带 `start/count/hasPrevious/hasMore`，错误时带 `start/reason`。按工程语言选择反馈。状态回调适合更新标签和按钮状态。查询入口返回值表示调用已接受，实际验证以完成状态和表格读回为准。
4. 可选 `renderFunction` 接收 `(grid, rows)`，由工程执行填表并在应用成功时返回 `true`。默认调用有布尔回执的 `grid:FromSelectHelp(rows)`，它会重建列。按[原生表格规则](lua-objects-and-tables.md)核对运行中的标题、宽度和表头。现有[行回填](grid-to-control.md)可在取得有效位置后继续复用。导出时按所选动作区分当前页和数据源的完整筛选结果。

已配置 TouchNet（ICE）且数据源支持 `selectTop` 时，小规模有界查询可用下面的适配器。`buildQuery` 由工程实现，返回稳定排序的参数化 SQL、序列化的绑定参数和结果字段名数组。耗时查询由后台适配器执行，结果回到页面线程后再调用 `finish`。

```lua
function fetchRecords(request, finish)
    local sql, parameters, fields = buildQuery(request.filters)
    local rows = CSelectHelp:new_local()
    if db:selectTop(request.start, request.count + 1, sql, parameters, rows) < 0 then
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

依次验证首查、换条件、翻页、末页、真实空结果、读取失败和慢请求晚返回。检查失败或过期回包没有覆盖有效页，查询过程中按钮状态正确，选中行按完整键打开实际记录。业务 SQL、中心服务命令和后续写入由应用工程独立验收。
