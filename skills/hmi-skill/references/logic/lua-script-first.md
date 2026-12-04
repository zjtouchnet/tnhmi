# Lua 发布对象与标准例子

新建运行时业务优先使用 Lua。按[动作与设备读写速查](lua-action-quick-start.md)选择准确接口，在页代码中复用原生动作和已登记数据。持续绑定、工程定义与专用算法仍按原生配置；已有事件保留原有挂接。

## 先分清对象、类型和宿主

页面运行时是 Lua 5.1 API，不是浏览器 JavaScript。优先复用下表的已发布接口；完整逐重载签名与例子在 `catalogs/lua/api_examples_v2.json`。同名 C++ 类存在，不等于 Lua 已注册；新 `CTNHttpUtil` 依赖包含 `runtime_http_lua` 的运行器，不能把旧安装包说成已支持。

| 任务 | 已有对象/构造类型 | 使用边界 |
|---|---|---|
| 页面、控件、事件、线程 | 全局 `ui`（`CUILuaUtil`） | 不自行 `ui=CUILuaUtil()` 替换当前页面对象；普通方法使用冒号 |
| 远程数据库 | 全局 `db`（`LuaICE`） | 绑定 `ice_m` 的包装器；配置数据库后才能查询，不是本地 SQLite |
| 工程本地数据库 | 全局 `ldb`（`LuaSQLite`） | 加载工程后绑定 `local_db`；内存库不代表重启持久化 |
| 参数、结果、字段行 | `CIntent()`、`CSelectHelp()`、`CParamString()`、`CSQLBatchStringHelp()` | CIntent 不是 Lua table；CSelectHelp 行从0开始；OTL参数按占位符顺序添加 |
| 图表、表格、树、列表 | `ui:getGrid/getTree/getListView`，`CLuaChartUtil/CLuaTimelineUtil/CLuaGantUtil` | 图表等先构造再 `setWnd`，不要凭空使用全局 `chart`；树使用真实 `id/parentId` 契约 |
| PLC 一次读写 | `ui:read/write`、`ui:readByID/writeByID` | 采集点 ID 不等于控件 ID/设备名；立即读取 `ui:luaError()`；持续显示优先绑定 |
| 文件、JSON、设置、时间 | `CTNFileUtil`、`CTNJsonUtil`、`CTNString`、`CEDateTime`、兼容工具表 `cutil` | 按精确签名使用；新文件用工程相对/已解析路径，不把机器绝对路径固化进工程 |
| HTTP/HTTPS | `CTNHttpUtil()` / `.new()` | 见 [HTTP契约](lua-http-client.md)，返回 CIntent；旧 `cutil:http*` 保持兼容 |
| TCP、串口、FTP、Redis | `CTNLuaTcpClient`、`Serial`、`CTNFtpUtil`、`CTNRedisClient` | 明确端点、超时、重试、断开；不把协议客户端当控件对象 |
| 浏览器、视频、推理 | `CTNLuaWeb`、`CTNLuaPlayer`、`CTNLuaInfer` | 绑定真实控件，检查目标平台支持；RK3506不具备浏览器能力 |

标准库 `string/table/math/os/io/coroutine` 与宿主能力是两层。不要因 `os.execute/package.loadlib` 可见，就擅自运行进程、安装依赖或加载用户未授权的 DLL。

原生绑定的`ui/ldb`及`CSelectHelp()/CParamString()`等C++包装对象是Lua `userdata`，不是普通Lua table。
不能用`type(ldb) ~= "table"`拒绝有效句柄，也不能把句柄存在当数据库已连通；必要时检查nil，随后核对真实API的返回值/错误。
这不改变JSON对象、数组或普通Lua数据表的类型判断，不应全局替换所有`type(x)=="table"`。

## 当前工程的 SQLite，不是另开内存演示库

工程已加载时，宿主将全局 `ldb` 绑定到 `local_db`，其真实文件是当前运行工程的 XDP。
在 DSH 隔离运行中这是该次运行的工作 `project.xdp`，不是源码 `.tnp`，也不是安装目录中另一个业务库。
需要在该工作库保存用户已要求的订单/批次等数据时，可复用 `ldb`；不要照抄通用内存演示中的
`ldb:login(':memory:', ...)`、`logout()` 或重新 `setSQLiteDB`，它们不是查询前置步骤。
若需求确实是独立数据库，需使用独立对象和已确认的持久路径，不能把当前工作库冒称独立库。

