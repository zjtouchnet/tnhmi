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
