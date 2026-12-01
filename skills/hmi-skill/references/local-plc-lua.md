# Local HMI 点位与 Lua

## 创建地址和类型已知的本地点位

设计器项目会话直接调用 `hmi_local_plc_apply`。仿真参数跟随各点一起提交，`min`、`max`、`defaultValue` 使用原始单位的十进制字符串。独立 32 位 LW 点位占两个字，独立 64 位点位占四个字。不同点位使用各自的业务量程。

```json
{
  "operationId": "add-local-flow",
  "points": [
    {
      "name": "测试流量",
      "address": "LW81",
      "dataType": "UINT16",
      "simulationRange": {"min": "0", "max": "500", "defaultValue": "125"}
    }
  ],
  "pageLua": {}
}
```

要续改当前页面时同传 `pageLua:{ }`，已知其它目标页时按工具 schema 指定。先核对提交状态、`points[].pointId` 和 `pageLua`。点位已保存而页面读取失败时，只补读 Lua 上下文。提交结果待确认时用同一个 `operationId` 查询。场景使用已保存点位时，以正式工程中的实际 ID 为准。

## 改已有页面脚本

从点位回执的 `pageLua` 或一次 `hmi_lua_edit_context` 取得现有源、控件和事件。普通按钮的自动回调名将 `onClick` 直接拼接控件 ID，例如 `onClickack_button`。如果已有显式注册，复用该注册。精确方法缺失时按 `owner/name` 查 `hmi_lua_query`。

- `ui:readByID(pointId)` 使用实际保存的字符串点位 ID。根据当前方法契约对读回值作业务转换和错误处理。
- `ui:get(widgetId)` 读取当前页面控件值，`ui:set(widgetId, value)` 更新控件。预留无效值与目标控件不可用的分支。
- 对已存在的 Lua，使用 `hmi_lua_apply` 的局部 `edits`，让 `oldText` 唯一定位当前代码。空页面脚本可提交 `initialSource`。
- 普通局部编辑收到 `saveReadback:"passed"` 后，即可确认保存，再继续用户要求的步骤。
- 保存是最后一步时，可为树联动 `treeSelection`、整数校验 `integerValidation` 或表格回填 `gridToForm` 模板设置 `finishAfterSave:true`。回执同时满足 `ok:true`、`saveReadback:"passed"` 和 `taskCompleted:true` 时，宿主结束本轮。还要运行、验收或继续编辑时，省略该选项。

## 已有控件的常见模板

`hmi_lua_edit_context` 可按当前场景传 `query`，例如 `grid-append`、`grid-to-form`、`tree-selection`、`integer-input`。优先使用实际返回的 `workflow.applyRequest`。以下为正式技能包中的示例源码，脚本中的控件和字段名要按实际工程对应。

- [表格追加](../assets/examples/lua-templates/append_ten.lua)
- [表格回填和清空](../assets/examples/lua-templates/grid_to_form.lua)
- [树控件与详情联动](../assets/examples/lua-templates/tree_selection.lua)
- [整数输入校验](../assets/examples/lua-templates/integer_submit.lua)
- [历史查询、趋势与 CSV](../assets/examples/lua-templates/history_csv.lua)
