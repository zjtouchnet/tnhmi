# Excel 导入、字段检查和表格预览

先在表格预览并人工确认，导入动作本身不直接写数据库。

## 适用条件与选择建议

先在表格预览并人工确认，导入动作本身不直接写数据库。

## 设计器准备

准备 import_path、preview_grid；使用项目相对 data/import.xlsx。

## 完整脚本

```lua
function preview_excel()
    local path = ui:get('import_path')
    if path == '' then
        path = 'data/import.xlsx'
    end
    local excel = CTNXExcel()
    if not excel:open(path) then
        ui:warn('无法打开导入文件')
        return
    end
    local rows = CSelectHelp()
    local count = excel:getSelectHelp(rows, true, 0, 0, -1, -1)
    if count < 0 then
        excel:close()
        ui:warn('读取 Excel 数据失败')
        return
    end
    excel:close()
    ui:getGrid('preview_grid'):setHelp(rows)
    ui:tip('已加载 ' .. rows:size() .. ' 行，请核对后再保存')
end
```

## 事件挂接

按上面的说明把具名函数挂到页面加载、按钮、定时器或关闭事件；不要在 GUI 线程写轮询死循环。

## 正常、空结果和错误结果

- 操作成功并更新界面或状态。
- 空数据不会继续访问不存在的行。
- 错误会显示，后续写入或界面更新立即停止。

## 常见错误与排查

依次检查控件编号、项目设置、返回值和 luaError/lastError；目标未核对前保持写操作安全开关关闭。

## 相关 API

`CUILuaUtil.get`, `CUILuaUtil.getGrid`, `CUILuaUtil.tip`, `CUILuaUtil.warn`, `CTNXExcel.open`, `CTNXExcel.getSelectHelp`, `CTNXExcel.close`, `CSelectHelp.size`, `CLuaGridUtil.setHelp`
