# 新页局部组合

## 从工艺意图到新页

文件模式查多台设备时直接用一条命令，例如 `python scripts/picture_lookup.py candidates 输送机 称重 码垛机 --limit 2`。同一轮列出所有主体及必要近义词，不要逐词启动查询程序或用 PowerShell 管道展开原始图库结果。先核对 title 的真实用途，搜索命中不保证适用。静态单图可用 shortFileName。标有 useFullPreset 的多态图和需绑定的 SVG 再查具体预设。缺图给出可确认的相近工序和差异，不用错误设备代替。以下契约完整时直接提交小规格，不需要阅读生成器实现。

**新建本地单页的最短路径**（仅文件模式）。只需以下契约和本节 design 参数，无需先读脚本源码或检索多个示例。

1. 在工程外写规格文件。空目录从技能的 assets/starter 取 project.tnp、device/local_hmi.json、simulation.json，新建空 pages 目录。按新工程修改项目 ID、名称、构建输出，homePageId 对齐页名。不要把已有页面放进待创建路径。已存在的工程不使用这条初始化路径。
2. 授权的本地演示可以复制 starter 的单个 LW 点，保持原生类型，同步修改唯一字符串 pointId、name、displayName、address、fields.var_name，地址不得重叠。设计绑定用 [设备ID,点ID]，Lua 用段名和实际地址，两者切勿混用。初始化前核实类型。其他协议和地址规则查设备文档。
3. 文件模式用 `python scripts/page_builder.py create --compose --page <工程>/pages/home.tui --spec <规格.json>`。顶层仅 page、design 和可选 lifecycleScripts。生命周期可填 {"init":"initPage()","userTimer":"tickPage()","close":"leavePage()"}，只填已实现项。无需手工编码。将模型编写的函数存入同名 home.lua，回调必须是全局函数，示例按钮 id 为 start 时写 `function onClickstart() ... end`。无需重复绑定动作。
4. 对已确认的标量本地 LW UINT16 点，读取形如 `tonumber(ui:read("0","LW","0","UINT16",1))`，写入形如 `ui:write("0","LW","0",tostring(v),"UINT16",1)`。字符串 "0" 和数字 0 在 Lua 条件中均为真，状态请显式比较。计秒任务可用 os.time() 做差，处理暂停和恢复，禁用忙等或按回调次数计时。界面由点值驱动，设备控制和业务算法由模型根据任务单独编写，勿编造 PLC 地址。
5. 立即执行 `python scripts/hmi.py check <工程> --new-design`。发现问题按结果局部处理。静态通过后再验证运行。

先分清主视图、工艺关系、测量值、状态反馈和操作。依据本工程重新组合，示例只用于核对控件契约。不要把示例页坐标或点号当成需求。已有人工作品时只改指定对象。缺点表时保留能确认的静态部分，列出待补项，不能把启停命令当运行反馈。

**离散产线首选 design.stages**。如果物料依序经过多道工序，不要把一条线拆成一排一台。每项用 [id,已核实的单张系统图库文件名,短工序名,设备名称或实际用途]，按工序依次排列 2 到 5 项，推荐 3 项，搭配 dock 为 top、metrics、monitor 和 actions。自动分配主图空间、加序号与方向，箭头只表达顺序。不要把每个零件拆成主工序，次要步骤写进对应的说明即可。选择图库图片必须以实际设备用途为准，不能用不同物料或不同生产原理的图冒充；缺精确图时可选择该工序中确实存在的上游或下游设备并按真实主体标注。stages 与 rows、levels 互斥。需要配管时使用 rows。创建回执中的 scriptContract 会给出回调名称和状态点，按此编写业务 Lua，无需反复阅读整个 .tui。反馈和告警分别是二值点，待机、停机都给反馈 0，运行给 1，故障点为 1 时优先显示故障。unknown 专用于缺失或无效数据，不得用其他值伪装待机。累计量按最长连续运行期和速率选型，不能对相关总量和分量分别取模。本地 LW 的 UINT32 标量长度仍为 1，物理占两个连续字。按 [长度规则](../devices/points-and-members.md) 核对跨度、Lua 类型及显示绑定，在计数跨越 65535 时验证。不要把产线规则写死在公共技能中。

**内置 DSH** 在 pages 作用域确认 `hmi_change_apply` 公布了 `autoLayout` 后，可在已经核对的空区域一次提交混合控件。行权重分配高度，行内权重分配宽度，默认均为 1，间隔 12 像素。单元最小 48×40。下例只演示结构，换成当前工程的页、素材和文案。

