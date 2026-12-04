# HMI Lua HTTP 客户端

## 版本与线程

使用新注册的 `CTNHttpUtil()` 或 `CTNHttpUtil.new()`，不要实例化 C++ `Request/Result/TNHttpResponse`。可检查 `type(CTNHttpUtil)=='table'` 判断是否存在，但“构造名存在”不等于网络连接可用。旧运行器没有新注册时要明确升级缺口，不自动换成一个返回约定不同的接口。

请求是**同步**调用；`batch` 内部并发，但 Lua 仍等待。GUI事件中不能进行长请求，标准实现见 `assets/examples/lua-standard/background-http.lua`。每个 worker 内创建并关闭客户端；同一实例跨 OS 线程调用会被拒绝。`ui:allThreadStop()` 是后台任务取消状态查询，关闭页面会触发协作取消；不是用户点击取消后撤销已经发送的 POST。

## 请求和返回

```lua
local http = CTNHttpUtil()
local configured, configError = http:setTimeout(3000, 1000)
if not configured then http:close(); return nil, configError end
http:setMaxResponseSize(1048576)
local response, preparationError = http:get(serviceUrl)
if not response then http:close(); return nil, preparationError end
local ok = response:getInt('code') == 1
local status = response:getInt('statusCode')
local body = http:getBody(response)
http:close()
return ok, status, body
```

这段为函数/事件主体，`serviceUrl` 必须来自已核对的项目配置。生成完整页面时合入具名函数，不在顶层自动发请求。

- 配置/参数/循环JSON以及发送准备阶段取消：`nil,error`。调用前先核对两个返回值。
- 网络传输/HTTP失败：仍返回 `CIntent`。`code=1` 表示传输完整且 HTTP 2xx；`code=-1` 是失败，**不是 HTTP 状态码**。
- `transportOk` 与 `ok` 为布尔值；HTTP429可有 `transportOk=true`、`ok=false`、`statusCode=429`。业务JSON中的成功字段还要另外检查。
- 二进制用 `http:getBody(response)`，不能依赖旧 `CIntent:get('body')` 保留 NUL。大文件优先 `download`，不要在 Lua 中拼接整文件。
- 响应头：`response:getHelp('help', headers)` 得到 `CSelectHelp` 的 `name/value` 多行；保留重名头。
- 统计：`response:getIntent('stats', stats)`；保留旧拼写 `stats:getDobule('totalMs')`，字节数为十进制字符串。

## 常用接口

| 需求 | Lua调用 |
|---|---|
| 普通请求 | `get/head/options/del(url, options)`；`post/put/patch(url, body, options)` |
| JSON/表单 | `postJson(url, tableOrJsonString, options)`；`postForm(url, fields, options)` |
| 统一请求表 | `request{method='POST',url=url,json={name='A'}}` |
| 认证 | `setBearerToken(token)`、`setToken(header, token, prefix)`、`setApiKey(header,key)`、`setAuth('basic',user,password)` |
| 文件 | `postMultipart(url, {{name='file',path=path}}, {form=fields})`、`uploadRaw(url,path)`、`download(url,path,{resume=true})` |
| 批量 | `batch({{url=a},{url=b}}, {concurrency=2,timeoutMs=5000})`，逐项检查CIntent，不把部分成功说成全部成功 |
| 限制 | `setTimeout(totalMs,connectMs)`、`setMaxResponseSize(bytes)`、`setMaxDownloadSize(bytes)`、`setBatchMemoryLimit(bytes)` |
| 生命周期 | 同一worker内复用客户端/连接缓存；最后 `close()`，幂等；关闭后创建新实例，已经返回的响应仍可读 |

精确47个方法签名见 `catalogs/lua/http_client_contract.json`，逐方法例子在 `api_examples_v2.json`，不要从 C++ 头文件猜默认参数/返回值。Lua 中没有 C++ 的 `upload()` 便捷重载，文件表单使用 `postMultipart`。

## JSON响应取值

`getBody`返回正文，不是Lua table。使用已发布的`CTNJsonValue`类型化访问；`getValue`返回原生`rapidjson::Value`节点，`tostring(node)`只会得到userdata表示，不能作为字段文本，也不猜节点有`toString()`。

```lua
local json = CTNJsonValue()
if not json:fromString(body) then return nil, "invalid JSON" end
local function field_text(ptr)
  if not json:has(ptr) then return nil, "missing field: " .. ptr end
  local kind = json:vt(ptr)
  if kind == "bool" then return json:vb(ptr, false) and "true" or "false" end
  if kind == "null" then return "null" end
  if kind == "object" or kind == "array" then return nil, "non-scalar: " .. ptr end
  return json:vs(ptr, "")
end
local message, err = field_text("/message")
if message == nil then return nil, err end
return message
```

这也是函数主体片段。路径用JSON Pointer；`has`区分缺失与显式null。字符串/普通数值显示可用`vs`，布尔用`vb`；`vs`不保证原始数字词法、精确大整数或小数精度，不能用它认证64位数值。需要算术时查`vi/vf`的精确签名及类型范围，并按业务格式化；本片段明确拒绝对象/数组，需要其JSON文本时另查`vj`。按本轮字段一次用`lua_api.py --queries`查准确方法，不为猜API读取产品C++。业务成功还需核对实际字段和值；控件visible或工具passed不能证明解析正确，失败不得覆盖上次有效数据。这个例子不扩大HTTP成功、超时或业务JSON成功的定义。

## HTTP规则

- 基址末尾斜杠有意义：`https://host/api/` + `events` 是 `/api/events`，`/events` 是主机根路径。请求文本由调用方保证 UTF-8。
- HTTPS默认验证证书/主机名；按需配置CA和mTLS，不用关闭校验解决正式连接问题。认证值不写死进例子、不输出到日志。
- `headers/query/form` 使用 map 或有序 `{name,value}` 数组，重复键用数组；JSON对象与数组不要混用键。`CTNHttpUtil.NULL` 表示JSON null。
- `body/json/form/multipart/uploadFile/parts` 选择匹配的正文形式；multipart可附form。GET/HEAD不带正文，不手动设置 Content-Length/Transfer-Encoding 或 multipart boundary。
- 默认总超时120000ms、连接10000ms；为具体操作设置更小且合理的值。重试不是纠正参数错误的方法，非幂等请求不自动重放。
- `setProgressCallback(function(...) return true end)` 可中断传输；回调不重入同一客户端。准备前取消尽早返回，已发送请求的外部效果不能回滚。
- `close()` 不等于取消，GC只是兜底，不在生产循环里反复强制GC。多任务之间不共享HTTP实例、可变CIntent或未加锁Lua表。

本机 loopback 验证覆盖真实 JSON、form、认证头、NUL二进制、重复头、HTTP429、超时后同客户端恢复、非法参数、循环JSON、帧头拒绝、混合批量、下载和关闭。它不是公网HTTPS、目标设备、PLC或真实模型Pane验收。
