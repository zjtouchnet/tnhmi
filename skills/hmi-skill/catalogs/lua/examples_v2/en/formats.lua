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
