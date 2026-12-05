# Redis、实时数据、工艺历史与中心查询

**站点**和**工位**在采集业务中指同一个对象。旧脚本的 `site`、`site_id` 或 `siteId` 通常表示采集站点号 `dc_loc_id`。例如旧工单查询按 `plan_wo.site_id = dc_loc.dc_loc_id` 关联。HMI 工程站点号取 `.tnp.settings.site.dc_loc_id`，调用中心和构造 Redis 键时传实际站点号。

工程点位 ID、中心 `var_id` 和设备 `eqpt_id` 分别从各自的配置或服务取得。控件文案按现场习惯用「站点」或「工位」，SQL 和脚本沿用实际表字段和接口参数名。若同一个流程涉及设备下工位 `station_id`，先核对它与采集站点号的映射。

| 需求 | 取数入口 |
| --- | --- |
| 当前工程实时点值 | 原生点位绑定，或 `ui:readByID(pointId)` |
| 直接读取 Redis 缓存 | `CTNRedisClient` 的 `get`、`hget`、`hgetall` |
| 中心实时点值或设备状态 | 全局 `db:execCmd` 调用已部署的中心脚本 |
| 中心工艺测量历史 | 中心 `tsdb_query_tech` 的 `query_his_data` |
| 当前 HMI 自己采样保存的历史 | [原生采集历史](history.md)和 `system.history.collected_data` |
| MES 工单、报工、批次履历 | 工程已启用 TouchNet（ICE）并配置实际中心地址和端口时，按[中心 MES 接入规则](database-actions.md)查表和访问业务数据 |
| HMI 本地用户、登录与权限 | [运行端本地 SQLite 与原生认证](security.md) |

## 当前工程的实时数据

持续刷新优先用[设备点位绑定](../devices/device-point-binding-workflow.md)。按钮或业务步骤临时读一次时，先从 `hmi_project_data_query` 或保存回执取实际点位 ID，再调用 `ui:readByID(pointId)`。该方法返回字符串。空串时读 `ui:luaError()` 并按点位类型处理，无效读数保留缺测状态。数值点用 `tonumber` 校验，`"0"` 是有效值。

## Redis 读取

端点、鉴权和键结构由实际数据源提供。字符串键用 `get(key, output)`，单个哈希字段用 `hget(key, field, output)`，输出都是 `CTNString`。已确认规模较小且确需整张哈希时，用 `hgetall(key, help)`，按 `key/value` 列读取 `CSelectHelp`。先判布尔结果，再读取输出。

```lua
local function readRedisField(host, port, password, hash, field)
    local redis = CTNRedisClient()
    redis:setServer(host, port, password)
    if not redis:login() then
        return nil, "Redis 连接或鉴权失败"
    end

    local output = CTNString()
    local ok = redis:hget(hash, field, output)
    redis:logout()
    if not ok then
        return nil, "Redis 字段缺失或读取失败"
    end
    return output:get()
end
```

当前 HMI 的 Redis 采集上报使用哈希 `dc.tn.<dc_loc_id>`，字段为点位 ID，值按 `value,var_id,var_name,is_warn,pick_time,eqpt_id` 传输，该上报实现的 `pick_time` 为毫秒时间戳。其他采集端按各自的编码和时间单位解析。旧中心设备状态 `eqpt_state.tn` 是独立的哈希，字段是设备 ID，值依次为状态、开始时间和更新时间。只读查询所需字段，按实际采样时间标记值是否过期。

## 中心服务和实时数据

当前运行器提供全局 `db`（`LuaICE`）。页面脚本启动前，运行器从 `.tnp.settings.site` 的 `remote_db_enabled`、`remote_db_server`、`remote_db_port` 配置连接。中心脚本须已部署，站点、端口、权限及业务入口以该部署为准。中心脚本发起查询使用 `db:execCmd`，ICE 接入及上报开关见[网络与部署](network-and-deployment.md)和[采集上报](reporting.md)。界面要显示中心状态时，用 `hmi_capability_query` 读取 `system.center_service.state`、`system.center_service.endpoint`、`system.center_service.last_success_time`、`system.center_service.last_error_text` 这些系统变量的绑定契约。

