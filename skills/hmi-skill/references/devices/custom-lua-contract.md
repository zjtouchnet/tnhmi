# custom_lua 脚本与配置契约

本页随技能提供，依据 TNDAS 自定义采集脚本契约 v1（Lua 5.1，ABI 6）。用于[编写脚本和配置](custom-lua.md)。下述调度、连接、收发和回读描述宿主与插件的行为。AI 仅生成源码和配置，不执行这些操作。

## 1. 脚本位置

逻辑驱动名为 `custom_lua.dll`，Linux 同名。不要换成聚合库文件名。每个接口实例独立持有源码、状态和连接。宿主将 `dc_dev.ext_prop.lua_script` 作为完整字符串传给实例。它不属于一般限长参数。源码只能是 UTF-8 文本，最大 131072 字节，不含 NUL，不接受字节码。用 JSON 序列化器保存源码中的引号和换行，解码一次应与原文相同。

实例未装脚本时目录为通用 custom_lua、只读 VAR。带静态头的脚本按自己的型号、接口和段集生成配置。不要凭通用目录改掉已有型号。不要把脚本存到点位 `lua_str`、旧驱动的文件路径或 HMI 页面 Lua。

## 2. 设备、接口和点表

设备字段沿用 `dc_dev` 的 prog_id、dc_dev_model_name、tcp_ip、tcp_port、com_port、baud_rate、data_bit、stop_bit、parity_bit、dev_addr。不要虚构现场编号。区分宿主字段与下表中传入插件的 data_bits、stop_bits、parity 等键。扩展属性 `ext_prop` 是 JSON 对象，包含 protocol、transport、timeout 与 lua_script。网络口的 metadata 接口为 TCP，串口为 COM。protocol 取 tcp、udp 或 com，UDP 用 protocol=udp 和 transport=udp。超时为正整数毫秒。每种型号及接口单独核对默认值和覆盖值。

点配置对应 `dc_dev_var`。var_id 由宿主分配，offset_addr 是脚本收到的地址文本，get_cycle 单位为毫秒。read_write_type 为 0 只读、1 只写、2 虚拟、6 读写，虚拟变量不由插件采样。数值点 data_len 通常为 1，STRING 和 RAW 为字节容量。交换表头见[编写说明](custom-lua.md)。按实际导入器映射字段，不直接提交数据库。

## 3. 静态 metadata

完整只读头见[示例 B](custom-lua-examples.md)，双接口头见[示例 A](custom-lua-write-examples.md)。首字节必须是 `--[=[`，用独占一行的 `]=]` 关闭，中间为无引号 CSV。不要在字段中写英文逗号、换行或注释。段名和地址区分大小写。无头脚本选择型号 custom_lua，默认段 VAR，地址为任意非空标识，默认只读。自定义型号建议显式给出完整头。

| 区段 | 逐列格式 | 要点 |
|---|---|---|
| 顶层 | version,1 | 固定一行 |
| 顶层 | company,厂商键,中文名,实现说明,类别 | 类别如 instrument、plc、generic_protocol |
| [models] | model,型号键,显示名,接口列表 | TCP;COM 表示双口，兼容 Ethernet 表示 TCP |
| [defaults] | 型号键,接口,参数键,默认值 | 每个组合独立列齐，端口、站号、协议、超时不能串用 |
| [params] | 键,标题,默认值,选项,说明 | 枚举值用分号，普通数值范围写入说明。自定义参数同时在各适用 defaults 声明 |
| [model_segment_sets] | model_segment_set,型号键,接口,段集,最大读字节,最大写字节 | 同型号同接口仅一条。0 表示没有可靠的固定块上限，权限另行约束 |
| [segments] | 段集,段名,存储类型,起始,结束,位范围,权限 | 数字地址用十进制闭区间，0 ≤ 起始 ≤ 结束 ≤ 2147483647。符号地址两列都留空。位范围留空。权限 r、w、rw |
| [segment_data_types] | 段集,段名,原生类型 | 只能引用已声明的段，每段最多一行。指定后逐点强制校验。不同类型分段 |
| [address_grammars] | 段集,段名,enum,值1\|值2,allowArray=false | 也支持 regex 的固定写法 ^.+$，更复杂语义在脚本内验证。只支持标量 |
| [segment_descriptions] | 段集,段名,中文说明 | 写清地址含义、比例、状态和限制 |
| [segment_units] | 段集,段名,fixed,单位 | 同段不同单位时移到点表 var_unit |

