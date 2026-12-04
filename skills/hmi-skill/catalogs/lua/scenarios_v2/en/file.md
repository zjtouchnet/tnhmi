# File Read/Write, Path Checks, and Overwrite Confirmation

Keep paths project-relative and confirm overwrite/delete operations.

## When to Use

Use permitted project-relative data paths. Distinguish missing files, missing directories and access errors; decide whether overwriting is allowed.

## Designer Preparation

Prepare data/lua_help_demo.

## Complete Script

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

## Event Wiring

Bind the named functions to page load, button, timer, or close events as described above. Do not run polling loops on the GUI thread.

## Results

- The operation completes and the UI/status is updated.
- Empty data is handled without indexing a missing row.
- Errors are displayed and subsequent writes or UI updates stop.

## Common Problems

Check control IDs, settings, return values, and luaError/lastError. Keep write switches disabled until the target is verified.

## Related APIs

`CTNFileUtil.directoryExists`, `CTNFileUtil.createDirectory`, `CTNFileUtil.fileExists`, `CTNFileUtil.error`, `cutil.writeFile`, `cutil.readFileAsString`, `CUILuaUtil.msgConfirm`
