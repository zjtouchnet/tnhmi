-- CConfigMgr 直接使用类名构造，不要调用 new 或 .call
local config = CConfigMgr()

-- 第四个参数为 true 时，段或键不存在也会自动创建
config:SetValue("host", "connection", "127.0.0.1", true)
config:SetValue("port", "connection", "9000", true)
config:SetValue("retry", "connection", "3", true)

local host = config:vs("host", "connection")
local port = config:valueInt("port", "connection")
print("server:", host, port)

-- 可先导出为字符串进行检查；不要把客户地址或密码写进示例
local content = config:ToString()
print(content)

-- TODO: 只有确认目标文件后才启用文件写入
-- config:ToFile("config/example.ini")