同厂商只改地址段时，为每个型号给出自己的段集和 defaults，脚本按 `dc:getConfigure("model")` 选映射。不同接口能力不同则分开段集。地址与段名均为 1–127 字节。定义了枚举或数字范围就必须逐项通过。metadata 的块上限不能替代脚本对设备请求长度、站号和连续区间的校验。默认点表由配置工具另行提供，上表没有虚构新的 TNDAS 区段。

### 3.1 传输设置

| transport | 连接参数和作用 |
|---|---|
| tcp | TCP 客户端，tcp_ip、tcp_port，保持连接。短连接协议由宿主按会话重新打开 |
| com | CTNSerial，com_port 或 serial_device_path、baud_rate、data_bits、stop_bits、parity。校验 0 无、1 奇、2 偶。原始串口独占 |
| udp | 远端 IP、端口，可选 local_port，0 自动选择。一次接收一个报文 |
| listen | tcp_ip 为本地绑定地址，tcp_port 为监听端口，peer_ip 指定允许的对端。单连接，CRLF 分帧，只接收 |
| http、https | 逐次请求，端点受配置约束。HTTPS 需要编译 SSL 支持和可信根，可指定 ca_file，验证服务器身份 |
| mb_tcp、mb_rtutcp | 原生 Modbus TCP、RTU 透传 TCP。dev_addr 为 1–247 |
| mb_rtu、mb_ascii | 串口 Modbus，使用已有总线会话，RTU 数据位为 8。共享串口时必须在每个实例 ext_prop 明写相同 transport，驱动、波特率、数据位、停止位、校验位一致，dev_addr 为 1–247 的不同站号 |

connect_timeout 默认 3000ms，范围 1–60000ms。无头模板 timeout 默认 1000ms。自定义头需要用到的 transport、dev_addr、connect_timeout、peer_ip、local_port、ca_file、serial_device_path 和其他扩展键，应在 params 和对应 defaults 声明。不要让脚本指定任意新目的地址。网络口和串口基础参数以宿主实际传入值为准。

## 4. Lua 5.1 完整调用契约

### 4.1 回调

回调用全局 function 定义，参数依次传入。除 dc_read 的第二返回值外，第一个返回值是整数状态码。0 成功，负数失败。在 Lua 里 0 也是真，必须用 rc ~= 0 判断。dev 是接口编号文本。

| 回调签名 | 约定 |
|---|---|
| dc_init(dev) → rc | 可选。在通信前做参数检查、建立本地状态。顶层和 init 均不能收发 |
| dc_open(dev) → rc | 可选。已打开传输后做握手或认证。HTTP 连接在实际请求时才建立 |
| dc_reopen(dev) → rc | 可选。重连时替代 dc_open，需自己完成重新登录 |
| dc_close(dev) → rc | 可选。清理 Lua 状态，此阶段禁止发包，资源由插件关闭 |
| dc_read(addr, dev, p) → rc, value | 单读。仅定义它时，批读会按同一截止时间逐个调用 |
| dc_batch_read(points, dev) → rc | 一个或多个请求点。逐点调用 dc:result，单点强读和回读也走此入口 |
| dc_receive(points, dev) → rc | 被动收帧，逐项结果与批读相同。宿主到期驱动，非独立事件线程 |
| dc_poll(points, dev) → rc | 分步轮询，用局部状态保存阶段。无新数据时返回 dc.ERR_TIMEOUT |
| dc_write(addr, value, dev, p) → rc | 可选。校验请求、发送一次、检查应答。不可把仅成功发出当成设备确认 |
| dc_batch_write(points, dev) → rc | 可选。只用于协议原生的一次多点写。每个 p.value 为目标值，逐项 dc:result(p.id,rc)。定义后单写也通过此入口。未定义时拒绝多项批写 |

读入口至少一个。批读、接收、分步轮询三选一，优先于 dc_read。被动和分步模式在服务定时采样中把超时解释为暂未更新，断开仍按通信失败。每个回调一次完成，不能用死循环或 sleep 等待下一轮。

**请求点 p** 包含 id（本轮从 1 开始的请求项编号，跨轮不稳定）、area（段）、addr（原样地址字符串）、type（原生大写类型）、size（当前缓冲区字节数）。写入时还有 value。points 为已经通过地址和权限筛选的稠密数组，用 ipairs 遍历。不可把 p.id 当作 var_id。即使两个变量地址相同也要分别返回。

