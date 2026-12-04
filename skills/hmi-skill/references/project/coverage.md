# 功能覆盖与验收范围

这份清单按设计器当前的配置/保存表面分层组织。字段值与结构的最终依据是随包源码和当前原生默认快照，不是过去的示例或模型记忆。这里的“覆盖”表示有生成/编辑依据与检索入口，不表示所有字段组合已运行测试。

| 功能域 | 配置内容 | 详细入口 |
|---|---|---|
| 工程 | 清单、版本、目录、首页、变量、增量保存、源交付 | [manifest](manifest.md)、[variables](variables.md)、[editing](editing.md)、[delivery](delivery.md) |
| 页面 | ID、页面属性、布局、组合、翻译、生命周期、Lua | [页面目录](../pages/index.md) |
| 控件 | 共通配置、各专属属性页、BCG图表/仪表、表格/模板、图片/管道 | [完整配置路由](../pages/configurable-surface.md)、[真实默认目录](../../catalogs/controls/authoritative-index.json) |
| 动态和交互 | 动画、权限、读写绑定、动作、触发事件、函数调用 | [动画](../pages/animations.md)、[交互](../logic/interactions.md)、[动作](../logic/actions.md)、[函数](../logic/functions.md) |
| 设计资产 | 图片库、状态图片组、组件模板、自定义资源 | [资产目录](../pages/resource-libraries.md) |
| 设备采集 | 驱动、厂商/型号、接口、参数、地址段、bit/byte/word、点位、成员、批量/仿真 | [设备目录](../devices/index.md)、[CSV复用](../devices/import-export.md) |
| 业务数据 | 报警、历史、配方、PID、定时、操作记录、用户/角色/权限 | [业务目录](../logic/index.md) |
| 工程设置 | 系统/HMI、外部接口、上报、管理、授权，Modbus服务映射 | [设置分类](../logic/settings-index.md)、[最终字段与枚举](../../catalogs/site-settings.json) |
| 外部业务调用 | HTTP、远端数据库、图形化查询/修改、MQTT格式、公共函数与宏 | [外部接口](../logic/external-services.md)、[函数](../logic/functions.md) |
| 脚本能力 | 页面/工程脚本、宿主API签名及调用限制 | [Lua](../logic/lua-host-api.md)、[分命名空间目录](../../catalogs/lua-api/index.json) |
| 验证 | 无程序基础检查、设计器原生命令、渲染、XDP编译和证据 | [离线检查](../verification/offline.md)、[原生验证](../verification/designer-cli.md) |

## 本版可核对的目录规模

- 当前authoritative-index有103个类型/变体入口、75个规范widgetType及4408条默认字段路径。变体共享widgetType但不能丢掉其专属默认；对象/数组容器路径不是独立可调用功能。升级后按实际目录重新计数，旧74/102是历史快照。
- 当前 `catalogs/site-settings.json.fields` 为104个最终工程设置（按唯一 `setName` 计数）；分类索引保留默认、编辑类型、枚举、范围及分组。旧版103项是历史快照，不是当前生成/修改的数量上限；升级后以随包实际目录为准，不把目录数量当作已运行通过数量。
- 138 份驱动统一 meta 原文，保留驱动内全部模型/接口/参数/地址段信息；不是 138 台已发现的设备。
- 当前lua-api/index有2415条发布目录项，包含类型、变量、标准库和方法，不等于2415个可调用宿主函数。按entry的origin/kind/signature区分统计，不能用旧版2365计为当前上限或通过数量。
- 公共函数签名、默认属性配置、项目 schema，及全部 workspace/document/interaction/editor/common/resource 源配置表面的检索证据与快照。

## 已执行的验收与未验证项

维护脚本 `verify_package.py` 将技能复制到独立临时目录，以隔离 Python 进程创建/修改/检查工程，验证 Lua 与未知字段保留、拒绝覆盖、错误输入、链接和 JSON 示例。它没有启动 TN 或联网的入口。

`generate_control_fixture.py` 对新生成任务排除 pipeh/pipev。2026-10-02 的旧目录生成100个类型/命令样本、17页、200个控件（含标题）。2026-10-03 按当前源码重新导出默认目录后，新增 video/inference，生成102个类型/命令样本、17页、204个控件；该测试工程通过1.64设计器的源验证、clean-room恢复、加载、布局、17页渲染与XDP编译（该二进制SHA256：ebdd2c803beab24f1cda83677a8aecd26441438ce598df379f542a643833fe9a）。渲染图片作了部分抽查；默认CAD/PDF/未选图片及媒体控件是占位状态，不视为真实文件内容显示、视频播放或模型推理成功。

测试为避免 I/O，解除了默认读写绑定、禁用交互/自动动作、清空 Web 地址，逐项调整在 fixture 报告记录。以上不证明全部属性组合、真实 Lua/交互执行、外部 HTTP/数据库服务、资源跨平台解析或实际 PLC/硬件可用。原生报告 `headlessRuntime` 的 required=false 表示未要求执行，即使 passed=true，也不能称运行器实际验收通过。

验证按修改范围执行并复用未变输入的通过证据。仅技能/文档维护检查结构、路由和包一致性，不强制重新创建工程、运行模型或构建程序；实际原生验收才记录相应二进制SHA256。源码版本号与安装程序版本相同不保证来自同一工作副本，基础检查或图片有内容不代表完整业务端到端通过。