独立业务库可用已发布的`CTNLuaSQLiteUtil()`创建私有对象，再按实际允许路径`login(file, false, false)`，完成后调用`logout()`（无返回值，不做bool成功断言）。不要把这个对象再重绑到宿主`local_db`；页面级复用对象时按生命周期清理，未确认提交/回滚的状态先回读，不盲目重试。SQLite场景使用独立内存连接演示，不能据此宣称文件持久化已测。

通用`LuaSQLite`方法示例同样不得重新打开全局`ldb`。绑定已有`local_db`须用全新wrapper且之前没有login；方法本身无返回值，需后续只读查询确认。所选场景/owner的分层来源和保留边界见[例子修订记录](../../catalogs/lua/example-curation.json)，历史签名或reviewed标记不是运行验收。

按需精确查询 `LuaSQLite.begin/execSQL/commit/rollback/error/select`、`CParamString.add/toString`
和 `CSelectHelp.size/valueString`。本地 `execSQL`/事务操作返回布尔值，`select` 返回行数，
行数据写入 `CSelectHelp`，不能把返回数字当作行表。参数顺序及带类型占位符按该方法发布示例，
使用 `CParamString`，不猜 `cutil:toParamN` 等未发布别名，也不将字符串参数接口自动推成数字绑定接口。

### 中文文本的 SQLite 边界

持久化的 `.lua` 和生命周期源码按 UTF-8 编写；当前运行端在**页面模型装载边界**转换一次，而不是在 Lua 执行入口统一转换：

| 来源 | 当前装载链及字节约定 |
|---|---|
| 配对页面 `.lua` | `CRuntimePage::setLuaContent` 用 `legacyLuaScriptBytes` 将可往返的有效 UTF-8 转为 GBK；旧非 UTF-8 字节保留。`executeRawScript` 随后原样执行。 |
| 页面生命周期 Base64 | 解码后经 `setLifecycleConfig` 的同一转换；`executeChunk` 不重复转换。 |
| 注册的 `commonFunctions` | `loadCommonFunction` 使用 `legacyLuaBytes` 编成旧接口字节再加载。 |
| 安装目录 `ini/hmi_common.lua`、`ui:runString` | 按提供的字节直接执行，不能只凭文件名或“Lua字符串”假定是 GBK。`ui:use` 则复用页面模型已装载的字节。 |

因此，中文值必须同时考虑**来源和目的接口**。页面/生命周期中的普通中文常量通常已是 GBK；SQLite TEXT 和 HTTP JSON/文本接口要求 UTF-8 时，对已确认 GBK 的值使用 `cutil:a2u(value)`。已知 UTF-8 查询结果、原始 UTF-8/二进制输入不再次 `a2u`。不要把所有 Lua 字面量都当成直接 UTF-8，也不要给所有字符串统一加转换。

已核对的 `CTNLuaSQLiteUtil.updateFast` 转入 `CSQLiteUtil::updateFast` 后，将 `CParamString.get(i)` 的字节直接交给 `sqlite3_bind_text`；TEXT 列读取使用 `sqlite3_column_text`。这条路径没有自动修正参数编码，写入前应提供 UTF-8，读取文本是 UTF-8；其它 wrapper/远程数据库不能仅凭“SQLite”名称套用此结论。SQL、表名、字段名尽量用 ASCII，中文值使用参数，不直接拼 SQL。只在已确认需要 GBK 的旧显示边界对文本列做 `u2a`，显示副本不再写回存储。`ui:set` 已有 UTF-8/旧文本兼容，普通显示不全局添加 `u2a`；数值、标识、原始字节不做盲目转换。

源码依据：runtime 的 `document/runtime_page.cpp`、`database/project_db.cpp`、`runtime/runtime_page_host.cpp`、`runtime/runtime_lua_engine.cpp`、`runtime/runtime_lua_util.cpp`；已核对的 SQLite 边界见 baselib 的 `src/eutils_system_util.cpp`。直接执行 UTF-8 chunk 的测试不能替代经过页面装载边界的编码验收。

验证时用严格 UTF-8 的独立 SQLite 读取核对真实中文及条件查询，再正常重开查同一记录。
若旧业务表已有 GBK 行，不能把它当合法 UTF-8 再盲目 `u2a`；保留原库证据并明确迁移方案，或在获准的全新隔离工作库验证；
不能在同表静默混入两种编码，不能重置系统/配方表来消除错误。