- dc:getPoints() 返回当前回调请求列表，不包含未到期点。dc:result(id,rc[,value]) 仅在批量类回调中使用。成功读取必须给出值。重复或越界 id 使整次回调失败，遗漏项返回 -405。部分失败时回调本身仍返回 0，分别给出每项的成功或错误。
- 一次回调总失败时不提交本轮结果。不要用上次缓存填补失败。新帧数值与上次相同仍应提交。重复的旧帧应根据协议序号过滤。主程序最多按 1024 项切批，不同周期或主动查询可能形成不同批次。
- 支持 BOOL、INT8/16/32/64、UINT8/16/32/64、BCD16/32/64、REAL32/64、STRING、RAW。宿主 FLOAT/DOUBLE 对应 REAL32/64。布尔用 true/false，64 位整数和 BCD 建议使用十进制文本以避免精度损失。RAW 为可含零字节的 Lua 字符串，STRING 不能含零。数值禁止 NaN、无穷和越界。不要同时在脚本和宿主做字序变换。

### 4.2 dc 对象的方法

统一用冒号调用。所有 ms 均为毫秒，缺省使用本次剩余预算。收发和报文解析必须受总时限约束，最后一次 I/O 出错后本次回调不能再发起 I/O。以完整帧为协议边界，TCP 单次 recv 可能只拿到部分数据。

| 调用 | 返回值及行为 |
|---|---|
| dc:getConfigure(key) | 配置文本或 nil，含 model、transport、dc_dev_id、timeout、tcp_ip、tcp_port、com_port、baud_rate、data_bits、stop_bits、parity 及已声明参数。数字自行 tonumber |
| dc:get(name[,dev]) | 本接口或指定接口已提交值的文本，未找到或无值返回 nil |
| dc:getByID(var_id) | 按全局变量编号取已提交值的文本。需要宿主绑定 |
| dc:getVarInfo(name,field[,dev]) | 文本或 nil。可用 var_id、var_name、dc_dev_id、segment、offset_addr、data_type、data_len、bit_start、read_write_type、get_cycle、value_scale、value、quality、source、has_value、sampled、error_code、time_ms、last_attempt_ms、last_success_ms、batch_id |
| dc:getPoints() | 当前请求项列表 |
| dc:result(id,rc[,value]) | 暂存当前请求项结果，无返回值 |
| dc:now()、dc:remaining() | 单调毫秒计数、回调剩余毫秒。前者不能作为历史时间戳 |
| dc:isConnected() | 底层已打开标志，不能证明对端在线 |
| dc:send(bytes[,ms])、dc:sendHex(hex[,ms]) | rc。发送原始字节或十六进制文本。写回调只允许一次原始发送 |
| dc:recv([ms])、dc:recvHex([ms]) | rc,data。取已缓存的剩余字节或一次底层读取，原始串口可只返回一字节。Hex 版本返回大写连续十六进制 |
| dc:recvLen(n[,ms]) | rc,bytes。精确取 n 字节，1–65536 |
| dc:recvUntil(delim[,ms]) | rc,bytes。返回值含分隔符，流的后续字节保留。分隔符 1–256 字节。UDP 和监听帧必须完整匹配 |
| dc:request(bytes[,ms[,frame]]) | rc,bytes。一次发出再接收。frame 为正整数表示定长，字符串表示原始结束符，省略为单次接收 |
| dc:requestHex(hex[,ms[,frame]]) | rc,hex。frame 仍按实际字节给出，不能把十六进制字符数当字节数 |
| dc:modbusRead(fc,offset,count) | rc,数组。仅 mb_*。FC01/02 返回 0 或 1，最多 2000 位。FC03/04 返回 UINT16，最多 125 个寄存器。offset 是 0–65535 的 PDU 地址。数组从 1 开始 |
| dc:modbusWriteRegister(offset,value) | rc。仅在写回调中允许，FC06 单寄存器，偏移和值均为 0–65535，单次写最多下发一次 |
| dc:jsonEncode(v) | Lua 标量或表编码成 JSON 文本。密集数组映射数组，字符串键表与空表映射对象。禁止稀疏数组、混合键、循环引用和非有限数值 |
| dc:http(method,path[,body[,auth]]) | rc,body。GET 或 POST，POST 为 JSON 文本，auth 是完整 Authorization 值。固定配置端点，无重定向。不得记录认证信息 |
| dc:hex(bytes)、dc:unhex(hex) | 大写十六进制文本、原始字节。unhex 允许 ASCII 空白，奇数个字符或非法字符报错 |
| dc:pack(type,value[,order]) | 返回数值型二进制串。BE 大端、LE 小端、SWAP 四字节高低字交换。缺省 BE |
| dc:unpack(type,bytes[,index[,order]]) | 从第 index 字节开始解码，缺省 1。字序同 pack。返回值类型同写回调 |
| dc:bit(n,pos) | 取从最低位 0 开始的单个位，pos 为 0–31 |
| dc:crc16(bytes)、dc:crc32(bytes) | Modbus CRC16 和 IEEE CRC32 的无符号数值。校验字节顺序由协议决定 |
| dc:sum8(bytes)、dc:lrc(bytes) | 低 8 位累加和、累加和的二补数低 8 位 |
| dc:jsonDecode(s) | 返回 Lua 表或标量，格式错误为 nil。深度最多 32，JSON null 映射 nil，含 null 的数组不可依赖 # 或 ipairs，超出精确范围的整数为字符串 |
| dc:xmlText(s,path) | 按根节点开始的斜杠路径取第一个匹配元素的直接文本，无值返回 nil。无 XPath |
| dc:csv(line) | 返回单行字段数组，保留空字段，支持引号和双引号转义，格式错误返回 nil。先去掉行终止符 |
| dc:log(text)、dc:logHex(bytes) | rc。只保留最后一条调试文本，最多 512 字节。由宿主读取，不上报日志原文 |
| dc:event(id,message,active) | rc。每次打开最多 16 个固定告警编号，id 仅小写字母、数字、下划线，最长 48 字节。描述使用中文，不能包含半角逗号和换行，最长 160 字节。active 用布尔。回调成功才提交快照，告警及恢复显式调用，遗漏不代表恢复 |

