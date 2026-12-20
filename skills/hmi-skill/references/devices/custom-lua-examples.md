# custom_lua 采集示例 B–K

模板取自 TNDAS 的 custom_lua 规范，供[编写采集脚本和配置](custom-lua.md)时按需查阅。每个代码块为独立的虚构协议，不能拼接执行，不能据此推测现场参数。AI 不执行收发、采集、写入或部署。按[脚本契约](custom-lua-contract.md)为实际型号补齐静态头和配置。 无头示例按通用只读型号演示回调，默认测试点为 VAR 段、value 地址、STRING 类型、128 字节。B 和 J 含独立的静态头。

## B. 被动 CSV 连续上传，一帧多点

TCP 客户端不发请求。只消费一条完整记录，CRLF 保留在返回值中。无新帧时返回超时，宿主按等待处理。更换成串口时补齐 COM 的 defaults、段集和型号接口。

```lua
--[=[
version,1
company,example,示例厂家,连续输出,instrument
[models]
model,STREAM,连续输出,TCP
[defaults]
STREAM,TCP,tcp_ip,
STREAM,TCP,tcp_port,6001
STREAM,TCP,transport,tcp
STREAM,TCP,timeout,1000
[params]
transport,传输方式,tcp,tcp,持续接收
timeout,接收超时,1000,,毫秒
[model_segment_sets]
model_segment_set,STREAM,TCP,s,0,0
[segments]
s,MEAS,float,,,,r
[segment_data_types]
s,MEAS,REAL32
[address_grammars]
s,MEAS,enum,temp|rh,allowArray=false
]=]
-- example: passive
function dc_receive(points, dev)
    local rc, line = dc:recvUntil("\r\n")
    if rc ~= 0 then return rc end
    local f = dc:csv(line:sub(1,-3))
    if not f or #f ~= 3 or f[1] ~= "ENV" then return dc.ERR_FORMAT end
    for _, p in ipairs(points) do
        local n = tonumber(f[p.addr == "temp" and 2 or 3])
        dc:result(p.id, n and 0 or dc.ERR_FORMAT, n)
    end
    return 0
end
```

### B 的配置示意

假设资料明确指定 STREAM 型号、TCP 客户端、每秒采样一次。设备逻辑驱动为 `custom_lua.dll`，dc_dev_model_name 为 STREAM，tcp_port 为 6001。tcp_ip 待现场确认。ext_prop 中 protocol 和 transport 均为 tcp，timeout 为 1000，lua_script 为上面的完整源码字符串。以下数据只演示如何对应段、地址、类型与权限。

```csv
model,interface,var_name,segment,offset_addr,data_type,data_len,bit_start,read_write_type,get_cycle,var_unit
STREAM,TCP,温度,MEAS,temp,REAL32,1,-1,0,1000,℃
STREAM,TCP,相对湿度,MEAS,rh,REAL32,1,-1,0,1000,%
```

## C. 主动 ASCII 单点，定界收帧

transport=tcp 或 com。应答 V=42 后跟回车换行。用锚定模式排除尾部噪声。

```lua
-- example: line
function dc_read(addr, dev, p)
    if addr ~= "value" then return dc.ERR_ADDRESS end
    local rc, line = dc:request("VALUE?\r\n", 500, "\r\n")
    if rc ~= 0 then return rc end
    local n = line:match("^V=(%d+)\r\n$")
    if not n then return dc.ERR_FORMAT end
    return 0, n
end
```

## D. 二进制协议，多次交互与 CRC

transport=tcp 或 com。先握手，再发采集指令。响应包含站号、功能码、数据长度、两字节无符号整数、低字节在前的 Modbus CRC。串口有多个站时，同一个总线实例按点地址的站号依次调用，不能并行发包。

```lua
-- example: binary
function dc_read(addr, dev, p)
    local rc, ack = dc:requestHex("AA 55", 200, 1)
    if rc ~= 0 then return rc end
    if ack ~= "06" then return dc.ERR_NAK end
    local station = tonumber(dc:getConfigure("dev_addr"))
    if not station or station < 1 or station > 247 then return dc.ERR_CONFIG end
    local cmd = string.char(station, 65)
    rc = dc:send(cmd..dc:pack("UINT16",dc:crc16(cmd),"LE"))
    if rc ~= 0 then return rc end
    local h
    rc,h = dc:recvLen(3)
    if rc ~= 0 then return rc end
    if h:sub(1,2) ~= cmd or h:byte(3) ~= 2 then return dc.ERR_MISMATCH end
    local tail
    rc,tail = dc:recvLen(4)
    if rc ~= 0 then return rc end
    if dc:unpack("UINT16",tail,3,"LE") ~= dc:crc16(h..tail:sub(1,2)) then
        return dc.ERR_CRC
    end
    return 0, tostring(dc:unpack("UINT16",tail))
end
```

## E. Modbus TCP、RTU、ASCII 与 RTU 透传

按实际链路选择 mb_tcp、mb_rtu、mb_ascii、mb_rtutcp。示例假设手册明确说明 30004 对应 FC04 的 PDU 偏移 3，两个寄存器组成一个高字在前的 UINT32。不要将这个基址套用于其他仪表。

```lua
-- example: mb_tcp
function dc_read(addr, dev, p)
    if addr ~= "value" then return dc.ERR_ADDRESS end
    local rc, regs = dc:modbusRead(4, 3, 2)
    if rc ~= 0 then return rc end
    return 0, tostring(regs[1]*65536 + regs[2])
end
```

## F. UDP 请求响应

transport=udp。每次接收一个数据报，检查回显事务号和完整格式。对端和本地端口由宿主设置。

