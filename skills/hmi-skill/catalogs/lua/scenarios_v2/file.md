# 文件读写、路径检查和覆盖确认

所有路径保持项目相对，并对覆盖和删除显式确认。

## 适用条件与选择建议

只在工程允许的相对数据目录中读写。文件不存在、父目录不存在和权限不足是不同问题；写入前确认覆盖策略。

## 设计器准备

使用项目相对的 data/lua_help_demo 目录，不使用机器绝对路径。写入前检查目录和文件是否存在；覆盖必须经过用户确认，默认安全开关关闭。

## 完整脚本

```lua
local files = CTNFileUtil()
local directory = 'data/lua_help_demo'
local path = directory .. '/output.txt'

if not files:directoryExists(directory) then
    if not files:createDirectory(directory) then
        ui:warn('创建目录失败：' .. files:error())
        return
    end
end

if files:fileExists(path) then
    if not ui:msgConfirm('覆盖确认', '文件已存在，是否覆盖？') then
        return
    end
end

local allowWrite = false
if not allowWrite then
    ui:warn('文件写入安全开关未打开')
    return
end

if not cutil:writeFile(path, 'TN HMI Lua 示例') then
    ui:warn('写入失败；请检查目标路径、权限和文件写入安全开关')
    return
end

local content = cutil:readFileAsString(path, 100)
print(content)
```

## 事件挂接

创建目录后检查目标文件；用户确认且 allowWrite 打开后才写入；读取使用明确长度并检查返回值。

## 正常、空结果和错误结果

目录不存在时尝试创建；文件存在时不自动覆盖；读取失败显示文件工具错误。

## 常见错误与排查

不要拼接未经检查的用户路径；不要把示例复制到生产目录直接覆盖文件；真实项目应增加路径白名单。

## 相关 API

`CTNFileUtil.directoryExists`, `CTNFileUtil.createDirectory`, `CTNFileUtil.fileExists`, `CTNFileUtil.error`, `cutil.writeFile`, `cutil.readFileAsString`, `CUILuaUtil.msgConfirm`
