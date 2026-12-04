# Lua 兼容接口与运行日志

兼容目录帮助读懂和维护已有工程。查询某个旧接口时传准确 `owner/name` 与 `includeCompatibility:true`。回执的 `recommendedForNewScripts` 和 `compatibilityScope` 指示用途。这里的手写兼容绑定已在 Windows Qt 运行端检查注册，跨平台或旧安装包按实际目标验证。

## 标签页和窗口

- `CTNLuaTab()` 绑定现有原生标签页控件。索引从 0 开始，`addUI/addTab` 返回索引，失败返回 -1。标题和页面 ID 含义不同，按保存的真实标识选择。读取子页前确认绑定有效，切换或关闭后重新取得需要的子页对象。
- `LuaWndUtil()` 是已有控件或当前页的临时窗口助手。用 `ui:getWndUtil(parentId, cid, output)` 或 `ui:getDialogUtil(output)` 绑定，确认返回 true 后再操作。窗口或控件销毁后重新绑定。`setValue` 接受字符串属性值，返回数字 1 或 0。比较返回值时用 `== 1`。位置和大小单位为运行端坐标。

```lua
local tabs = CTNLuaTab()
if tabs:setWnd(ui:getDialogName(), "details_tabs") then
    local index = tabs:addUI("details", "Details")
    if index >= 0 then
        tabs:selByIdx(index)
        print(tabs:getTabDialogName())
    end
end

local wnd = LuaWndUtil()
if ui:getWndUtil("", "status_text", wnd) then
    print(wnd:width(), wnd:height())
end
```

新建工程中的普通导航优先用原生页面及动作配置，控件值和已发布的属性用 `ui:get/set/getProp/setProp`。旧窗口对象上的任意 Qt 属性写法不等同于设计器可编辑属性。

## 树和数据库别名

旧脚本的 `ui:treeSetHelp/treeExpandAll/treeSelectedNodes/treeAllRootNodes` 使用已有树控件和 `CSelectHelp`。后两个查询接收输出容器并返回节点数。新脚本优先用 `ui:getTree` 后调用 `CLuaTreeUtil`，按真实节点 ID 操作。

`tn:selectOrTip` 和 `tn:execOrTip` 转发到 `ui:selectOrTip` 和 `ui:execOrTip`，沿用宿主 `db`、参数容器和提示约定。编辑旧数据库流程时核对目标连接、占位参数和提交结果。

## 运行日志

`wlog(...)` 和 `tnprint(...)` 写入 HMI 运行日志，按页关联上下文。可以记录批次号、阶段、结果码等诊断信息。调用返回零个 Lua 值。已有脚本中的 `oldprint` 是对初始 `print` 的兼容引用。普通调试输出仍可用 `print`，需要和运行端日志对照时用 `wlog`。
