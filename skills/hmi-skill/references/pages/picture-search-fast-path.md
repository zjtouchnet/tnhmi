# 按用途查系统图库

## 设计器连接模式

纯素材选型直接调用 `hmi_picture_query`，无需读取工程全文、Lua、文件目录或通用控件说明。涉及当前页面布局、绑定或代码修改时，先取得当前目标的可信工程上下文。工具已发布时直接使用工具；只有外部文件模式才读[静态工具与文件编辑说明](picture-search-file-mode.md)。

需要图片设 `value`、仪表跟随点位、状态反馈或图表使用多列数据时，按[图片和图表数据绑定规范](picture-data-binding.md)核实图库预设及实际数据入口，再放置和绑定。

## 查找已有用户素材

需要复用当前工程随附的图库时，发送 `{"library":"project","queries":["冷却回路流量标牌","循环阀二态图"]}`。这只查当前工程的图片库，适合从交付 ZIP 解包后的工程，即使本机也有同名素材。预览原图时，把完整的 `previewRequest` 交给 `hmi_picture_preview`，保留 `library:"project"`。按确切短名查询 SVG 数据能力时也保留图库来源。确定素材后，将 `placementSelection` 原样交给放置工具。

用户明确要复用之前入库的图片时发送 `{"library":"user","queries":["冷却回路流量标牌","循环阀二态图"],"limitPerQuery":3}`。直接复制每项的 `placementSelection`，加页面和位置后交给 `hmi_picture_place` 或 `hmi_change_apply.picturePlacements`。其中 `userPictureName` 指单张素材，`userStateGroupId` 指保留全部帧的状态组。用 `stateValue` 选择组内初值。无需读取旧会话、提供导入操作 ID 或重新入库。

只知道用户或工程图库的分类时，先用 `{"library":"user","directoryQuery":"AI 上传"}` 按中文或英文目录名查找。拿到 `directories[].directoryId` 后，用 `{"library":"user","browse":true,"directoryId":"<返回的目录 ID>","sampleLimit":3}` 看该分支的少量样例，其中可以包含完整状态组的放置参数。已知名称或关键词时，把 `queries` 与 `directoryId` 合在一次调用；需要查子目录再加 `includeDescendants:true`。只浏览目录或查询候选时读取元数据。用 `library:"project"` 操作当前工程随附图库时遵循同样的步骤，目录 ID 从对应图库查得。翻页用同一回执的 `nextRequest`。

按确切名称检查用户 SVG 的数据能力时使用 `{"library":"user","shortFileNames":["查到的原始文件名.svg"],"includeSvgData":true}`。系统推荐分类用于默认的系统图库。

工程图库与用户图库出现同名不同图时，继续按选中的图库提交 `placementSelection`。设计器会给冲突的用户素材分配工程内的独立引用，并在保存时核对原图内容。复制已保存控件或核对状态帧时，通过回读取得实际的 `imageStates[].imageSource` 和 `fallbackImageSource`，保留选中的 `value` 和原绑定。

## 按用途查系统素材

**画管道先用原生 `pipe` 控件。** 即使只画静态页面、复刻截图，也用独立直管、弯头、三通和四通拼接管网。批量查泵、阀和管道时保留默认 `kind:"any"`，按条处理结果。收到 `native-control` 且 `items` 为空是正常命中，按 [管道端点与连接](pipes.md) 核对方向、尺寸和双向连接。竖直管设置 `pipe.rotation.orientation=1`、角度为零，并使用细高外框。不能创建 `pipeh`、`pipev` 或因没有图片就改用线条。只有用户明确要求管件图片、图标或已有图片引用时才查图库。

切换开关直接用内置 `switch-gauge`，不检索图片。机械开关和实体圆键优先查[多状态 SVG](control-choices.md)，仪表盘优先查系统图库动态 SVG。控制需要原生写入及反馈，指示灯单列只读。用户明确要图形时，用完整主题词加 `kind:"picture"` 查询，例如“拨杆开关”“管道弯头”。返回的图形不能替代交互、采集和控制逻辑。已有明确的“分段液位指示器”“液面线”等名称时保留全称，避免缩成“液位”。

