# 对话框传参、返回值和取消处理

从当前页面打开编辑对话框并区分确定与取消。

## 适用条件与选择建议

从当前页面打开编辑对话框并区分确定与取消。

## 设计器准备

准备对话框 demo_dialog，并约定输入字段 code、name，输出字段 code、name。当前页面准备 cm1 和 status_text。对话框必须能按当前平台的对话框协议返回 CIntent。

## 完整脚本

```lua
local input = CIntent()
input:set('code', ui:get('cm1'))

local output = CIntent()
ui:openDialog('demo_dialog', input, output, '编辑设备')

if not ui:dialogOK(output) then
    ui:tip('用户已取消')
    return
end

ui:set('cm1', output:get('code'))
ui:set('status_text', output:get('name'))
```

## 事件挂接

打开对话框前创建输入和输出对象；dialogOK 返回假值时视为取消，不读取未确认的输出；确认后再把返回值写回当前页面。

## 正常、空结果和错误结果

确定后页面显示对话框返回的 name；取消后页面数据保持不变。

## 常见错误与排查

字段名必须与对话框脚本一致；不要把输入对象和输出对象传成同一个 CIntent。

## 相关 API

`CIntent.set`, `CIntent.get`, `CUILuaUtil.openDialog`, `CUILuaUtil.dialogOK`, `CUILuaUtil.set`
