# custom_lua 多型号和写确认示例 A、L、M

模板取自 TNDAS 的 custom_lua 规范，供[编写采集脚本和配置](custom-lua.md)时按需查阅。每个代码块为独立的虚构协议，不能拼接执行，不能据此推测现场参数。AI 不执行收发、采集、写入或部署。按[脚本契约](custom-lua-contract.md)为实际型号补齐静态头和配置。 只有用户要求且有明确协议和权限依据时才生成写逻辑。默认只读，用 A 参考多型号接口时去除写段与写回调。确认应答后由宿主独立回读，超时或结果未知不重发。

## A. 双接口、多型号、登录、批读、写确认与回读

ENV1 可走 TCP 和串口，ENV2 仅串口且少一个可写区，站号和波特率不同。示例设备只有 TCP 需要登录，响应为一行 JSON。一次 READ 读取全部到期字段。有缺失的字段单独失败，目标温度按整数写，显式 OK 才确认。真实写入必须另行授权。此例的 lost 是测试用错误地址，不要配置到生产点表。

```lua
--[=[
version,1
company,example,示例厂家,环境仪表,instrument
[models]
model,ENV1,环境仪一型,TCP;COM
model,ENV2,环境仪二型,COM
[defaults]
ENV1,TCP,tcp_ip,
ENV1,TCP,tcp_port,6000
ENV1,TCP,transport,tcp
ENV1,TCP,dev_addr,1
ENV1,TCP,timeout,1000
ENV1,TCP,connect_timeout,3000
ENV1,COM,com_port,1
ENV1,COM,serial_device_path,
ENV1,COM,baud_rate,9600
ENV1,COM,data_bits,8
ENV1,COM,stop_bits,1
ENV1,COM,parity,0
ENV1,COM,transport,com
ENV1,COM,dev_addr,7
ENV1,COM,timeout,1200
ENV2,COM,com_port,1
ENV2,COM,serial_device_path,
ENV2,COM,baud_rate,19200
ENV2,COM,data_bits,8
ENV2,COM,stop_bits,1
ENV2,COM,parity,2
ENV2,COM,transport,com
ENV2,COM,dev_addr,8
ENV2,COM,timeout,1500
[params]
transport,传输方式,tcp,tcp;com,与所选端口一致
dev_addr,站号,1,,仪表地址
serial_device_path,串口路径,,,可选设备路径
connect_timeout,连接超时,3000,,毫秒
timeout,读写超时,1000,,毫秒
[model_segment_sets]
model_segment_set,ENV1,TCP,env1,0,2
model_segment_set,ENV1,COM,env1,0,2
model_segment_set,ENV2,COM,env2,0,0
[segments]
env1,MEAS,float,,,,r
env1,SET,word,,,,rw
env2,MEAS,float,,,,r
[segment_data_types]
env1,MEAS,REAL32
env1,SET,INT16
env2,MEAS,REAL32
[address_grammars]
env1,MEAS,enum,temp|rh,allowArray=false
env1,SET,enum,target,allowArray=false
env2,MEAS,enum,temp,allowArray=false
[segment_descriptions]
env1,MEAS,实时温湿度
env1,SET,目标温度
env2,MEAS,实时温度
[segment_units]
env1,SET,fixed,℃
env2,MEAS,fixed,℃
]=]
-- example: batch
local function query(cmd)
    return dc:request(cmd.."\r\n", dc:remaining(), "\r\n")
end
function dc_open(dev)
    if dc:getConfigure("transport") == "com" then return 0 end
    local rc, reply = query("HELLO")
    if rc ~= 0 then return rc end
    if reply ~= "READY\r\n" then return dc.ERR_PERMISSION end
    return 0
end
function dc_batch_read(points, dev)
    local rc, data = query("READ "..dc:getConfigure("dev_addr"))
    if rc ~= 0 then return rc end
    local obj = dc:jsonDecode(data)
    if type(obj) ~= "table" then return dc.ERR_FORMAT end
    for _,p in ipairs(points) do
        local v = obj[p.addr]
        if type(v) == "number" then dc:result(p.id, 0, v)
        else dc:result(p.id, dc.ERR_FORMAT) end
    end
    return 0
end
function dc_write(addr, value, dev, p)
    if p.area ~= "SET" or addr ~= "target" then return dc.ERR_PERMISSION end
    if value < 0 or value > 60 then return dc.ERR_RANGE end
    local rc, ack = query("SET "..dc:getConfigure("dev_addr").." "..value)
    if rc ~= 0 then return rc end
    if ack ~= "OK\r\n" then return dc.ERR_NAK end
    return 0
end
```

## L. 一次命令批量写入

虚构协议约定只允许同时写两个 UINT16。单点写请求被拒绝，不读取其他旧值凑数。宿主单点写队列不会自动拼装批写。此例由插件客户端直接调用 batchWrite 测试。

```lua
--[=[
version,1
company,example,示例厂家,双路仪表,instrument
[models]
model,MW,双路仪表,TCP
[defaults]
MW,TCP,tcp_ip,
MW,TCP,tcp_port,6003
MW,TCP,transport,tcp
MW,TCP,timeout,1000
[params]
transport,传输方式,tcp,tcp,双路控制
timeout,通信超时,1000,,毫秒
[model_segment_sets]
model_segment_set,MW,TCP,mw,0,4
[segments]
mw,W,word,0,1,,w
[segment_data_types]
mw,W,UINT16
]=]
-- example: multiwrite
function dc_read(addr, dev, p)
    return dc.ERR_PERMISSION
end
function dc_batch_write(points, dev)
    if #points ~= 2 then return dc.ERR_PARAM end
    local values = {}
    for _,p in ipairs(points) do values[p.addr] = p.value end
    if not values["0"] or not values["1"] then return dc.ERR_ADDRESS end
    local cmd = "WR,"..values["0"]..","..values["1"].."\r\n"
    local rc,reply = dc:request(cmd,500,"\r\n")
    if rc ~= 0 then return rc end
    if reply ~= "OK\r\n" then return dc.ERR_NAK end
    for _,p in ipairs(points) do dc:result(p.id,0) end
    return 0
end
```

## M. 单寄存器写入及独立回读

仅当手册明确允许 FC06 时选用。示例只开放 PDU 地址 10，写值范围 0–100。使用专用方法，读回调不能调用它。FC06 确认和 FC03 回读是不同请求。

```lua
--[=[
version,1
company,example,示例厂家,设定寄存器,instrument
[models]
model,REG1,设定仪表,TCP
[defaults]
REG1,TCP,tcp_ip,
REG1,TCP,tcp_port,502
REG1,TCP,transport,mb_tcp
REG1,TCP,dev_addr,1
REG1,TCP,timeout,1000
[params]
transport,传输方式,mb_tcp,mb_tcp,原生协议
dev_addr,站号,1,,一至二百四十七
timeout,通信超时,1000,,毫秒
[model_segment_sets]
model_segment_set,REG1,TCP,reg,2,2
[segments]
reg,REG,word,10,10,,rw
[segment_data_types]
reg,REG,UINT16
]=]
-- example: register
function dc_write(addr, value, dev, p)
    if value < 0 or value > 100 then return dc.ERR_RANGE end
    return dc:modbusWriteRegister(tonumber(addr),value)
end
function dc_read(addr, dev, p)
    local rc, data = dc:modbusRead(3,tonumber(addr),1)
    if rc ~= 0 then return rc end
    return 0, data[1]
end
```