### 4.3 错误、权限与运行约束

| Lua 常量 | 对应状态 |
|---|---|
| OK、ERR_PARAM、ERR_UNSUPPORTED、ERR_BUSY、ERR_CANCELED | 0、-2、-6、-8、-9 |
| ERR_OFFLINE、ERR_TIMEOUT、ERR_SEND、ERR_RECV | -103、-104、-105、-106 |
| ERR_CONFIG、ERR_ADDRESS、ERR_AREA、ERR_TYPE、ERR_RANGE | -200、-202、-203、-204、-209 |
| ERR_SIZE、ERR_CRC、ERR_FORMAT、ERR_OVERFLOW | -301、-305、-307、-308 |
| ERR_PROTOCOL、ERR_DEVICE、ERR_DEVICE_BUSY、ERR_NAK、ERR_RESPONSE、ERR_MISMATCH、ERR_PERMISSION | -400、-401、-402、-403、-405、-406、-408 |

常量通过 dc. 前缀访问。底层函数可能直接返回其他 TNDAS_ERR_*，应原样传递。批读由插件汇总为 0、-500 部分失败或 -501 全部失败。连接失败、坏地址、报文错误以及设备告警使用主程序已有事件路径，避免脚本反复上报。设备告警借助 $event_snapshot 接入 dev_alarm 和 dc_event 队列。插件内部脚本异常通过驱动返回码与 $lua_error 诊断，不要把点位业务 Lua 的统计当作协议脚本统计。

- 每个 Lua 状态分配上限 4 MiB，单次回调约 50 万条 Lua 指令。顶层与初始化分别限 500ms。网络收发共享回调截止时间。单条原始报文上限 65536 字节。原生库缓冲、系统调度、阻塞系统调用不受 Lua 指令钩子精确抢占。此机制适合经过审核的协议脚本，并非强隔离进程。
- 可用 assert、error、ipairs、pairs、next、select、tonumber、tostring、type、unpack、math、string、table、_G、_VERSION。禁止依赖 os、io、package、require、debug、动态加载、协程、pcall、xpcall、外部脚本文件和其他宿主私有对象。Lua 5.1 没有原生位运算符、string.pack、goto 或 //。
- 全局查找每次复制一个快照，不能保证多次查找间数据不变。无绑定时返回 nil。协议脚本不能通过全局变量接口写其他点。设备写权限由主程序和段权限共同决定。原始字节接口无法判断私有协议指令是否写设备，启用前必须审核所有出站命令，包括初始化、登录与读回调。严禁将未审脚本直接接到生产设备。
- 错误场景必须明确回复，写超时或应答不明时不重复下发。宿主在自己的写队列里进行确认和回读。UDP、二进制流要验证迟到应答。不要在真实生产端点自动复用示例的地址或指令。
