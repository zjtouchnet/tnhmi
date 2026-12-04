# 用表格行回填表单

现有页面的同一表格需要选中行回填、首行回填和清空，且页面 Lua 为空时，用 `hmi_lua_edit_context` 查询 `grid-to-form`。它一次返回列、控件、原生回填签名和 `hmi_lua_apply.gridToForm` 参数。按[回填与清空 Lua 模板](../../assets/examples/script-workflows/grid_to_form.lua)生成回调，只有需要给空表加演示数据时才传 `initialRows`。保存为最后一步时传 `finishAfterSave`，收到已验证回执即完成。

`ui:gridToControl(gridCid, mapping, row)` 在界面线程执行。使用真实表格控件 ID 和保存的列字段键。映射格式为 `列字段=目标控件ID`，多个字段以逗号分隔。省略 `row` 或传 `-1` 使用当前选中行，传 `0` 使用首行。

```lua
local function fillForm(row)
    local ok = ui:gridToControl("batch_grid", "code=edit_code,quantity=edit_quantity", row)
    if not ok then
        local reason = ui:luaError()
        ui:set("status", reason == "grid_row_out_of_range" and "请选择有效行" or "回填失败")
        return false
    end
    ui:set("status", "已回填")
    return true
end

function onClickfill_selected()
    fillForm(-1)
end

function onClickfill_first()
    fillForm(0)
end
```

准备原生 grid 的 `code` 和 `quantity` 两列、两个普通输入框、状态标签以及两个真实按钮。自动事件函数名按该工程的按钮 ID 调整，已有挂接沿用原入口。

如果需要为演示页初始化两行，在已存在的初始化入口里使用 `CSelectHelp` 填充。容器重载 `setHelp(rows)` 不返回布尔值，检查实际行数。

```lua
local function loadDemoRows()
    local grid = ui:getGrid("batch_grid")
    if not grid then return false end
    local rows = CSelectHelp()
    rows:addFieldMult("code,quantity")
    rows:addStringLine2("A001", "12")
    rows:addStringLine2("B002", "34")
    grid:setHelp(rows)
    return grid:rowCount() == 2
end

-- 已有页面初始化函数时，在该函数里调用 loadDemoRows()。
-- 新配对脚本的简单演示可在脚本加载时立即填入本页数据。
if not loadDemoRows() then ui:set("status", "表格初始化失败") end
```

没有有效的选中行、行号越界、列不存在或目标控件不存在时，调用返回 `false`。原生实现先核对全部映射，再更新表单。测试时至少点击首行和另一行，核对两个字段；提供无有效行的场景，确认保留原表单值并呈现失败状态。保存表单属于后续业务，可在用户要求时单独实现。

## 清空表格数据

用 `ui:getGrid` 取得当前页的表格，再用 `deleteAllRow()` 清空数据行。通过 `rowCount()` 检查清空结果。此按钮无需改表单上的值。

```lua
function onClickclear_grid()
    local grid = ui:getGrid("batch_grid")
    if not grid then
        ui:set("status", "未找到表格")
        return
    end
    grid:deleteAllRow()
    if grid:rowCount() ~= 0 then
        ui:set("status", "清空失败")
    end
end
```
