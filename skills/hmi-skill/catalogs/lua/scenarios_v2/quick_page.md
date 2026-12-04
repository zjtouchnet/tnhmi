# 五分钟创建页面脚本

适合第一次给页面增加加载和按钮逻辑。

## 适用条件与选择建议

适合第一次给页面增加加载和按钮逻辑。

## 设计器准备

放置文本 status_text、输入框 edit1 和按钮 cm1。页面脚本顶层仅初始化界面；按钮使用运行时约定 onClickcm1，无需另加重复的 V2 步骤。

## 完整脚本

```lua
ui:set('status_text', '页面已加载')

function onClickcm1()
    local code = ui:get('edit1')
    if code == '' then
        ui:tip('请输入设备编号')
        return
    end

    ui:set('status_text', '当前编号：' .. code)
end
```

## 事件挂接

页面脚本执行时初始化状态；按钮 cm1 自动发现 onClickcm1。on_page_load 不是自动生命周期钩子。

## 正常、空结果和错误结果

页面加载后显示“页面已加载”；输入 A001 后显示“当前编号：A001”。空值只提示，不继续处理。

## 常见错误与排查

控件编号必须与设计器一致；不要把事件函数写成调用结果，事件绑定需要函数名。

## 相关 API

`CUILuaUtil.get`, `CUILuaUtil.set`, `CUILuaUtil.tip`