```json
{"operationId":"cell_view","changes":[],"autoLayout":{"pageId":"home","box":[20,80,880,440],"rows":[{"weight":5,"items":[{"ref":"a","shortFileName":"material_handling_belt_conveyora.png"},{"ref":"b","weight":2,"shortFileName":"machining_five_axis_machining_centera.png"}]},{"items":[{"ref":"aName","widgetType":"label","properties":{"text":"输送机","textAlign":"center"}},{"ref":"bName","weight":2,"widgetType":"label","properties":{"text":"加工中心","textAlign":"center"}}]}]}}
```

只新建，用 `changes:[]` 或一个同页 page.create。每项使用唯一 ref。仅单张已核对系统图填 shortFileName，其他原生控件传 widgetType、properties。成组数值用 metricGrid。多态素材、绑定、动作、精确配管分别按已有工具契约操作，接管要核对法兰和流向。autoLayout 不调用文件脚本，不提供自动配管。不支持的字段勿强送。

**可直接编辑文件的 AI** 创建空白二维页时，优先在 `page_builder.py create --compose` 的 spec 中传 page 和 design。没有要求人工定坐标时先按视图选择 rows、metrics 或二者组合。按实际宽高、数据密度选顶栏或侧栏。设备行互相独立，行内按端口方向排布。下例仅说明输入，实际点位必须先用 objects 核实，使用字符串 [deviceId,pointId]。生成结果是普通控件和 Lua，不保存额外页面格式。

```json
{"page":{"ui_code":"process","displayName":"工艺监控","pageWidth":1280,"pageHeight":800},"design":{"theme":"dark","section":"供液单元","rows":[{"nodes":[["feed","tank","储罐"],["drive","pump","输送泵"],["heat","exchanger","换热器"]],"links":[["feed.out","drive.in",["0","1001"]],["drive.out","heat.upper",["0","1001"]]],"outlet":["heat.lower","至下游",["0","1001"]]}],"levels":{"feed":["0","1002"]},"metrics":[["level","液位 / %",["0","1002"]]],"gauge":["dial","gauge_industrial_pointer.svg",["0","1003"],"出口压力"]}}
```

- `nodes` 每项为 [id,角色或已核对图库短文件名,短标题]。独立机械设备直接用图库短名，无管道时省略 links。多行 ID 全页唯一。已测量接口可用 tank.out、pump.in/out、exchanger.upper/lower、radiator.in/out、valve、filter、check 的 left/right。接口是图片位置，介质实际方向按工艺核实。闭路写出回程，单排的水平外送口可指定 outlet 和去向。links 按流向排列，第三项为可选的 0/1 反馈，缺失则静态。多支路、同侧口、自定义设备或空间不足改用显式 parts、routes 和 via，不虚构连接。
- theme 可用 light 或 dark，dock 可用 top 或 side。无设备时 metrics 自动铺满读数区。gauge 限 side，传 [id,单值SVG短名,数值点,图内标题]，只用已核对 value、tn-text、单位和量程的图。levels 的量程规则同下方。800×480 以下用显式布局。
- 可选 monitor 为 {"feedback":["0","1001"],"alarm":["0","1004"],"on":"运行中","off":"已停止","fault":"联锁，请检查","unknown":"等待反馈"}。警报优先，未知值不报告正常。显示不替代设备联锁和报警记录。
- actions 为最多四个 [id,短文案]。只生成按钮，绝不猜测命令或设备写地址。必须在配套 .lua 中实现每个 onClick加原样id，并验证授权、动作和反馈。需要自定义逻辑时顶层 lifecycleScripts 可传 init、userTimer、close 的 Lua 正文。自定义代码先于内部反馈执行，定时器间隔 500 ms。不要把计时次数当实际经过时间。
- 生成后检查 `hmi.py check <工程> --new-design`、实际截图和运行反馈，复测启动、异常、异常中再启动、恢复、停机。未验证的操作和端口单列。design 与显式 widgets、parts 等组合输入互斥，未选 design 时沿用下方规则。

## 显式组合和读数网格

先看本轮可用工具。内置 DSH 无文件执行能力时不要尝试运行脚本。若已授权创建控件且 pages 作用域公布了 `hmi_change_apply` 的 `metricGrid`，多个只读数值可在同一次调用里传入下列内容。示例只说明参数结构，坐标、标题和点位以当前页为准。

```json
{"operationId":"readings_a","changes":[],"metricGrid":{"pageId":"home","box":[32,120,620,130],"columns":2,"theme":"dark","items":[{"ref":"inlet","title":"进口 kPa","binding":{"deviceId":"0","segment":"LW","address":"20","type":"UINT16","length":1}},{"ref":"outlet","title":"出口 kPa","binding":{"deviceId":"0","segment":"LW","address":"22","type":"UINT16","length":1}}]}}
```