旧 `tnsys:serv_call` 的实质是组装 `CIntent`，设置 `cmd`，调用 `db:execCmd("script", 脚本名, 请求, 响应)`。页面可直接复用当前运行器的 `db`。以下辅助函数适用于响应约定为 `code = "1"` 的两个旧脚本。

```lua
local function centerQuery(scriptName, command, fields)
    local request = CIntent()
    request:set("cmd", command)
    for name, value in pairs(fields) do
        request:set(name, tostring(value))
    end

    local response = CIntent()
    local status = db:execCmd("script", scriptName, request:toString(), response)
    if status < 0 then
        return nil, "中心调用失败 " .. tostring(status)
    end

    local message = response:get("error")
    if response:get("code") ~= "1" or message ~= "" then
        return nil, message ~= "" and message or "中心查询失败"
    end
    return response
end
```

按站点和实际变量查实时值时，调用 `centerQuery("dc_data_redis", "get_by_dc_loc_id_redis", {dc_loc_id = siteId, var_ids = selectedVarIds})`。`selectedVarIds` 是逗号分隔的中心变量 ID，按部署补充所需的 `ent_id`。用 `response:getHelp("help", rows)` 取回表格，按 `var_id` 关联点位，读 `value` 和 `pick_time`。旧 `dc_get_by_dc_loc_id_redis` 也有 `db:commandStr` 入口，其输出为 `CTNString`，根据部署用 `CSelectHelp:fromString` 解码。调用前确认服务端注册的是脚本入口还是命令入口。

中心设备监控还有 `tsdb_query_tech` 的 `dc_get_redis`，接收逗号分隔的 `eqpt_ids`，返回 `help`。同脚本的 `query_redis_eqpt_state` 返回 `helpEqptState`，适用于设备状态而非采样量。该入口有服务端客户端版本校验，部署确认后再接入。

## 中心历史工艺数据

`tsdb_query_tech` 的 `query_his_data` 接收 `var_id`、`date_from`、`date_to`、`ent_id`、`limit`、`offset`。以下调用沿用上面的 `centerQuery`。先校验变量与企业映射、时间格式和范围，分页由中心执行，跨日结果在接入时核对。旧入口的上界是包含的，相邻查询窗口在边界可能重复。

```lua
local response, err = centerQuery("tsdb_query_tech", "query_his_data", {
    var_id = varId,
    date_from = fromTime,
    date_to = toTime,
    ent_id = enterpriseId,
    limit = 500,
    offset = pageOffset
})
if not response then
    return nil, err
end

local rows = CSelectHelp()
response:getHelp("help", rows)
return rows
```

按 `var_id`、`pick_time`、`value` 读取结果，空结果单独显示。该历史入口无记录时可能只返回成功状态和空错误，省略 `help`。给趋势图时按采样时间排序并校验数值，保留真实缺测。旧 `tech_data_query_v2.lua` 还使用 `plugin.dc_server.query_tech` 命令直查 `dc_data`，新页面优先使用提供变量和时间参数的业务脚本入口。

Redis 和中心调用属于网络 I/O。用有超时的任务执行查询，重复刷新可用同一任务编号和 `ui:isThreadRunning` 去重，再在 GUI 回调中更新控件。切换站点或关闭页面后丢弃旧查询结果。分别验证成功、空结果、超时和数据陈旧时的表现。[Lua 线程与页面寿命](lua-threading.md)

参考旧脚本 `ui_comm_v2/_comm/dialog_init.lua::CTNLuaLibSys:serv_call`、`ui_comm_v2/dc_new/report/tech_cent_dc_monitor.lua::load_one`、`tech_cent_dc_monitor_redis.lua::get_redis_real_tech`、`tech_data_query_v2.lua::query_tech_by_tsdb`、`server_lua_v2/busi/fogthing/dc_fogthing/dc_data_redis.lua`、`server_lua_v2/busi/tsdb/tsdb_query_tech.lua`。当前运行器依据 `runtime_lua_engine.cpp::configureGlobalRemoteDatabaseEndpoint`、`runtime_lua_util.cpp::CUILuaUtil::readByID`、`collected_data_report_service.cpp` 和 `binding_service.cpp`。
