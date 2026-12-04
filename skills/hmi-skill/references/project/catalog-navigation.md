# 分层字段目录：怎样查到完整配置

不要一次性读取整个技能包。先按功能进入文档，再读取该功能的结构化目录项；遇到动态字段或保存规则冲突，再查随包源码文本。

| 层级 | 内容 | 入口 |
|---|---|---|
| L0 | 工作规则、生成/编辑/检查流程 | [SKILL.md](../../SKILL.md) |
| L1 | 页面、设备、逻辑、工程、验证专题 | 各 references 分类的 index/专题文件 |
| L2 | 真实默认值、字段类型、枚举、驱动型号/地址段、函数签名 | 下表中的 catalogs 索引 |
| L3 | 属性面板额外字段、动态键、实际序列化与运行器读取 | [字段证据索引](../../catalogs/field-evidence/index.json)、[源码快照索引](../../catalogs/source-contracts/index.json) |

普通生成任务按 [机器任务索引](../../catalogs/task-index.json) 选择必读专题。设计器连接模式优先使用本轮已发布的 MCP 精确查询；外部文件模式可用 `scripts/catalog.py`、`scripts/lua_api.py` 等包内 CLI，只读取实际请求的类型/字段/方法。两种模式都不扫描整个技能包；静态查询不要求启动设计器、联网或安装依赖，实际图库查询另需已有数据库和原生查询工具。

## 按问题选择目录

| 问题 | 应读目录 | 注意 |
|---|---|---|
| 怎样选真实图库和状态？ | [批量查询/按需预览](../pages/picture-search-fast-path.md)；文件模式使用[原生查询工具](../pages/picture-search-file-mode.md) | C++工具查询实际数据库，一次返回完整preset/状态组；不附带图库PNG，不扫描整库 |
| 属性意味着什么、有哪些关联？ | [属性语义](../pages/property-semantics.md) | 先读语义再查默认值；不能以同名字段推断相同单位/行为 |
| 某控件语义说明完整到什么程度？ | [机器语义覆盖](../../catalogs/controls/semantic-coverage.json) | generic-only/topic-routed 不是完整语义；implementation-limited 不得按名称猜能力 |
| 如何模仿一个完整工程？ | [学习示例](../examples/index.md) | 看需求→文件→字段→验证边界，不只抄截图 |
| 支持哪些控件和图表命令？ | [类型/命令全集](../../catalogs/widget-types.json) | widgetType 与 BCG commandKey 不等价；重叠项不能重复计数 |
| 某控件真实初始属性？ | [真实默认索引](../../catalogs/controls/authoritative-index.json) → authoritative/单文件 | 当前源函数执行导出，不是从旧文档猜测 |
| 某个控件字段的精确路径/默认类型？ | `python scripts/catalog.py controls show <type> --property <field>` | 返回 pathComponents；带点组件仍是一个字面键 |
| 默认字段的类型和精确路径？ | 同索引 → fields/单文件 | pathComponents 是路径数组；其中 `chart.title` 等仍是一个完整键，禁止拆点 |
| 某数组元素怎么配置、某参数有哪些额外限制？ | [全部属性面板路由](../pages/configurable-surface.md) → field-evidence/单文件和完整 source-contracts | 默认数组为空不说明不支持元素；源码搜索命中只是候选证据，不是 JSON Schema allowlist |
| 工程设置默认值/所有可选项？ | [设置分组目录](../../catalogs/settings/index.json)、[最终设置全集](../../catalogs/site-settings.json) | 已应用真实源码最终过滤；时区列表由维护机 Qt 提供，目标平台可能不同 |
| 驱动型号、接口、参数、地址段和类型？ | [驱动索引](../../catalogs/devices/index.json) → 对应 meta.txt | 原始统一 meta 保留所有嵌套模型信息；缓存是能力快照，不是现场设备身份依据 |
| 需要多个动作的完整定义、参数类型和上下文规则？ | `python scripts/catalog.py actions show-many recipe.manage variable.write records.export_csv control.update --output <技能目录外的新JSON文件>` | 只返回精确请求的动作、被引用的类型合同及 `actionKeyRules`；不读工程、不扫描 Lua API。变体值和动态目标仍按合同中的上下文要求核对 |
| 公共函数参数、返回值？ | [公共函数目录](../../catalogs/config/common_functions.json)、[函数说明](../logic/functions.md) | 函数输入和输出映射依真实方法签名 |
| Lua 宿主 API 完整签名？ | [Lua API 分命名空间索引](../../catalogs/lua-api/index.json) | 公开签名不等于所有平台/对象实例可调用，先读 [Lua 宿主边界](../logic/lua-host-api.md) |
| 旧参考 schema？ | catalogs/controls/controls、catalogs/project-schemas | 辅助资料；不能覆盖更新的源契约和真实默认目录 |

field-evidence 保留 literalCandidates、dynamicKeyExpressions、源行号和上下文，覆盖保存/读取/初始化附近信息。它有意不把正则检索结果伪装成确定的字段定义：遇到同名键，要确认所属对象和函数；遇到动态键，按完整源码中的生成逻辑配置。完整快照就在包内，不要求获得产品代码仓库。

## 编辑时的完整性要求

新增功能时同时处理该功能的配置、被引用对象、资源、脚本和权限。更改地址要同步成员/历史/报警/函数参数等使用方，更改控件 ID 要同步绑定与事件。保存未知字段；不能以简版目录“没有列出”为由删掉用户配置。最终交付真实文件，不只交说明或规格书。
