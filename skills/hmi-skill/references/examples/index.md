# 按控件查页面用法

新建工程先自行规划布局与走管。用 `example_brief.py 目录名 页名 --id 控件ID --pattern` 取用法，避免拷贝范例坐标和连接关系。先按[控件名称、用途和控件 ID](../pages/control-uses.md)找目标。目录中的“字段”表示需要按当前资源配置，不能当成可运行的页面。

默认在用户当前工程内工作。把页面需求拆成控件，逐项查[适用条件](../pages/visual-selection.md)和[页面与控件 ID](../../assets/examples/control-pages/README.md)。可以组合不同页的用法，保留目标工程已有样式、点位和手工修改。只取所需属性、绑定和必要函数，不导入示例工程、点表、测试按钮和初始化写入。

例如给现有机台页加产量对比和报警记录。查 `python scripts/catalog.py controls search "机台产量对比"`，按返回的 exampleRef 取 `python scripts/example_brief.py control-pages output --id grouped`。再单独查 `control-pages alarms --id alarmsList`。前者使用现有计划和实绩，后者核对该工程的事件源与确认权限。无需新建页面或工程。

| 需求 | 取用范围 | 入口 |
|---|---|---|
| 统计、设备联动、生产记录、质量 | 15 个独立页面，按控件 ID 查相应图形与脚本 | [单页控件目录](../../assets/examples/control-pages/README.md) |
| BCG 平面、三维饼图 | 一页两图，共用班次、总量和图例 | [分项用电](../../assets/examples/energy-share/README.md) |
| BCG 双曲线与 SVG 概览 | 三档采样窗口、供回水温度和图库摘要 | [深色](../../assets/examples/process-trends-dark/README.md) · [浅色](../../assets/examples/process-trends-light/README.md) |
| 分档开关 | 平面与实体两种外观，11 页独立档位选择、Local HMI 和 LCD 回读 | [svg-selector](../../assets/examples/svg-selector/README.md) |
| SVG 仪表盘 | 系统图库中的气路压力指针、负载弧线和转速环，各与文字 LCD 共用本地点位 | [svg-gauge-panel](../../assets/examples/svg-gauge-panel/README.md) |

## 仅在需要工程级配置时查阅

| 示例 | 学习内容 | 入口 |
|---|---|---|
| 界面操作台 | 深色视觉角色、标准只读开关与pipe、真实启动/停止/应用/重置Lua；外部免费模型生成和增量修改 | [ui-authoring-workbench](../../assets/examples/ui-authoring-workbench/README.md) |
| 本地压力监控 | 本地点位、压力仿真、LCD绑定、本地运行/停止动作、报警与历史字段关联 | [local-monitoring](../../assets/examples/local-monitoring/README.md) |
| 图库状态与液位 | 真实图库检索、同资源5种状态、连续液位20/55/85%、保持完整preset | [gallery-state-comparison](../../assets/examples/gallery-state-comparison/README.md) |
| 脚本工作流 | 本地读取/换算/格式化、控件更新、表格/树、公共函数及宏失败处理 | [script-workflows](../../assets/examples/script-workflows/README.md) |
| Modbus设备监控 | 厂家、驱动、型号、接口、端口/站号同步、地址基准、点位和页面读取闭环 | [modbus-device-monitoring](../../assets/examples/modbus-device-monitoring/README.md) |
| 泵站业务总览 | 本地启停、管网、图库、报警历史、individual配方、禁用PID/全局定时器、权限与禁用Modbus | [pump-station-business](../../assets/examples/pump-station-business/README.md) |
| 外部服务配置 | 禁用HTTP/数据库动作、MQTT等上报、文档保留地址、空凭据、本地动画和Lua/表格流程 | [external-service-config](../../assets/examples/external-service-config/README.md) |
| 静态管网 | 三通、三段直管、真实端点互反与接缝；无流动/PLC | [pipe-network-static](../../assets/examples/pipe-network-static/README.md) |
| 静态树与模板列表 | nodes/children层级；340×72模板、行字段匹配控件ID更新value；实际静态运行端图 | [tree-list-static](../../assets/examples/tree-list-static/README.md) |
| 增量修改案例 | 自然语言请求、基准工程、精确变更、保持项、待确认项和拒绝条件 | [transformation-cases](../../assets/examples/transformation-cases/README.md) |

另外，[控件测试生成器](../../scripts/maintainer/generate_control_fixture.py) 适合查看当前102个允许新建的类型/命令默认结构（禁用pipeh/pipev），不适合直接当完整业务教学工程：它禁用了交互和读写。属性小例子/正误对照见 [属性语义](../pages/property-semantics.md)；脚本函数使用细节见 [Lua说明](../logic/lua-host-api.md)。

## 仅在用户明确要求以完整示例新建工程时

1. 把含 project.tnp 的完整示例复制到新目录；不要覆盖技能包里的基准样例。
2. 写清实际需求：输入是什么、如何处理、哪个控件显示、什么条件触发动作/报警、是否持久记录。
3. 改清单标题、页面布局、控件ID和点位配置时同步所有引用。控件名不是采集点ID，状态编号不是业务名称。
4. 第一轮保留本地仿真和本地输出，确认逻辑关系；接真实PLC时才按驱动/型号/地址段替换。不能只替换IP并沿用错误地址语法。
5. 使用 `scripts/hmi.py check <project.tnp>`；可用设计器时执行原生verify，检查渲染和编译报告。只有实际执行的动作、脚本、采集、报警/历史记录可以报告运行验收通过。

## 例子的证明范围

示例README说明需求→字段→文件→预期行为→改造点和测试范围。语法检查或模拟宿主能验证部分脚本分支，但不能替代真实宿主调用；生成了 history 配置不等于已有历史数据；画面显示状态0不等于现场设备停机。要扩展功能，应按对应语义文档补完整依赖，避免把局部演示当通用系统模板。

## 给 AI 的改造练习

- **双压力通道**：复制本地监控例子，在不同LW地址增加第二个压力点/仿真/LCD，再决定是否加入同一历史组或单独报警。验收点是新增ID唯一、所有引用对应第二个点，不能只有画面上复制的第二个数值。
- **五态泵指示**：从图库例子保留一个泵控件，用已约定的0..4本地状态映射控制，不凭色彩编造工业含义。验收包括默认/未知状态回退和所有状态资源存在。
- **液位工程量换算**：把示例容器从0..100改成设备原始0..10000表示0..100%，必须明确换算或maximum量程，不能只改显示小数位。静态20/55/85%对照应保持视觉比例。
- **脚本失败处理**：修改脚本工作流，输入空字符串、0、非数字、正常值，确认0不是失败值，失败时保留/清空/提示的策略明确；异常与业务失败分开测试。
- **复用页面而非共享身份**：把一个监控组件复制到新页，重映射控件ID与事件引用；保留设备点位共享还是新建点位应是明确决定，不能无意共享写入地址。

这些是完整例子的扩展练习，不附带“全部答案都正确”的假设。AI应说明选用的字段和需要修改的引用，生成实际文件后执行相应检查。