### 先分清组态任务

1. 按“主体、数量、画面行为、明确的外观限制”拆开需求。相同设备先选一种，再复用整组预设。例：两台循环水泵、一个连续液位水箱、出口压力和实时趋势，分别查“循环水泵”“水箱”“压力表”，趋势直接查原生 `chart`。管线使用 `pipe`。阀门的动作指示、管路图中的图符以及含泵的整套设备，均不能代替用户指定的单台设备。
2. 先看 `aiSubject`、目录、`recommendedWidgetType` 和预览。用图标做导航、静态图做外观、完整状态组显示离散反馈。数值驱动先查控件能力和 SVG 详情。采样与历史曲线必须确认原生图表变体。运行反馈和操作命令分开配置，图片上画了开关不代表已经绑定写操作。
3. 同一画面优先复用已有素材及相同 `assetHints.series`。风格缺失时对照缩略图核实视角和线条。连接位置以真实画面为准，未标注接口时不要猜测入口、出口或旋转方向。

### 小索引与候选复核

新版系统库可以用“可调色指示灯”“可绑定数值压力表”“扁平急停按钮”等短语筛选。颜色、状态数、外观限制分别保留。位置数量和外观帧数不一定相等，明确要几帧才指定 `stateCount`。例如：

```json
{"queries":["循环水泵","电动阀","可绑定数值压力表"],"kind":"picture","limitPerQuery":2}
```

- `assetHints` 是可选的索引摘要。只在入选时看 `declared`、`valueRange` 和默认色。旧库或简化回执缺少摘要时，按短名查 `hmi_picture_details` 或 `includeSvgData:true`，不能从空的 `parameters` 推断静态图。旧版不认识“可调色”等限定词时，可用主体词找候选，再逐一核对原限制。
- 动态用途可使用“可绑定数值压力表”“可绑定数值液位罐”“可调色指示灯”“可绑定数据表柱状图”。`renderChecked` 表示已用绘制器抽测。遇到 `noPixelChange` 列出的参数、`invalidJsonDefault` 标出的数据契约或 `sameFrameAppearance` 标出的相同帧，保留老工程引用，新选型避开对应能力。抽测不证明刻度、反馈或现场绑定正确。
- 图表调色时先读 `assetHints`。更改主色或辅助色时，若返回 `mainOption` 或 `extOption`，将对应字段的值作为当前帧 `pic_options` 内的键并置为布尔值 `true`，颜色仍写入同一帧的 `svgParameters`。例如饼图的 `svgChartBackgroundOverride` 控制背景，`svgChartTextColorOverride` 控制文字。不要据此承诺能修改扇区颜色。没要求改色时保留原预设。
- `requiresColorChange` 表示只找到可改色的候选。说明所需颜色，按原主色参数预览完整状态组并核实后使用，禁止把建议色当作原图颜色。三色信号灯、报警灯和运行反馈的 `broaderQuery` 仅用于找近似图，不能自动改变用途、状态数或执行方式。
- `value` 是 SVG 主值声明，`native-value` 走原生绘制器参数，`json-value` 需要核对数据表契约。`mainDefault` 和 `extDefault` 分别是主、辅色默认值，可能属于不同部件。固定三色灯必须选择对应帧，不能直接当作可任意调色的两态灯。
- `stateGroupChoices` 列出同一张图可选的组、帧数及组内值。用同一短名和所选 `stateGroupId` 精确复查，再沿用返回的完整放置参数。不要以文件尾号、颜色或帧序猜测 PLC 值。缺少对应状态表时只交付外观并说明待确认项。
- `reviewRequired` 为真或 `aiReviewStatus` 含 `pending` 时标出待核对项。命中和参数声明都不证明运行效果。按[图片与图表数据绑定规范](picture-data-binding.md)验证读数、换帧和未命中回退。缺少合适的两态水泵时报告缺项，不可用真空泵、单张图或机械剖面动画冒充运行反馈。