只改本任务拥有的业务表（可采用 `case_` 前缀），不改系统/配方表，不重置整库。
与本地服务共用连接的短事务须在一次回调内完成并检查每次结果；失败保留原错误并回滚，
不跨页面、定时等待或用户交互保持事务。创建、更新和查询均须实际执行核对；持久化还须正常停止后
恢复同一工作库再查记录。DSH fresh 会产生新的工作库，不承诺自动复制前次业务记录；恢复范围见
[DSH 工作库收据](../project/dsh-runtime.md)。源码/API 核对不是案例落库验收。

## Lua pattern 不是正则表达式

`string.match/gsub/find`用Lua pattern；不要复制正则的`{6,9}`、`\d`或`|`来做表单校验。
例如“6–9位数字标识”应检查完整数字串和长度，保留文本而非擅自数值化：

```lua
local function valid_numeric_id(s)
  return type(s) == "string" and #s >= 6 and #s <= 9
      and s:match("^[0-9]+$") ~= nil
end
```

`#s`是字节长度，此处只接受ASCII数字所以适用；不要推广为中文字符计数。
`s:match("^[0-9]{6,9}$")`语法合法但不会匹配六到九位数字，因此离线语法检查不能检出这个业务错误。
合法字符串已输入却被拒时先核对校验函数，不无依据放宽getter类型、截断输入或扫描整个基础库。

## 新事件的生成流程

1. 从实际页面定位用户说的文字、控件类型和相对位置，解析真实稳定ID。仅在不确定时询问用户，不把“请给控件编号”作为默认前提。
2. 先复用实际控件配置、绑定和原生actions；只有仍需自定义业务逻辑时才增量写具名Lua函数，保留已有入口。新普通按钮确需自动Lua入口时为`onClick<widgetId>`；其它方式按[事件契约](lua-events.md)登记，不能再给已经执行该业务的原生事件加一遍回调。
3. 保留已有 V2/绑定/权限。新增函数前检查同一事件是否已有动作，避免一次点击执行两遍；更不能因上一步失败而让另一入口继续危险写入。
4. 区分正常值、空字符串、`nil`、传输失败、HTTP失败、业务失败。失败时不继续后续写入，不把只读检查描述成工程已修改。
5. 有 I/O 的操作从事件进入，不在页面脚本顶层自动联网、写 PLC 或更新业务库。长任务用 `ui:run`，稳定任务代码防重入；每个任务拥有自己的 HTTP 客户端。
6. 保存前后核对实际 `.tui/.lua`、控件ID、动作、设备/点位引用；语法通过不等于控件已挂接、网络已成功或现场设备已验收。

## 核心例子入口

| 场景 | 标准起点 |
|---|---|
| 点击、表单校验、显式值变化事件 | `assets/examples/lua-standard/control-events.lua` |
| 页面 init/end/timer | `catalogs/lua/examples_v2/page_events.lua`，并按交互文档配置真实 lifecycle |
| PLC 地址与点位 | `assets/examples/lua-standard/point-read.lua`；目录中 `plc_address/plc_variable` 区分两种接口 |
| 远程参数化查询、空数据 | `catalogs/lua/examples_v2/remote_query.lua` 与 `grid_edit_save.lua` |
| SQLite事务与持久化 | `catalogs/lua/examples_v2/sqlite.lua`；该例是内存演示，持久化必须用实际工程数据库并做重开验证 |
| 图表/表格/树 | `catalogs/lua/examples_v2/chart.lua`、`grid_crud.lua`、`tree_list.lua` |
| 后台网络与错误恢复 | `assets/examples/lua-standard/background-http.lua`，以及 [HTTP契约](lua-http-client.md) |
| 公共函数复用 | `catalogs/lua/examples_v2/common_module.lua`，先登记 `.tnp.commonFunctions`，不是创建任意孤立文件 |

这些脚本有明确控件和设置前置条件，不是整页替换模板。只合并需要的函数；不要顺带重命名现有控件。运行器源码的注册是能力依据，包内标准例子是生成依据，实际工程验证是验收依据。

AI提交Lua字符串时使用真实UTF-8文字；JSON的 `\u6570` 不是Lua 5.1中文转义，会显示错误文字。工具拒绝 `lua_json_unicode_escape` 时修正原字符串，不关闭校验。显式双反斜杠的文本和长字符串保持字面含义。为兼容旧运行端，转换表格文本为数字时可先 `local raw=grid:getValue(row,"code")` 再 `local n=tonumber(raw)`，不要依赖旧绑定的额外返回值。
