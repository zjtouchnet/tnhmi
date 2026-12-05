# 应用逻辑路由

这些文件用于在没有设计器/MCP/源码仓库时直接编写 `.tnp/.tui/.lua`。只有用到某项功能时才加载相应文档和链接目录。

| 任务 | 阅读 |
|---|---|
| 控件事件与执行顺序 | [交互触发器](interactions.md)、[动作](actions.md) |
| Lua 事件与函数连接 | [Lua 事件](lua-events.md) |
| Lua 入参、返回值、异常与业务失败 | [值与错误](lua-values-and-errors.md) |
| Lua 原生对象、GC、表格容器和选择 | [对象与表格](lua-objects-and-tables.md) |
| Lua 更新 SVG 图表与 SmartArt | [SVG 统一表格数据](svg-json-value.md) |
| GUI/后台任务、阻塞与取消 | [线程边界](lua-threading.md) |
| 可照着改的完整安全脚本工程 | [脚本练习](../../assets/examples/script-workflows/README.md) |
| 95 项公共函数输入/输出及公共宏 | [公共函数和宏](functions.md) |
| local/global 工程命名变量 | [工程变量](../project/variables.md) |
| Lua 宿主、容器、数据、文件网络接口 | [Lua API](lua-host-api.md) 再读对应 owner 目录 |
| 按函数查签名/语义/例子与验证来源 | [分层查询](lua-api-lookup.md) |
| 报警、通知、声音、事件日志/呈现 | [报警](alarms.md) |
| 点位历史采样/趋势数据 | [历史](history.md) |
| Redis、实时点值、工艺历史与中心服务查询 | [Lua 数据查询](data-query-workflows.md) |
| 配方字段、记录、传输和命令 | [配方](recipes.md) |
| PID | [PID](pid.md) |
| 用户/角色/页面和控件权限 | [权限](security.md) |
| 操作记录 | [操作记录](operation-records.md) |
| 工程设置全部类别/字段检索 | [设置分类索引](settings-index.md) |
| 设置格式、页面排序、Modbus 服务映射 | [工程设置](settings.md) |
| HMI/系统/语言/时间/屏保/读卡 | [系统和 HMI](system-and-hmi.md) |
| 全局/页面定时器 | [定时器](timers.md) |
| HTTP 主动调用/连接参数 | [外部服务](external-services.md) |
| SQL 和可视化数据库操作 | [数据库动作](database-actions.md) |
| MQTT/HTTP/RabbitMQ/Redis/TCE 上报和存储 | [采集上报](reporting.md) |
| MQTT 载荷映射 | [MQTT 格式](mqtt-format.md) |
| 网络/文件服务/物理设备配置边界 | [网络与部署](network-and-deployment.md) |

包内 catalogs 的 JSON 与 source-contracts 是本版本准确字段证据，文档中的仓库相对源码路径用于维护溯源，不要求技能使用者拥有仓库。例子中的 PLC1、页面和控件 ID 都应替换成目标工程实际身份；功能是完整源配置和引用关系，不能只画一个外观按钮当作完成业务。
