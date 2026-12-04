# 项目设置、系统变量和多语言文本

集中读取设置并通过 trs 显示文本，不在脚本中散落机器地址。

## 适用条件与选择建议

集中读取设置并通过 trs 显示文本，不在脚本中散落机器地址。

## 设计器准备

配置 site_code；准备 site_text、status_text。

## 完整脚本

```lua
function load_environment()
    local site = ui:getSetting('site_code')
    if site == '' then
        ui:warn(ui:trs('未配置站点编号'))
        return
    end
    ui:setSysVar('runtime.current_site', site)
    ui:set('site_text', site)
    ui:set('status_text', ui:trs('环境加载完成'))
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

`CUILuaUtil.getSetting`, `CUILuaUtil.setSysVar`, `CUILuaUtil.set`, `CUILuaUtil.trs`, `CUILuaUtil.warn`
