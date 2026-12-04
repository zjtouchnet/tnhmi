# JSON、XML、配置文件和 Excel 数据处理

展示常用结构化格式之间的数据准备和安全输出。

## 适用条件与选择建议

展示常用结构化格式之间的数据准备和安全输出。

## 设计器准备

示例只在内存中处理 JSON、XML、配置和 Excel 对象。Excel 保存默认关闭；正式项目保存前应确认项目相对路径、覆盖策略和文件权限。

## 完整脚本

```lua
local json = CTNJsonValue()
if not json:fromString('{"code":"A001"}') then
    ui:warn('JSON 解析失败')
    return
end
json:setString('/state', 'running', true)
print(json:toPrintString())

local xml = CTNXMLUtil()
if not xml:fromString('<device><code>A001</code></device>') then
    ui:warn('XML 解析失败')
    return
end
print(xml:toString())

local config = CConfigMgr()
if not config:FromString('[runtime]\nlanguage=zh_CN') then
    ui:warn('配置文本解析失败')
    return
end
print(config:vs('language', 'runtime'))

local excel = CTNXExcel()
if not excel:newEmpty() then
    ui:warn('Excel 对象创建失败')
    return
end
excel:addSheet('设备')
excel:set(0, 0, 'A001')

local allowWrite = false
if allowWrite then
    excel:save('data/lua_help_demo.xlsx')
end
excel:close()
```

## 事件挂接

分别解析和打印 JSON/XML/配置对象；创建 Excel 后写入一个安全示例值；只有 allowWrite 明确打开时才保存。

## 正常、空结果和错误结果

内存对象可以转换回文本；Excel 对象正常关闭；保存失败时应由调用方补充错误提示和文件权限检查。

## 常见错误与排查

路径不能写死为机器绝对路径；JSON/XML 解析失败要停止后续访问；配置键和值的 section 必须与实际文件格式一致。

## 相关 API

`CTNJsonValue.fromString`, `CTNJsonValue.setString`, `CTNJsonValue.toPrintString`, `CTNXMLUtil.fromString`, `CTNXMLUtil.toString`, `CConfigMgr.FromString`, `CConfigMgr.vs`, `CTNXExcel.newEmpty`, `CTNXExcel.addSheet`, `CTNXExcel.set`, `CTNXExcel.save`, `CTNXExcel.close`
