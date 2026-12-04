# JSON, XML, Configuration, and Excel

Prepare structured formats and write output safely.

## When to Use

Prepare structured formats and write output safely.

## Designer Preparation

Use the project-relative data directory and confirm output files.

## Complete Script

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

## Event Wiring

Bind the named functions to page load, button, timer, or close events as described above. Do not run polling loops on the GUI thread.

## Results

- The operation completes and the UI/status is updated.
- Empty data is handled without indexing a missing row.
- Errors are displayed and subsequent writes or UI updates stop.

## Common Problems

Check control IDs, settings, return values, and luaError/lastError. Keep write switches disabled until the target is verified.

## Related APIs

`CTNJsonValue.fromString`, `CTNJsonValue.setString`, `CTNJsonValue.toPrintString`, `CTNXMLUtil.fromString`, `CTNXMLUtil.toString`, `CConfigMgr.FromString`, `CConfigMgr.vs`, `CTNXExcel.newEmpty`, `CTNXExcel.addSheet`, `CTNXExcel.set`, `CTNXExcel.save`, `CTNXExcel.close`