```lua
-- example: udp
local seq = 0
function dc_read(addr, dev, p)
    seq = (seq+1)%65536
    local rc, data = dc:request("Q,"..seq, 500)
    if rc ~= 0 then return rc end
    local id, n = data:match("^R,(%d+),(%d+)$")
    if tonumber(id) ~= seq then return dc.ERR_MISMATCH end
    return 0, n
end
```

## G. HTTP JSON 与 XML

transport=http 或 https。示例只读 GET，返回值中包含 XML 字段。HTTP 只接受成功状态 200，设备路径必须以 / 开头。若厂商只支持 POST 查询，核对其只读语义后使用 dc:http("POST","/query",body,auth)。

```lua
-- example: http
function dc_read(addr, dev, p)
    local rc, data = dc:http("GET","/live")
    if rc ~= 0 then return rc end
    local obj = dc:jsonDecode(data)
    if type(obj) ~= "table" or type(obj.payload) ~= "string" then return dc.ERR_FORMAT end
    local n = dc:xmlText(obj.payload,"Meter/Value")
    if not tonumber(n) then return dc.ERR_FORMAT end
    return 0,n
end
```

## H. 分阶段测量

transport=tcp 或 com。示例为虚构的两步命令，不代表真实 SDI-12 电气时序。每次到期只推进一步，间隔不足时不阻塞线程。下一次读取不重复启动。真实仪表若有最大有效期，应同时记录过期时间。

```lua
-- example: poll
local ready
function dc_poll(points, dev)
    if not ready then
        local rc, ack = dc:request("MEASURE\r\n",300,"\r\n")
        if rc ~= 0 then return rc end
        local delay = tonumber(ack:match("^WAIT (%d+)\r\n$"))
        if not delay or delay > 60000 then return dc.ERR_RESPONSE end
        ready = dc:now()+delay
        return dc.ERR_TIMEOUT
    end
    if dc:now() < ready then return dc.ERR_TIMEOUT end
    ready = nil
    local rc, line = dc:request("FETCH\r\n",300,"\r\n")
    if rc ~= 0 then return rc end
    local n = line:match("^(%d+)\r\n$")
    if not n then return dc.ERR_FORMAT end
    for _,p in ipairs(points) do dc:result(p.id,0,n) end
    return 0
end
```

## I. 设备历史游标

这里只展示按设备序号取一条记录的过程。插件返回当前采样值，宿主仍用采集时间。需要将设备原始时间写入历史库的场景，必须另行扩展宿主，不能把历史行伪装成实时补录。断线后 Lua 游标会丢失，正式交付要由外层提供持久化检查点和去重。

```lua
-- example: history
local cursor = 0
function dc_read(addr, dev, p)
    local rc,line = dc:request("NEXT "..cursor.."\r\n",500,"\r\n")
    if rc ~= 0 then return rc end
    local id,n = line:match("^(%d+),(%d+)\r\n$")
    if not id or tonumber(id) <= cursor then return dc.ERR_MISMATCH end
    cursor = tonumber(id)
    return 0,n
end
```

## J. 设备作为 TCP 客户端主动连接采集端

设置 tcp_ip 为本机监听地址，tcp_port 为监听端口，peer_ip 为实际允许的设备地址。示例测试只允许本机。按 CRLF 收帧。需要双向会话、应答或多对端路由的监听协议仍应扩展传输层。

```lua
--[=[
version,1
company,example,示例厂家,单设备监听,reader
[models]
model,PUSH,扫码器,TCP
[defaults]
PUSH,TCP,tcp_ip,127.0.0.1
PUSH,TCP,tcp_port,6002
PUSH,TCP,transport,listen
PUSH,TCP,peer_ip,127.0.0.1
PUSH,TCP,timeout,1000
[params]
transport,传输方式,listen,listen,单设备监听
peer_ip,允许的设备地址,,,必须填写
timeout,通信超时,1000,,毫秒
[model_segment_sets]
model_segment_set,PUSH,TCP,push,0,0
[segments]
push,VAR,string,,,,r
[segment_data_types]
push,VAR,STRING
[address_grammars]
push,VAR,enum,value,allowArray=false
]=]
-- example: listen
function dc_receive(points, dev)
    local rc, line = dc:recvUntil("\r\n")
    if rc ~= 0 then return rc end
    local barcode = line:match("^ID:(%d+)\r\n$")
    if not barcode then return dc.ERR_FORMAT end
    for _,p in ipairs(points) do dc:result(p.id,0,barcode) end
    return 0
end
```

## K. 变量快照、告警、编解码和生命周期自检

此例只用于测试，不当作现场采样。测试程序绑定一个只读查找函数，令 outside 的值为文本 42。

```lua
-- example: helpers
function dc_init(dev)
    assert(os == nil and io == nil and require == nil and debug == nil)
    assert(dc:crc16("123456789") == 0x4B37 and dc:crc32("123456789") == 0xCBF43926)
    assert(dc:lrc("A") == 191 and dc:sum8("A") == 65)
    assert(dc:bit(12,2) == 1 and dc:csv('"x,y",,3')[2] == "")
    assert(dc:hex(dc:pack("UINT16",4660)) == "1234")
    assert(dc:hex(dc:pack("BCD16","1234")) == "1234")
    assert(dc:jsonDecode(dc:jsonEncode({x={7,"a\nb"}})).x[2] == "a\nb")
    assert(dc:unpack("REAL32",dc:pack("REAL32",12.5,"SWAP"),1,"SWAP") == 12.5)
    return 0
end
function dc_reopen(dev)
    return dc:log("reopened")
end
function dc_read(addr, dev, p)
    local v = dc:getByID("outside")
    if not v then return dc.ERR_CONFIG end
    dc:event("heat","温度过高",tonumber(v)>40)
    return 0,v
end
function dc_close(dev)
    return 0
end
```