新建监控工程或画面时，布局前先按设备、实体控制件和仪表取材。每个搜索词对应一个用途。设备相同的页面复用素材。未命中时换同一主体的另一个名称或用实际分类精确筛选，保留用户的颜色、档位等明确条件。仅图库任务中，仍无法匹配的用途作为缺项报告。查询只读当前系统库，返回原文件名和已登记状态。

| 用户要找什么 | 可先查的目录词 | 可直接搜的主体或用途 |
| --- | --- | --- |
| 设备整图 | 工业设备、水处理设备、机器人与自动化 | CNC加工中心、六轴工业机器人、反渗透装置 |
| 泵、罐、阀、明确指定的管件图片 | 泵与泵型、容器、管道与管件 | 离心泵、卧式罐、管道弯头图片 |
| 实体按钮、开关、旋钮 | 按钮与开关、拨动开关、安全与辅助操作开关 | 实体按钮、拨杆开关、钥匙选择开关 |
| 报警灯和状态指示 | 报警灯、声光报警与显示 | 声光报警器、三层信号塔 |
| 指针仪表、数显外观 | 仪表盘、仪表与数据显示 | SVG仪表盘、现场压力表、液位计 |
| 图表与数据展示素材 | 图表、折线图 | 过程趋势图、折线图 |
| 流程图与原理示意 | 流程图、工艺过程 | 流程图形、工艺管路 |
| 界面操作小图标 | 公共图标、导航与视图、文件与文件夹 | 首页图标、设置图标、保存图标，使用 `kind:"icon"` |
| 背景和版面辅助 | 背景图片、装饰 | 面板背景 |
| 材料、介质与耗材 | 材料、工业气体、药品胶囊与实验耗材 | 金属板材、工业气体、药品耗材 |
| 人员、防护和厂区设施 | 人物与防护、建筑与设施 | 工作人员、安全帽、厂房 |
| 生产线、车间与行业场景 | 生产线与场景、厂区作业区域 | 装配线、仓储物流、工序区域 |

需要常用选图时，先用 `{"usageCategories":true}` 获取安装图库的推荐分类、示例词和分类键。把筛选条件相同的词放进同一个 `queries` 数组，并传入对应的 `usageCategory`，每项查看 1–3 个候选。推荐索引只包含已核对的常用外观和原有状态文件。推荐分类未命中时，将返回的 `nextRequest` 原样交给 `hmi_picture_query`，只补查未命中的词，保留原目录、控件类型和档位筛选。多个补查请求的筛选和候选上限相同时，可把它们的 `queries` 合并成一次调用。没有给出补查请求时，可手动省略 `usageCategory` 重查。发现 `taxonomyAvailable:false` 时直接使用关键词和 `directoryQuery`。实际放置以候选的原短名、目录路径和完整状态组为准。

