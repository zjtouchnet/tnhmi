# PLC 采集变量读写和 luaError

按采集点实际 pointId 访问，避免脚本重复维护设备地址。

## 适用条件与选择建议

按采集点实际 pointId 访问，避免脚本重复维护设备地址。

## 设计器准备

配置可读采集点 1001 和可写采集点 1002；两个编号仅为示例，替换为 device/*.json 文件中真实的 points[].pointId（Local HMI 点可见 device/local_hmi.json）。准备 status_text，并把读取、写入函数分别绑定到按钮。脚本不在页面初始化时写入。

## 完整脚本

```lua
function on_read_point_clicked()
    local value = ui:readByID('1001') -- 示例 pointId；替换为 device/*.json 文件中真实的 points[].pointId
    local readError = ui:luaError()
    if readError ~= '' then
        ui:warn('读取采集点失败：' .. readError)
        return
    end
    ui:set('status_text', tostring(value))
end

function on_write_point_clicked()
    if not ui:msgConfirm('写入确认', '确认修改测试设定值？') then
        return
    end

    local allowWrite = false
    if not allowWrite then
        ui:warn('写入安全开关未打开')
        return
    end

    local writeOk = ui:writeByID('1002', '25') -- 示例 pointId；替换为 device/*.json 文件中真实的可写 points[].pointId
    if not writeOk then
        local writeError = ui:luaError()
        if writeError == '' then
            ui:warn('写入采集点失败：writeByID 返回 false')
        else
            ui:warn('写入采集点失败：' .. writeError)
        end
        return
    end

    ui:set('status_text', '写入完成')
end
```

## 事件挂接

读取按钮调用 on_read_point_clicked；写入按钮调用 on_write_point_clicked。写入回调先确认，再检查默认关闭的 allowWrite 开关，并核对 writeByID 的布尔返回值。周期显示仍优先使用控件绑定。

## 正常、空结果和错误结果

读取成功显示返回字符串；读取失败立即显示 luaError。写入默认不执行；显式打开安全开关且 API 返回 true 后显示写入完成。

## 常见错误与排查

readByID/writeByID 的参数必须是当前项目已注册的 pointId，不是设备编号、名称、控件 ID 或地址。点位 ID 位于 device/*.json 文件的 points[].pointId 中；Local HMI 点位于 device/local_hmi.json。readByID 返回字符串，空字符串可能是有效值；应在调用后立即检查 ui:luaError()。写入失败时检查布尔返回值并立即读取 luaError。

## 相关 API

`CUILuaUtil.readByID`, `CUILuaUtil.writeByID`, `CUILuaUtil.luaError`, `CUILuaUtil.msgConfirm`, `CUILuaUtil.set`, `CUILuaUtil.warn`