- 在已确认的空白区域新增。新页同批在 `changes` 中放有 changeId 的 page.create。直接复用已保存的 readBinding，每项占 3 条变更，含其他变更总计不超过 200。ref 全批唯一，不与自动后缀 `_panel`、`_caption` 或其他临时引用重名。避免与 repeat、layoutPlanId 同批。只使用数值型原始标量，状态用指示灯。先检查保存回执和真实 CID，后续修改继续使用原控件。
- 工具未提供该参数时照常用 widget.add 和 properties.readDevice。图片与管线在设计器使用 picturePlacements、原生 pipe 和保存后的真实 CID。以下 parts、levels、routes、metrics 只供文件工具使用。

已有工程优先使用原编辑方式保留实例覆盖、绑定和脚本。只在**新建**页使用 `python -B scripts/page_builder.py create --compose --page <工程>/pages/<页名>.tui --spec <临时输入.json>`。临时输入放工程外。输出仍是原生控件、页面生命周期和配套 Lua。缺少的点位先留作待确认项，禁止用命令位假装反馈或补造地址。

先按需求决定工艺、视觉主次和阅读方向。查实际点位与图库后，只生成下面需要的字段。Qwen、DeepSeek 和其他模型使用同一份输入。先落盘可用的小段，在本地组装。只返回 JSON，不带围栏和过程说明。根据本轮可用输出长度决定分段，模型上下文长不代表单次输出足够。失败只修改对应的字段，成功后读取已保存页，禁止重放 create。

- `page` 必填，明确 `ui_code`、`displayName`、`pageWidth`、`pageHeight` 和 `backgroundColor`（#RRGGBB）。可混用常规 `widgets`。下面的参数是生成输入，不存入 .tui。
- `parts` 是设备数组。单项形如 `{"id":"P2","image":"hx_pump_flanged.png","bounds":[x,y,w,h],"label":"P-02 循环泵"}`。框底部自动留 36 px 放位号，图片等比居中。首件上方留出 68 px 且没有顶部控件时自动显示页名。不要再画一份标题、设备图或标签。
- `metrics` 是读数区数组。单项形如 `{"box":[x,y,w,h],"columns":2,"theme":"dark","items":[["dp","压差 kPa",["设备ID","点位ID"]],["t","温度 ℃",["设备ID","点位ID"]]]}`。浅色用 `light`。每格至少 135×72，格间距 12。采用文本 LCD。仅使用可直读的标量和原单位，转换、枚举、故障显示或写入用常规控件。点位身份取自当前保存的工程，不是寄存器地址。
- `levels` 是视窗液位，如 `{"T2":["设备ID","点位ID"]}`。简写表示已确认的 0–100%。其他量程用 `{"T2":{"point":["设备ID","点位ID"],"minimum":25,"maximum":760}}`，填实际递增整数上下限，不自动换算单位。限有 sightRect 的容器。按真实视窗叠加可编辑的 pro_v。其他容器先查动态 SVG 的元数据。
- `routes` 是管路数组。单项形如 `{"id":"return","from":["T2",0],"to":["P2",1],"feedback":["设备ID","点位ID"]}`。从上游到下游按零基端口排列。端口表以 `scripts/example_layout.py` 的 PORTS 为准。仅限已测量的未旋转 contain 图。泵的 0 朝上、1 朝右，罐的 0 朝左，板换的 0、1 分别朝右上段、右下段。先按方向排布，同轴直连时对齐接口中心。自动生成直管和直角弯。可用 `via:[[x,y],...]` 指定每个转角中心避让。直段至少一个管径，两端每个弯另需一个管径。默认直径 16，可选 8–40 偶数。出口边界可用同轴终点 `to:[x,y]` 并另加去向标签。三通、复杂绕行及其他图形按 [pipe](pipes.md) 原有方式制作。
- 仅对已确认的直接 0/1 运行反馈传 `feedback`，由页面初始化与 500 ms 定时脚本分组读取。1 或 true 流动，0 或 false 灰色静止，缺值或其他值以琥珀色静止，颜色不代表安全停机。管线避免穿过设备、标题和其他支路。无反馈则保持静态。需要自定义生命周期时省略自动反馈并合并逻辑。不要重复写入设备。
- 运行 `hmi.py check <工程> --new-design`。结合现场约束检查 portReview、交叉遮挡、标题、单位、端口、动态方向、长读数和停机反馈。新页与示例过近时重新布局。渲染后查看实际 PNG，无法验证的行为明确说明。不自动切换首页或改已有页面。