表中的词也是目录查找入口。创建仪表盘优先查系统图库 `00_常用/06_仪表盘`，目录 ID 取当前库返回值。按单位、量程和实际绘制选择带 `value` 的 SVG，保留完整预设；同名「图表」目录另按图表需求查询。选不到合适的量程或绘制方式时再查原生仪表。见[三表示例](../../assets/examples/svg-gauge-panel/README.md)。新建液位容器优先查 `03_容器` 中支持 `value` 的[动态 SVG](picture-data-binding.md#容器液位选型)，查询只返回原生容器时换用具体罐型或确切短名。绘制实时趋势、LCD 读数或执行开关动作时，先查相应原生控件能力，再按需要选配图库外观。项目预览和技能示例截图用于参考布局，工程图片字段引用当前图库或已导入图片的短名。

```json
{"queries":["CNC加工中心","实体拨动开关","急停按钮","压力表"],"kind":"picture","limitPerQuery":2}
```

- `kind:"picture"` 查注册设备图、实体按钮、旋钮、仪表等，即使查询词也对应原生控件。
- 知道用途但不知道分类时，调用 `{"directoryQuery":"机器人手臂"}`。结果按登记目录名或素材信息匹配，提供从根目录开始的 `path`、匹配依据和当前 `directoryId`。必要时用 `{"browse":true}` 查看一级目录。有 `nextRequest` 时原样翻页。
- 选定分类后，用 `{"queries":["压力表"],"kind":"picture","directoryId":"<返回的仪表目录 ID>","includeDescendants":true}` 查整个分支。图片结果也带 `directoryPath`。`registeredFileCount` 是当前目录的直接文件数，`subtreeFileCount` 含子目录，两者都计入状态文件。
- 用户只说「这类有什么图」时，用 `{"browse":true,"directoryId":"<返回的目录 ID>","sampleLimit":3}` 看少量登记样例。保留 `registeredExamples` 的原始短名，用 `shortFileNames` 核实候选及完整状态组，再按需预览。目录名、资产例子和可用的精确匹配各有独立证据。
- 需要严格匹配状态数时，把数量作为字段，例如 `{"queries":["四位钥匙选择开关"],"kind":"picture","usageCategory":"controls","stateCount":4,"limitPerQuery":3}`。原生预设与系统图库登记的状态组均可查询。使用返回的整组 `preset.imageStates`，在 PLC 状态表上独立核对每个值。预览原样使用 `previewRequest`，独立登记的状态图通常按实际帧文件名预览。推荐范围优先缩小用途，具体型号仍未匹配时再查全库。
- `kind:"any"` 同时允许功能控件建议，例如普通管道、开关或液位容器。只需要公共功能小图标时用 `kind:"icon"`。
- 查实时数值时，可直接用 `{"queries":["电导率读数","实时压力数值显示"],"kind":"any"}`。按返回的 `capabilityRequest` 查原生 `lcd`，用 `displayStyle:"text"` 并绑定已保存的点位。查电导率仪、压力表或液晶屏的实体外观时，使用 `kind:"picture"` 和仪表名称。
- `matched` 表示找到候选。显示名较宽泛时，结合 `aiSubject` 和本次命中的 `matchedRegisteredAlias` 核对具体设备与约束。`needs-review` 的候选单独标为待核对，精确命中数只计已确认资产。
- `native-control`：使用 `widgetTypes` 对应的原生控件。管道为pipe，开关为switch-gauge；容器为container。容器结果还可附完整注册preset，不能只因items非空就改成picture。
- `not-found` 表示本词在当前筛选下有零个匹配项。`limitPerQuery` 只控制返回数量。查询失败时查工具报错。被排除的资源可能有名称或状态登记不一致，以有效候选和实际预览为准。
- 全库仍缺所需整机时，报告具体缺项。制作画面需要示意时，可分别查「三支路喷淋总管」或「手套孔液体灌装机」，以实际部件或参考外观标注。图片外观无法确认西林瓶规格或无菌等级。需要监测电导率时，可查「电导率读数」并绑定 LCD，实体电导率仪图片仍按独立需求核实。
- `previewRequest`：当前候选的完整预览参数。连接模式给模型精简候选；确定图片后把完整 `placementSelection` 交给 `hmi_picture_place`。保留其中的 `stateGroupId`，同一帧可能属于不同状态组。
- `aiSubject`表示主体；附带阀杆的气瓶不因此成为阀门。主体含义、外观核实程度和PLC语义分别判断。

## 同一页的设备选图

把同页的设备放在一批里查询，例如 `{"queries":["两态水泵","电动蝶阀开启","黄色报警灯","可绑定数值浊度计"],"kind":"picture","limitPerQuery":3}`。先确认主体、驱动方式、所需状态和绑定能力。多种主体有同系列可选时，参考 `pageSeries` 和候选的 `pageChoice`。只有批次中实际返回的候选参与比较。系列建议不改变排序、原始预设或复核要求。跨批次仍须对照预览。

- `assetHints.engineering` 提供图源里可核对的信息。按 `sourceSize` 宽高比布局。`ports` 以原图左上为原点，坐标归一化到 0 至 1。放置时先算等比适配后的内容矩形，再处理旋转或镜像。只标“管口”时没有进出方向。
- `appearance` 和 `frameLabels` 描述当前帧和组内各帧的外观。三色灯还可能有熄灭帧。核对设备点表后才能映射 PLC 值。保留完整状态组，预览命中帧，核对默认帧和回退帧。
- `valueRange`、`drawingRange`、`unit` 和 `precision` 仅说明图形定义。静态传感器可配合独立的数值控件。需要图形随值变化时查“可绑定数值电导率计”或“可绑定数值浊度计”，再核查选中 SVG 的参数。
- 按仪表单位设置实例读数。示例中管网压力为 0.65 MPa，若图源单位为 bar、量程为 0 到 10，应给表盘传 6.5，旁边的独立读数仍可写 0.65 MPa。先确认点表单位、缩放与图内单位，防止重复换算。缺少依据时先询问或改用独立读数。
- `valueDependentColors` 中的颜色只在部分读数下可见。用正负电流或非零液位等有代表性的读数复核，并让对照图使用同一读数。旧门窗图只声明 `color` 时直接走原生改色。
- `ports[].rotationDeg` 记录法兰的图形旋转角度，`index` 是原图端口编号。两者都不能确定介质流向。仅在原图有明确依据时使用这些字段。
- `requiresAnimation: "rotate"` 表示叶轮需在宿主中配旋转。`motionDeclared` 标注 SVG 动画声明或多帧 GIF，`frameCount` 是 GIF 帧数。`demoMotion` 为演示动作。播放能力及实时反馈须在目标运行端单独验证。
- 先把工艺名和工作要求合并检索。例如果需运行、停止两种反馈，查“两态水泵”。污水提升泵用“污水提升泵”，装配机器人用“工业机器人”。若阀门只有开关帧，连续开度用独立读数，缺少开关反馈时不能按百分比猜测状态。

## 按需一次查看所选候选

把少数候选的 `previewRequest` 原样放入 requests，一次最多 4 个，可以混合系统、用户和工程图库。保留每项的 `library`，避免同名素材混用。用户和工程状态组的精确详情会给出前 8 帧的 `previewRequests`，每帧都带原始逻辑 `stateValue`。省略状态时显示默认帧。预览素材无需打开或修改页面。

```json
{"requests":[{"library":"system","shortFileName":"<原family名>","stateValue":"<登记值>","width":256,"height":192},{"library":"project","shortFileName":"<工程素材原名>","width":256,"height":192}]}
```

返回的图像按 `items[].imageIndex` 对应；同图重复输入可共用一个图像。图片已直接交付给支持看图的模型，无需再调用skill或其它文件工具。`skill`只接收真正的技能名称，不能接收PNG/SVG文件名。`previewImageDelivered=false` 时不得声称已看图。

单图仍可传 `shortFileName/stateValue/width/height`。状态值使用返回的原始值；只有实际登记的默认态为0时才传0。重复预览复用已验证的PNG，图库/参数/尺寸变化会重新生成。

## 应用完整预设

- 按页批量创建时，把选中图片放进同一 `hmi_change_apply` 的 `picturePlacements`，页面、其他控件、绑定或 Lua 放在 `changes`。每项把完整 `placementSelection` 与 `{pageId,tempRef,geometry}` 合并。每项放置会创建控件，同一个 `tempRef` 只声明一次。要绑定该图片，在 `changes` 的 `binding.set` 中引用这个 `tempRef`。系统图库通过 `hmi_picture_query` 返回含 `shortFileName` 的选择。已导入资源通过 `hmi_resource_import` 或原操作的 `hmi_operation_get` 返回含 `importOperationId`、`resourceId` 的选择。多图导入共用一个 `importOperationId`，各项取自己对应的 `resourceId`。旧回执未提供选择时，取本次导入的 `operationId` 和资源行的 `fileId`，多态组取 `groupId`。`fileName` 和带 `@` 的 `widgetImageSource` 是资源名称及工程引用，不能作为系统图库的 `shortFileName`。遇到 `image_import_selection_required`，用原导入回执修正这些条目后继续原页面批次。
- 每项的 `tempRef` 必须唯一，最多 32 张且总变更不超过 200 项。`changes` 中的 `binding.set` 可通过同一 `tempRef` 引用新图片并在同批保存读绑定。宿主在提交前解析完整预设。
- 独立放置图库图片或原生按钮时，用 `hmi_picture_place` 并传 `apply:true`。原生按钮的 `placementSelection` 带 `widgetType:"button"`，批量放置时也原样保留。按钮运行时按释放和按压切换外观，业务动作单独配置。仅图片控件用 `stateValue` 选择初始画面。候选指向 `hmi_picture_details` 时，由该工具返回对应控件的完整预设。
- 明确要求初始显示命中外观时，仅调整初始value，仍保留整组状态；数值/颜色不证明运行、停止、故障或PLC地址。
- 替换资源保留控件ID、几何、绑定、动作和Lua。单图也可能合法带一项imageStates，按真实preset处理，不根据数量猜字段形状。
- 图片与多态互换时按原生替换规则处理旧资源互斥字段；不用null冒充删键，也不留下旧imageStates后声称替换完成。
- 预览路径和 artifact URI 不写入 `imageSource`，工程继续引用图库短名。本轮导入可以用原生回执，已有用户素材也可以按登记名称、关键词或组名查询后复用。

选型任务交付简短表格即可：资源/类型、原状态、不确定性；不重复抄写所有候选的元数据。修改后的页面显示、保存和运行行为需要对应验证，素材预览不替代这些验收。

## 按素材来源查询与放置

- 常用选图用 `hmi_picture_query` 的 `usageCategories:true` 发现当前推荐分类，再用返回的 `usageCategory` 搜关键词。精确型号或选不出合适候选时，省略用途分类并按关键词或实际目录查全库。用原文件与完整状态组，缺项如实报告。选图无需读画布，详见[按用途查图库](picture-search-fast-path.md)。

- 用户提到之前导入、创作或自行管理的图时，先用 `hmi_picture_query` 的 `library:"user"` 按名称、关键词或组名查询。只知道分类时，先用 `directoryQuery` 查目录，再用返回的 `directoryId` 浏览样例或筛选关键词。复用查询返回的 `placementSelection` 即可放置原素材和完整状态组。

- 复用解包工程或当前工程随附的图时，用 `hmi_picture_query` 的 `library:"project"`，按名称、关键词或组名查询当前工程所存的版本。复制返回的 `placementSelection`，保存后从页面预览核对。

- 文件模式按[系统图库命令](picture-search-file-mode.md)找图。候选较多可用 `python scripts/picture_lookup.py search "用途" --brief`。仅对选定的动态系统 SVG 用 `python scripts/picture_data.py show 原短名.svg` 获取真实量程、列或节点。普通展示图片直接沿用完整预设。

- 每个布局批次用 `hmi_change_apply.picturePlacements` 随该批控件一起提交图片。每项原样复制 `placementSelection`，再补目标页、唯一 `tempRef` 和几何。系统图库选择带 `shortFileName`；用户导入或自绘 SVG 使用已提交回执的 `importOperationId` 和相应资源或状态组的 `resourceId`。旧回执缺少 `placementSelection` 时，用导入回执的 `operationId` 和对应项的 `fileId` 或 `groupId`。只放单图可用 `hmi_picture_place`。[成组选图和提交](picture-search-fast-path.md)

- 单张自绘 SVG 要入库并上页时用 `hmi_picture_place` 的 `authoredSvg` 和 `apply:true`。动态源稿按[图片和图表数据绑定规范](picture-data-binding.md#svg-公开参数与动态源稿)编写，从 `hmi_resource_import` 回执的 `svgDataModes` 确认 `value` 或 `json-value` 已保留。已导入的图使用 `importOperationId`，完整原生多态组和 GIF 参数由工具保留。保存后还需输入不同数据验证图面变化。
