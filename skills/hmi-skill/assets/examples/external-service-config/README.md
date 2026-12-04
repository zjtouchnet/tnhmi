# 外部服务配置与本地 Lua 流程示例

![设计器静态预览](preview.png)

这是一个原生 TN HMI 源工程，展示连接设置、交互动作、数据上报、控件动画和 Lua 工作流如何共同保存，同时保持工程离线。它只使用内置 Local HMI 设备 `0` 和文档地址 `LW0`。

## 示例内容

| 主题 | 工程配置 | 验证边界 |
|---|---|---|
| 控件动画 | `local_state_badge.props.animations.blink` 读取 `0/LW/0`；`simulation.json` 为该本地地址声明静态值 `1`。 | 设计器预览是静态图，不证明动画正在运行或 PLC 正在供值。 |
| HTTP 动作 | `http_config_button` 保存原生 `remote.http.call` GET 动作。 | 控件与事件都禁用；`external_http_enabled` 为 `0`；`http://192.0.2.10` 是文档保留地址，凭据为空。 |
| 远端数据库 | `database_query_button` 保存只读 `remote.database.query`，SQL 为 `select 1 as demo_value`。 | 控件与事件都禁用；`remote_db_enabled` 为 `0`；`192.0.2.10` 是文档保留地址，API key 为空。查询不引用客户表或字段。 |
| MQTT 与数据上报 | `.tnp.settings.site` 保存已关闭的 MQTT、HTTP、RabbitMQ、Redis 和 TCE 上报配置。MQTT 字段映射是 JSON 编码的字符串。 | 上报开关均为关闭，主机均使用文档保留地址 `192.0.2.10`，没有凭据，也没有配置要发布的采集点。 |
| 公共 Lua API 与表格 | `home.lua` 调用 `cutil:trim`，页面自定义的 `tn_demo_label` 宏返回 `CIntent`，并用 `CSelectHelp` 填充 Grid。 | Lua 只读本地 HMI。表格行是演示数据；脚本不调用网络或数据库 API。 |

设置和动作对象表示已保存的配置，不会自动发起请求。HTTP 与远端数据库开关为关闭状态时，运行器会在连接前返回；两个动作事件也处于禁用状态。`192.0.2.10` 是文档专用地址，可避免编译后的工程保留设计器默认的 loopback 地址。示例没有服务凭据、生产端点、SQL 写入或 PLC 写入。`tn_stable_write` 会写入并回读设备地址，因此本例不调用它。

## 文件

- `project.tnp`：工程标识和关闭状态的站点服务配置。
- `device/local_hmi.json`：唯一设备，内置 Local HMI `0`，点位 `LW0` 只读。
- `simulation.json`：文档地址 `LW0` 的固定本地仿真配置。
- `pages/home.tui`：本地动画标记、Lua 工作流控件，以及两个明显标记为禁用的外部动作。
- `pages/home.lua`：仅本地执行的脚本流程。
- `tests/check_lua.py`：沿用现有脚本工作流示例的 Lua 语法和模拟宿主分支检查。
- `tests/verify_config.py`：标准库断言，检查服务开关、禁用动作、动画和本地设备边界。
- `preview.png`：一次设计器静态导出。
- `verification-summary.json`：记录实际执行的检查及其证据边界。

## 检查源工程

从技能包根目录运行：

```text
python scripts/hmi.py check assets/examples/external-service-config/project.tnp
python assets/examples/external-service-config/tests/verify_config.py
python assets/examples/external-service-config/tests/check_lua.py
python scripts/hmi.py preview <home.tui 的绝对路径> --output <新的 build 输出目录>
```

`check_lua.py` 在已安装 Lua 5.1 引擎（`lupa.lua51`）可用时运行，不会安装依赖。预览命令只调用文档规定的无主窗口导图分支，不执行页面 Lua 或禁用的外部动作。

随包验证摘要还记录了设计器 1.64 的隔离重载、编译和静态渲染，以及配对运行器的无界面 Lua smoke。运行器执行了页面生命周期和两个文本宏按钮，并渲染出两行表格数据。编译后的工程保留动画配置和禁用的 HTTP/数据库动作定义。该验证没有采样变化中的本地值或动画帧，没有调用外部动作、连接上报服务或访问 PLC。

## 改为实际项目时

启用服务前，从用户或项目资料取得真实主机、端口、凭据、上报点位策略和接收端格式。启用 HTTP 或数据库事件前，确认端点与表结构、参数映射、错误处理、权限和目标控件。仿真、服务配置、运行器执行和真实 PLC/服务验收是不同证据。
