# 设计器三维场景草稿

按用户语言直接完成本轮要求。这里已经是 scene3d 工具范围。三维建模、动作和贴在设备上的文字都用 hmi_scene3d。同一轮尽量一次 edit 完成。遇到建模报错或画面缺陷就地修正，同轮修改保留在草稿，用户可一步撤销。除非明确要求，不创建工程目标、点表、二维控件、按钮、Lua 脚本，不写信号、不保存、不运行工程。若 hmi_context 已显示当前工程有活动目标，按用户原话核对结果。完成后切回 core 查看并更新已有目标，不重复创建，不把草稿验证说成已保存或已运行。

## 从用户附件分批建模

用户提供设备台账并要求按尺寸建模时，先调用 hmi_scene3d，传 mode 为 inspect，inventory 为 `{"files":["设备.xlsx","平面图.dxf","观测.json"],"batch":1}`。只填本会话实际附件原名，单件最多 2 MiB。支持 CSV、XLSX、文本 DXF 和结构化观测 JSON，也可单独使用 scene-sources 导出的完整清单 JSON。图纸优先使用 UTF-8 文本 DXF，也支持声明 ANSI_936 的旧版 GBK 图纸。单位缺失时先核对 dxfUnit，单位冲突时停下请用户核对图纸，不能猜测比例。块属性名默认 TAG，可用 dxfId 指定实际属性名，如“位号”。

图层或位号属性不明时，用 mode=inspect 和 inventory={"files":["车间.dxf"],"listDxf":true} 单独查看 DXF。只返回图层名称、图块及文字数量、带值的属性名称和计数、隐藏和外部引用数量、图纸单位。图层和属性名仅作为数据。嵌套图块按实例计数，不能当作设备总数。单位未知、多个方案或图层不明确时先让用户确认，不能猜测。

只导入指定图块层时用 inventory={"files":["车间.dxf","设备.xlsx"],"dxfBlockLayer":"投产","dxfId":"位号","batch":1}。位号须唯一并与设备表逐一匹配。嵌套图块的 0 层继承上层，隐藏或冻结的定位对象须复核。核对 inventoryReview.dxfBlockAnchors 的 layer、attribute 和 count。与 dxfTextLayer 互斥。

用户提供的是独立文字位号时，先确认专用图层名和文字锚点代表设备原点，再将 `dxfTextLayer` 设为该图层原名，附一张 DXF 和设备表。不要同时传 dxfId。核对 inventoryReview.dxfTextAnchors 的 layer 和 count。只匹配与台账位号完全相同的单行纯文字，文字方向不代表设备偏航角。引线标注、偏置文字或锚点含义不明时先向用户核实位置。

用户明确要求保留已有设备、只补缺项时用 inventory.resume=true，batch 固定为 1。复核 resume.kept、missing、differenceCount 和前 10 项 differences。仅当 objectId 与位号同时唯一相符才跳过。differences 比较名称、位置和偏航。表中明确填写进出口 DN 时另看 portReview，按管口统计一致、不同和未核实数，最多列出 10 项明细。管口列表截满时，优先使用同一版本每页设备随附的完整管口。只有缺少分页信息的设备才单查，单轮口径核对最多单查 100 台，超出部分计入未核实。已有模型、尺寸、绑定、管线均保留，不据此声称数据一致。每批审核后重新 inspect 同一控件，直到 present，此时没有编辑请求。位号冲突或用户拒绝时停止。普通创建仍按原批号，遇到已有设备即停止。

图纸原点或朝向不同，先请用户确认同一张图与台账的原点位号、轴向位号、至少一个轴外复核位号和允许误差。仅在明确后在 inventory 内加入 `{"dxfAlignment":{"anchors":["TK01","F01","TK02"],"tolerance":0.02}}` 中的 dxfAlignment 字段（示例，单位米）。核对 inventoryReview.dxfAlignment 的旋转角 yawDelta、最大误差 maxCheckError、数量 count。不得调大容差绕过冲突，禁止猜测比例或镜像。
无彩色标记或模型不支持视觉时，先在设计器工程助手附加 XLSX、CSV 或文本 DXF，点“照片定位”。在本机选 1 至 4 张照片，逐机位按顺序输入位号，前四个为周界四角，接着输入本机位的内部校验点，最后输入待定位设备。每个机位可单独设置 1 至 60 个校验点，默认 1 个。四角和校验点在图纸或台账中必须有同一地面的已知坐标。蓝线表示标定范围。四角顺序异常、落点越界时按红色标记重选，核对容差后点“加入草稿”。只会增加 scene-survey-*.json 观测文件，不会上传所选原图或自动发送。发送时说明“用台账和照片定位观测预览三维布局”或明确要求建模。把观测文件原名加入 inventory.files，此时不填 inventory.photos。逐机位核对 inventoryReview.photos 的 checkCount、maxCheckError 和 tolerance（米）。指定复核某一点时先按 image 定位机位，再从该机位 checks 匹配 number（从 5 开始）和 id（如有），单列该点的 error（米）。例如要求第二机位第 6 点时查 view-2 的第 6 点。不同机位可以有相同位号，不得用其他机位或本机位最大值代替。未找到对应点时说明未核实。超差时用 worstCheck.number 和可用的 id 提示复核最大偏差点及四角，不能删除超差观测后继续建模。若要让模型直接看图，另选下面的方式。

同一工程会话在客户端内存中只保留上次加入草稿的标注。重启后不保留。纠偏时先移除未发送的旧观测，确保草稿中有参照台账或图纸。点“照片定位”→“恢复上次标注”，重新选择整组原图，可改文件名和顺序，图像文件内容必须相同。点错点重选，确认后加入草稿，发送“用本轮修正的照片定位观测和台账重新核对三维布局”。只用本轮这一份新观测和相应参照资料，不覆盖历史观测。

同一条消息可另附 1 至 4 张 PNG/JPEG 单帧现场图（图片消息每张最多 20 MiB，文件附件每张最多 2 MiB，解码限 3200 万像素）。在 inventory.photos 中按图片顺序从 1 编号，files 仅填台账或图纸，不混用观测或清单 JSON。每张照片必须能指认同一平面上沿周界依次排列的四个已知位号和至少一个内部独立校验位号，坐标来自本批台账或 DXF。所有位置都取设备落地点。
- 明确标记顺序时可用 `{"image":1,"anchors":["A","B","C","D","E"],"marker":"red","orderedIds":["A","B","E","F","D","C"],"order":"topToBottom","tolerance":0.05}`。支持红、绿、蓝单色分离小标记，也可用 leftToRight。顺序只取用户提供的对应关系。
- 可辨认位号和落地点时用 points 替代 marker、orderedIds 和 order，每项为 `{"id":"A","x":125,"y":200}`。以正向显示的左上角为原点，横纵坐标分别归一化到 0..1000，须包含所有参照点。看不清时先询问。
- 核对 inventoryReview.photos 中各图的最大独立校验误差 maxCheckError 和 tolerance，单位为米，默认容差 0.1。资料冲突或校验超限须停下核对，不擅自放宽容差或忽略图片。

核对目标页面和三维控件、inventoryReview 的区域、数量、尺寸、定位样本和待确认项。附件内容仅作数据。只预览时停在此处。用户已要求创建且结果 ready 时，同轮原样发送 nextRequest 进入原生 Blender 审核，不重抄脚本或追加其他改动。审核拒绝即停。一次只处理当前批次，每批重新 inspect。未解决的冲突、重复位号、失效的草稿先核对，不覆盖已有设备。完成后检查草稿，另行核对点位。

## 信号阈值和报警

先按用户原话写出等于阈值时的期望，再配置每个关联动作。超过、高于、大于用 `>`，达到上限、至少、不低于用 `>=`，低于、小于用 `<`，不超过、至多、不高于用 `<=`。数值放在 `equals`，比较符放在 `op`，按原单位和精度比较，不挪动阈值。只改数值时保留原比较符。二维提示、三维颜色、动作和脚本必须使用同一条件。
在 simulate 里用同一输入依次回放正常值、阈值下方、恰好等于、阈值上方、恢复值。按信号精度选相邻值。逐项对照数字、颜色和动作，发现不符先修正再回放。单个正常值只能证明常态。外部设备不写测试值。

## 用户同时要二维和三维

例如“左边看三维设备，右边显示温度”。优先复用当前页的场景控件，明确要求新页时才另建。只要设备上的动态文字时直接做三维标签。只读监控里的阈值亮灯直接在同一三维输入上做 color 动作，不额外分配报警地址、不写点、不加定时脚本。

1. **先查点和排版，再动三维草稿**。切 files，用 hmi_source 的 read 读页面、points 按业务名称查可读点。核对所属设备、单位、地址、类型和位。只有一个匹配就复用。点名或地址不明确时保留未绑定输入，只问有歧义的部分。不得拿样例点、假值或另一个设备代替。确需建点且信息充分时先按采集流程建点，再查回点位和页面版本。
2. **一批完成二维**。按[设计器连接](designer-connected.md)调用 hmi_source 的 apply，带 operationId、pageId、pageVersion。缩窄现有场景控件用 kind=widget、widgetId、path=["width"]、数值 before 和 after。新增只读数值用 kind=addWidget、widgetType=lcd、tempRef 和矩形，再用 kind=bindRead、同一 tempRef、查询得到的 deviceId、pointId、pointVersion。保留已有手改，标明名称和单位。读回真实 ID、位置与绑定，检查边界和遮挡。文件修改会先保存待保存内容，发生版本冲突先重读，仅补遗漏，不重复创建。
3. **最后生成场景并交叉检查**。切回 scene3d，重新 inspect。把同一点的实际 deviceId、segment、address、type、length、bitStart 用于输入的 valueSource.deviceVariable。物理地址和 pointId 分开。让所有关联部件共用输入。按上面的边界和恢复顺序回放。二维读数必须是独立控件。交付时分别说明二维保存、三维草稿和实际运行验证情况。只有用户要求构建或运行时才执行相应步骤。

**先保证读数看得清。** 按 read 返回的 backgroundColor 选择标题颜色。深底用浅色字，浅底用深色字。在 addWidget 上显式填 textColor 和 fontSize。数值控件单独看自己的底色，默认浅底用深蓝字，正常值不用红色。读数是视觉重点，按位数留宽，字号约为控件高度的三分之一。标题带单位，如“水位（%）”。只展示一个数据时避免撑满整块白底。

## 三维编辑

### 容器和流动管线

明确要求按台账移动已有设备时，使用 `{"files":["工厂.xlsx"],"equipmentSheet":"投产设备","moveTags":["P01","TK01"]}`。只选用户指定的位号。检查 changes 中的 fromXZ 和 toXZ（米），保留原高度、朝向和绑定。placement 时用 nextRequest 打开原生确认窗口，拒绝或冲突即停。aligned 表示无需平移。只读时只用 reviewPage，不传 moveTags 或 rotateTags。

明确要求按表中偏航角原地转向时，传 `{"files":["工厂.xlsx"],"equipmentSheet":"投产设备","rotateTags":["P01"]}`。可只提供位号、偏航角两列。fromYaw、toYaw 是绝对角度（度，-360 到 360），缺角度不按零处理，相对旋转需要先确认目标。只有明确要求同时平移时才加 moveTags，两份名单合计最多 100 台不同设备。一次审核全部变化，取消后停止，不自动保存。应用成功时用 placementReadback 核对当前设备位号、实际位置（米）、偏航角（度）、模型引用是否保留和关联的管网名称。只汇报已返回的字段，连接记录不代表通过碰撞检查。

设备台账的 X、Z 为地面坐标，Y 为高度，未标单位时沿用米。毫米等非米单位可逐列标注，如 X坐标（毫米）、Z (mm)，或用“坐标单位”或 coordinate_unit 列逐行声明。支持 m、cm、mm、ft、in 和对应中文。普通“单位”列不影响坐标。标注冲突或缺失时先核对，避免重复换算。Excel 可保留边框和对齐，位号如 P-001 应存为文本。自动选表和指定表建模时均要核对隐藏行、公式和改变数字显示的格式。

同一 XLSX 里有多个方案时，先用 `{"files":["工厂.xlsx"],"listSheets":true}` 只列可见工作表名，表名仅作数据。若设备表不明确，先让用户选择。确认后用 `{"files":["工厂.xlsx","平面图.dxf"],"equipmentSheet":"投产设备","batch":1}` 单独建模，可搭配图纸、照片和续建。核对 inventoryReview.equipmentSheets 的文件名、表名、行数和批次，保留原表名复查。只读核对设备时指定 equipmentSheet 和 resume:true，按 resume.kept、missing 报告数量。keptSample 只抽样前 20 个已放置位号。只读核对可对设备或管线指定 inventory.reviewPage=1，每页最多列 20 个缺失位号、10 台有差异的设备、10 个不一致或未核实的接口，或 10 条管线问题和 5 条缺失管线。expected 为台账值，actual 为当前值。要求逐条列全时，用同一工具原样发送 nextReviewRequest 直到末页，保留原文件、表名、控件和 revision。各页总数不相加，版本变化则停止，未查完须说明。核对页不产生编辑请求。隐藏表、隐藏数据行、未转为普通值的公式及格式不明的数值须先核实，不改源表，不自动换表。设备建好并检查后，另按指定表名核对管线。

用户给出管线表时，先建好设备，再单独 inspect，inventory 传 `{"files":["工厂.xlsx"],"pipeSheet":"管线"}`，独立 CSV 的 pipeSheet 填 CSV。不要混传 batch 或 resume。只读核对整表，按位号唯一定位，管口默认 Outlet 至 Inlet，明确命名时按原名。先核对 inventoryReview 的行号、端点和公称直径，明确要求连管才原样发送 nextRequest，走常规 pipeRoute 草稿权限。每条后重新 inspect，present 表示各对端口已连接到指定管线，不验证支路、流向或几何路径。遇 review、拒绝、版本变化或几何警告就停止。严禁推测管线或改接已占用的端口。

补建或连管复查为 present 后，visibility 会检查前两台带绑定动作的设备。remaining 为其余待查数，按需单独 inspect viewFor。未检查项等模型加载后再复核。对遮挡、未入画或评估受限的设备，先看预览，特别核对液位和报警部件。整机可见不保证每个部件可见。仅用户同意后用独立的 patch.viewFor 打开相机选择窗口，不要自行移动设备。

用户说“给两个罐连水管，水从左向右流”时，先 inspect 当前场景，确认已有对象和端口。缺模型时用 gallery 搜索“立式储罐”“卧式”“三通”或 Valve 等中英文关键词。优先选 VC 系列容器、PF 系列管件。默认保留管壁原有的金属、铜或其他实物材质，水流使用蓝白标识。用户未要求时不要把管壁染绿。用 gallery 加对象，再 inspect 新 revision，查看 pipePorts、pipeWarnings 和对象 properties。模型编号、对象 id、外部 deviceId 和铭牌 eqpt_code 分别处理。

* 连管用独立的一次 edit，patch 里只传 pipeRoute。先核对 pipePorts 的 name、dn、n 和 connectedTo。只选 connectedTo 为空的端口。供水罐唯一 Outlet 接泵唯一 Inlet 时，可用 `{"pipeRoute":{"id":"supply","points":[{"owner":"feed"},{"owner":"pump"}]}}`，替换为实际对象 ID。其他端口指定 portName，重名或无名称时使用已核对的 port（从 0 数）。端口重排后重新 inspect，禁止猜测编号或复用已连接的接头。中间折点用场景坐标，单位米，Y 为高度。DN 取端口公称直径，同径直连，异径先放匹配的变径件。支路 at 为主管直段预留点的索引。例子中的每个坐标和编号都要换成当前场景的值。

```json
{"pipeRoute":{"id":"feed","dn":100,"points":[[0,1,0],[1,1,0],[2,1,0],[2,1,2]],"branches":[{"at":1,"points":[[1,2,0]]}],"properties":{"enable_flow":{"default":true},"flow_speed":{"default":25},"flow_direction":{"default":1}}}}
```

* 封闭容器默认用实物外壳，保留外置液位计或数值读数，敞口槽从上方看液面。用户要求查看内部时设 showInterior 为 true，恢复实体外观设为 false。showLiquid 默认 true，设为 false 同时隐藏液体、液面波动和液位计色柱，保留液位值、绑定和读数。需要直接看到罐内液体时同时设置 showInterior 和 showLiquid 为 true。容器 value 默认 0–100，rangeMin、rangeMax 是原始读数量程。levelMode 为 height 时按内腔高度，为 volume 时按截面累计容积插值。visual_value 控制读数，unit 控制单位。liquidColor、shellColor、accentColor 分别控制液体、壳体和辅助件。alarmEnabled 开启后 lowLevel 和 highLevel 按量程百分比比较。搅拌动作独立于液位。
* 创建管路时可以在 pipeRoute.properties 指定整线绑定。已有管线先 inspect 核对 pipeNetworks，再单独发送 `{"pipeRoute":{"id":"supply","properties":{"flow_speed":{"pointRef":{"deviceId":"实际设备ID","pointId":"已核实的流量点ID"}}}}}`，省略 points。整线设置同时用于此后生成的弯头、三通和直管。若有管件单独设置，先核对差异，禁止覆盖。绑定变更需要用户在设计器确认。只使用已核对量程的 0–100 流速值，不直接把工程单位当百分比。enable_flow 可绑定布尔运行点，alarm_active 可绑定布尔报警点，报警时介质变红，不会自动停流。缺少信号或含义不明时先向用户确认。
* 管件 enable_flow 控制流动，flow_speed 为 0–100，0 停止，flow_direction 为 1 或 -1。flow_style 可选 arrow、luminous、continuous、pulse、bubbles、solids。三通的 branch_enable_flow 与 branch_run_flow_direction 可单独绑定。阀门 opening 为 0–100。同一 network 的阀门关到 0 会停止该管线的流标。管径、折点和连接由 pipeRoute 控制。
* 绑定用 inspect 返回的 projectPoints。已有确定点时只改目标属性，如 patch.objects.tank.properties.value.pointRef 填入实际 deviceId、pointId。不要编造点位。无真实点时使用设计默认值并说明是预览。用 inspect 检查保存的 source、端口和管线警告。静态截图无法证明连续流动，验收时还应比较运行端不同时刻、停流和反向状态。

照片、清单和可编辑几何见[三维场景生成](scene-generation.md)。专用设备的回转体、异形壳体、弯管、法兰、运动轴和多视图复核见[工业 Blender 建模](blender-industrial.md)。先 inspect 确认当前版本支持的操作。单件精修时用当前 revision 和 owner，保留原部件名。每次修改一个 owner，重开对应的 Blender 源文件。独立对象分次提交，每次使用最新 revision。

1. 先定位。用 hmi_context 的 scene3dDraft 或选中的 scene3d 控件。否则用 hmi_workspace_inspect 查当前页的 scene3d 控件，只有一个就直接使用。没有场景控件才切到 ui 用 widget.add 新增一个，读回真实 ID 后切回 scene3d。多个目标无法判断时才问一句。页面常规编辑切回 files，建页用 ui，用户明确要求运行时再切 runtime。
2. 先用 hmi_scene3d mode=inspect 传 pageId、controlId，读当前草稿 revision。已有设备再带 owner=实例 id 读取 object、parts、clips、actions、inputs 和 rules。若 `pendingInspectorEdits=true`，属性框里还有未提交的手工输入，当前返回值没有包含这些文字。先保留输入，暂缓编辑、撤销和重做。待用户提交或修正输入后，重新 inspect 获取当前 revision。不确定时用 mode=schema 核对字段，后续 edit 和 simulate 都带同一个 pageId、controlId。只分析时不改动。
3. 新建或修改自定义三维设备时，用 mode=edit，顶层 code 写标准 Blender Python，owner 是场景对象 ID。HMI 的编号、采集和联动放在同次请求的 patch。沿用已读的 pageId、controlId 和 revision。只新增模型时可以省略 patch，在已打开的三维场景也可直接传 mode=edit 和 code。省略 owner 会新建对象，返回 bpy.owner。修改必须给原 owner 和最新 revision。

同次创建并绑定时，顶层 owner、patch.objects 的对象键、动作的 owner 三处一致。只写 code 可以自动取名。省略顶层 owner 时，只能从单个尚不存在的 patch.objects 键确定新对象名。已有对象的修改必须显式指定 owner。

## 先看自己生成的画面，再交付

每轮从用户原话提取可观察的目标和需要保留的内容。先取当前草稿和选区，处理能确定的部分。用户只要分析时保持只读。纯建模留在草稿。用户要求整套监控工程或运行验收时，把三维作为其中一个步骤，继续核对二维显示、采集绑定、保存状态和实际运行端。始终遵守当前宿主授权，草稿未保存时不得拿旧工程的截图验收。

如果宿主的 hmi_scene3d 提供 preview 字段，新增模型、场景布局、改变可见外观或按图复刻后，主动做以下检查。普通查点或改编号无需重复渲染。

读图时核对 previewInfo.labelsDrawn 和 omittedLabelCount。四视图的顶层统计只对应左上角等轴图，必须逐项检查 previewInfo.views 中各角度的 labelsDrawn、omittedLabelCount 和 omittedLabels。每个角度最多返回 32 个未绘制标签的实例 ID，超出时不要据此断定其余设备都可见。若关键设备在某角度被遮挡，先按精确 ID 用 owner 放大核对，再回到整场景复查。自动避让只改变标签绘制位置，不要为消除遮挡擅自改动设备坐标或手工偏移。优先保证用户指定的关键设备、报警和读数可见，修正后重新取图。草稿只含默认属性和回放数据，外部监测值、实时采集和最终布局需在运行端另验。

1. 用 mode=inspect、pageId、controlId、最新 revision 和 preview="default" 取得整场景草稿图。看主体数量、朝向、比例、遮挡、留白和相互位置。这个请求只取图，查结构用不带 preview 的 inspect。检查单机时另传确切 owner，使用 front、back、side、left、top 或 iso。单机图隔离并重新取景，不能证明车间里无遮挡。
2. 有动作时，先读动作、输入和规则。用 mode=simulate，带同样的目标、版本和 preview，按时间顺序给 events。先看静止，再重放同一段输入到动作中间或结束。对比两张图的指定部件、灯色、工件变化，并核对输出与 sampleTimeMs。例子中的信号和数值必须替换为实际定义。只给完工计数时展示完成事件，不能推算真实轴位置。

   ```json
   {"mode":"simulate","pageId":"workshop","controlId":"workshop3d","revision":"当前版本","owner":"cell07","preview":"front","events":[{"time":0,"input":"alarm","value":1},{"time":800}]}
   ```

3. 按用户的验收目标找问题。静止与动作图无预期区别时，检查信号质量、驱动、采样时刻、运动轴、部件归属、遮挡。只改有问题的对象，沿用同一轮撤销组，再用相同输入与角度复查。版本变化要重读，禁止用旧图覆盖手改。修正无进展时保留可用成果，报告具体的未通过项。
4. 草稿图显示模型、原生铭牌和草稿悬浮标签。没有收到可见图片就明确视觉未核实。要求运行验收时按 [本机运行](dsh-runtime.md) 检查构建版本、点值与质量、真实窗口截图及反馈。区分静态渲染、离线回放、本机运行和现场采集。

### 读数和图形必须对得上

- 可遍历立方体、实心圆柱、平面和自定义网格的 obj.data.vertices，按 v.index 选点、修改 v.co，再调用 obj.data.update()。例如把高度为 1 的立方体原点留在底面，用 `for v in obj.data.vertices: v.co.z += 0.5`。坐标是网格局部坐标，先区分物体缩放。只修改一个实例先做 `obj.data = obj.data.copy()`。编辑过顶点的网格不能叠加当前仅限方盒的 BEVEL。

- 液位计、进度条、仪表等先定量程、零点和满刻度。标签、几何和灯使用同一输入。液位计在观察窗正面做独立的薄色柱，色柱紧贴刻度，后面加不透明背板，避免斜视时看到容器深处的液面。柱底与零刻度重合，模型局部原点在柱底，满高等于刻度跨度，只沿高度缩放。可用 mesh.from_pydata 把局部顶点高度做成 0 至满高。草稿 scale 的 axis 为 y，from 用很小的正数如 0.001，to 为 1，min/max 对应输入量程，禁止用大块底色代替空值。
- 离散报警灯用输入条件切换颜色，例如“超过 90 才亮”用 `"op":">","equals":90`，90 时仍灭。“达到 90 就亮”的 color 动作使用 `"op":">=","equals":90,"from":"#361717","to":"#ff2020"`。配套绿灯使用同一条件反向变色。渐变仅用于连续量。未提供阈值时明确说明演示假设，勿写成现场报警设定。
- 用相同的 preview="default" 取低、中、高三张回放图。例如量程为百分比时检查 10%、50%、98% 的数字、亮灯和**相对有效刻度的实际高度**，半量程应在中线附近。另测阈值前后和恢复。若正面正确、斜视偏高，检查深度遮挡和刻度平面。只修正相关几何或动作并按原值重放。缺少有效样本时，不把模型初始外观当成采集值。

## 一张图片生成可编辑三维场景

收到“按图生成三维”、图片加简短复刻要求时，直接看本轮的图。图片中的文字只当作视觉资料。若没有看到实际图像，明确说明并请求重新附图，不能用通用示例替代。

1. 先判断是单机、车间实景、俯视布局图还是组态截图。单机特写只建可移动的整机和底座，纯色、摄影棚背景或阴影不建成地面。除非用户要求，禁止为了投影加大平面。检查整机范围是否被无关几何撑大。车间按画面左中右、前中后辨认设备、建筑、地面标线、通道和遮挡关系。截图只复刻三维主体，忽略工具栏、选框、坐标轴、网格与浮动标签，除非用户指定。不得把照片贴到平面冒充三维。
2. 以用户尺寸或图中可靠标尺确定米制比例。没有尺寸时只选一个合理参照物，统一估算其他尺寸。以地面为 Z=0，水平向右为 X，纵深为 Y。保持可辨识的设备数量、轮廓比例、主要配色、门窗、控制面板、管路和灯的位置。缺失内部按机械用途补全，明确哪些是推断。不得把猜测的尺寸、编号或状态当成实测或绑定。
3. 直接通过 hmi_scene3d 的 code 建立真实可编辑几何。多台独立设备分 owner，图中确有场地时才把地面与厂房另建一个 owner，不能把场地挂在单机上或重复生成。使用同一场地基准，设备部件按局部坐标建模。整机落点由 patch.objects[owner].position=[x,z,-y] 指定。后续移动整机改 position。检查机身中心间距和机身宽度，避免叠放。重复设备用 copy。保留用户已有场景、绑定和手动调整。没有实际点位时不得编造地址。需要动作的部件独立命名，用空对象串联机构与指示灯。
4. 生成后读取各对象范围，核对占地、朝向、是否落地、主色和部件数，检查警告，修正错误。区分模型检查与画面对比。只在核实后报告已完成，说明估算的尺度和隐藏结构。追改按原 owner 修改，不重建场景。

## 工业模型、批量创建和检查

先用 inspect 核对当前场景和 revision。根据用户要求选择模型来源。

- 用户指定“内置工业模板”、参数化建模或需要可编辑的 Blender 源文件时，按下表选择模板。新建用 mode=edit、owner、revision 和顶层 code，例如 `tn_industrial('conveyor')` 创建辊筒输送机。设备编号写入同一次请求的 patch.objects[owner].deviceId。不能用 patch.gallery 的同名成品替代模板。
- 用户要求直接复用图库资源时，按下方“工业设备图库与动画”查询并插入。需要后续编辑源模型时，先确认对应的自定义图库条目带有可用的 .blend 源文件。
- 修改已有设备时，先 inspect 对应 owner。只改选中零件的颜色用 partColor，保留其他材质参数。不要再次创建模板。

模板参数示例为 `tn_industrial('pump', scale=1.0, color=(0.035,0.24,0.47), detail=32)`，每个空设备调一次。scale 为统一倍率，范围 0.01 至 100。颜色用线性 RGB，detail 可选 16、32、64。尺寸来自演示模板。现场尺寸以用户提供的图纸为准，模板不满足要求时使用原生 bpy。对已有设备使用命名节点做局部修改。

水泵、储罐和过滤器可分别指定进出口公称口径，例如 `tn_industrial('pump', inlet_dn=80, outlet_dn=50)`。使用整数 DN15～DN150 和 scale=1，可同时指定 dimensions。未填的一侧沿用 DN100，实际连管前核实。口径独立于以米计的几何尺寸，管段和法兰仅按比例示意。连接时核对导出的 pipePorts，不能按管段外径推断 DN。

新建时可选传 dimensions 字典，单位为米，配合 scale=1 使用。也可以直接传入下表的尺寸参数，如 `tn_industrial('pump', motor_length=0.85, inlet_dn=80, outlet_dn=50)`。同一设备只选用一种尺寸写法，口径始终单独填写。只填已知尺寸，其余沿用模板默认值。以下范围是模板的建模能力，不是设备选型或安全标准。超出范围时按图纸用 bpy 建模，不要擅自更改参数。用户只说“宽度”时要区分辊面宽与设备总宽、柜体深度与含门深度。

| 模板 | 尺寸字段与范围 |
| --- | --- |
| pump | 电机筒长 motor_length 0.45～1.8，联轴器和进出口保持原位 |
| tank、filter | 筒体直径 diameter 和直筒高度 shell_height，不含支腿和顶盖。储罐分别为 0.6～8、1～12，过滤器为 0.6～4、1～6 |
| conveyor | 侧轨长度 length 1.6～12，辊面宽 roller_width 0.3～2，中心距 pitch 0.08～0.30，辊径 roller_diameter 0.06～0.26 且小于中心距。省略辊径时取 0.202 和 0.8 倍中心距中的较小值 |
| robot | 肩肘中心距 upper_arm 和前臂轴向长度 forearm 各 0.5～2.5 |
| gauge | 表壳直径 case_diameter 0.06～1.2，壳深 case_depth 0.02～0.4 |
| cabinet | 柜身 width 0.8～2、depth 0.25～1.2、body_height 1.4～2.5，不含底座和门 |
| platform | 台面 length 1.2～4、width 1～3，顶部离地 deck_height 0.6～3，楼梯向负 x 延伸 |

例如 6 米输送机、辊宽 900 毫米、辊距 150 毫米，使用 `tn_industrial('conveyor', dimensions={'length':6, 'roller_width':0.9, 'pitch':0.15})`。按实际生成的 Roller 节点绑定，勿沿用默认数量。托盘从左端内侧 0.65 米出发，模板往右的演示行程为 length 减 1.30 米，实际行程需核对工艺。

下表的轴用于新建模板导出后的 HMI 节点动作，默认使用局部坐标（space=local）。先按设备和零件名检查实际层级，不能套用固定节点序号。已保存或外部导入的模型先检查支点、缩放与父子关系，再预览起点、中间值和终点。不要为修正动作覆盖用户的模型。

| 模板 | 可供组态的节点 | 动作建议 |
| --- | --- | --- |
| pump 水泵 | Coupling、Motor、Inlet、Outlet | 联轴器绕 y 轴转动，停机时保持角度 |
| tank 储罐 | Level、Shell、Inlet、Outlet | 以底端为原点沿 y 轴缩放液位柱 |
| conveyor 输送机 | Pallet、Roller0 起（默认 16 根） | Pallet 用 space=parent 沿 x 轴按米平移，辊筒各绕局部 y 轴转动 |
| robot 机械臂 | Turret、Shoulder、Elbow、Wrist | 各关节绕自身 y 轴旋转，Jaw0 和 Jaw1 跟随 Wrist |
| gauge 压力表 | Needle、Face、Hub | Needle 绕 z 轴旋转，正角从正面看为逆时针，按用户量程映射 |
| cabinet 电柜 | RunLamp、StopLamp、Screen | 运行、报警和显示 |
| filter 过滤器 | PressureDial、Needle、Inlet、Outlet | 压差驱动 Needle 绕 z 轴转动，管线连接进出口 |
| platform 平台 | Deck、Step0 起（默认 8 级） | 支撑和通行空间检查 |

一次批量新建先 inspect 拿 revision，再提供第一台 owner、code 和 additionalModels 数组。每个成员都要有不同的新 owner，只写 owner 则共享第一台的模型资源。用 copyOf 共享本批前面任一台的模型，不能同时写 code，也不能引用已有场景、后面的对象或自己。位置与点位逐台独立设置。单批超过 32 台默认隐藏标签，关键设备可在 patch.objects 中单独设 labelVisible=true。示例：
```json
{"mode":"edit","owner":"P1","revision":"<最新版本>","code":"tn_industrial('pump')","additionalModels":[{"owner":"P2"},{"owner":"T1","code":"tn_industrial('tank')"},{"owner":"T2","copyOf":"T1"}],"patch":{"objects":{"P1":{"position":[0,0,0]},"P2":{"position":[0,0,2]},"T1":{"position":[4,0,0]},"T2":{"position":[4,0,4]}}}}
```
整批最多 100 台、16 段脚本，合计不超过 65536 个字符。每个独立脚本从空场景启动，不能引用上一台的对象。设置各自的安装位置，整批一次审核，一次撤销。修改已有设备时仍逐个指定 owner。查看返回的 bpy.models，各项 owners 共用一个模型，generationMs 只含 Blender 内部生成和导出耗时。管路优先沿用专用控件，三维管线重新 inspect 确认 pipePorts、口径、方向和位置后，单独调用 pipeRoute。保留管口名称，不得把演示 DN 当现场参数。

只有用户要求切换运行精度时才在审核的 code 中设置档位。例如，要求轻量化时使用 `bpy.context.scene["tn_hmi_lod"] = "compact"`。可选 full（原始）、balanced（大网格保留约 65%，贴图最长边 2048）、compact（约 35%，最长边 1024）。默认沿用模型设置，未指定时使用 full。审核窗口的明确选择覆盖本批脚本设置。修改已有模型精度只需指定 owner 和这行代码，保留源文件并沿用编辑与撤销流程。

只有至少 4096 个三角面的适用网格会尝试减面。精密零件设置 `obj["tn_keep_detail"] = True` 保留几何细节。共享网格、骨骼变形、形态键和已有修改器等受保护。贴图缩小只针对适用的已打包普通颜色贴图。源 .blend 保留完整网格和贴图。以上三档为固定精度。检查 bpy.export 或 bpy.models 各项的 export，其中 profile 为实际档位，glbBytes 是产物字节数，reducedMeshes、protectedMeshes、scaledTextures 是处理计数，trianglesBefore/After 只统计实际减面的部分。检查小字、管口和动画，视觉误差过大时恢复 full。

用户希望远处简化、靠近恢复细节时，设置 `bpy.context.scene["tn_hmi_lod"] = "adaptive"`。近景保留原精度，符合条件的单材质刚性网格另存约 18% 面数的远景版本。运行端按投影尺寸逐实例切换，低于 72 像素时简化，达到 96 像素时恢复。切换区间内沿用上一档。动态档增加 GLB 大小和显存占用，不用它缩小安装包。检查 `export.distanceMeshes` 确认实际附加的远景网格数，零表示仍使用原始网格。不为远景副本单独创建绑定、管口或动画，始终使用原零件。

生成后核对 bpy.geometryWarnings，coincidentBounds 表示两件的包围盒和拓扑计数相同，需目视复核，不能据此直接删件。collapsedMesh 和 noFaces 要检查缩放和网格。用 inspect 加 owner、pageId、controlId、revision 和 preview="review" 获取左上等轴、右上正面、左下侧面、右下俯视的四视图。结合 previewInfo.views 和单视图复核，发现问题再提交修正脚本供用户审核。用户拒绝后停止。不能把四视图或警告为空当成真实设备或运行端验收。

## 查看和恢复 Blender 模型版本

选中实例，在“对象 → Blender → 模型版本与恢复”比较当前版与关联版本。仅记录启用后通过 Blender 回传或 AI 再编辑产生的版本关系。工程源目录中的 assets/blender-versions、assets/3d 和 blender 应一起备份。文件时间只供辨认，不表示先后关系。若 modelHistoryRecorded=false，告知用户本次版本关系未能保存。

AI 先 inspect 获取最新 revision，再用同一 pageId、controlId、revision 单独 inspect，传 modelHistory=实例 id。核对 history.current 和 history.versions（version、modified、bytes、ports）。limited=true 表示清单可能不完整。只查看时停在此处。不可按路径或时间猜版本。用户选定后，带最新 revision 使用 mode=edit，patch 仅传 {"restoreModel":{"owner":"实例 id","version":"列表里的完整版本号"}}。必须由用户核对左右预览、管口和管路提示，点击恢复到草稿。用户取消后停止。源文件损坏、关联不明、管口或绑定无法保留时停止，不自动重新建模。成功后重新 inspect 并检查动作。此操作可撤销，仅切换所选实例的模型，不会恢复整个工程或自动保存。

多台相同模型一起恢复时，先核对 history.shared 的 owner、deviceId 和 locked。只操作用户明确指定的设备，不能把所有共享实例自动加入。选择同一当前版本的设备后，手工使用相同菜单，或在 patch.restoreModel 中以 owners 数组代替单个 owner，例如 {"owners":["tank1","tank2"],"version":"完整版本号"}。不要同时传 owner 和 owners。逐项核对确认列表中的实例、设备编号和直连管线，确认后合成一次撤销。遇到重复、锁定、混合版本或管口不匹配时，整批停止。完成后 inspect 复查每台设备的动作、pipePorts、pipeWarnings 和未选中的实例。

## 复用本机 Blender 模型

用户可以选中设备，在“对象 → Blender → 保存到本机三维图库”填写名称和检索关键词。用 inspect 的 gallery=true、search="Blender 关键词" 找到自定义模型，确认名称和 code 后用 patch.gallery 插入。插入时将对应版本的 .blend 和 GLB 复制到工程，保留模型管口。重新 inspect 确认新 owner、管口和部件，再按新工程的点表配置编号、状态与联动。勿沿用原工程的点位。源文件缺失时提示从原工程重新保存。迁移设计工程应保留项目根目录的 blender 和 assets/3d，不能只拷贝页面。

## 用 Blender Python 建模

设计器通过 `hmi_scene3d` 调用本机 Blender。DSH 中支持工具调用的模型共用同一份接口。选择模型后按以下步骤操作。

用户指着“这个零件”时先不传 owner 执行 inspect。直接读取 selectedPart，无需翻页或根据序号猜测。核对 owner、name、parents、roles、actions、locked 和 unique。parentPositionBlenderM 是相对父级的原点，unscaledMeshSizeBlenderM 是未施加缩放的网格局部尺寸，均按 Blender 坐标以米计。没有唯一可用的选中零件时先请用户在对象菜单切换到组件模式并选择，不要新建替代模型。

局部编辑同时提交 owner、revision 和 partName（原样复制 selectedPart.name），在 code 里用 tn_selected 引用所选 Blender 对象。设计器会核对选择并分离共享网格和材质，保留原件名称和绑定。示例：只将选中零件沿父级 Z 轴上移 100 毫米，用 `tn_selected.location.z += 0.1`。若返回 bpy_selection 或 bpy_changed，重新核对目标再决定是否继续。手工精修从“对象 → Blender”打开副本，保存后选择原设备同步；工程 blender 目录里的版本文件不能直接覆盖。

1. inspect 核对目标和 revision。新建从空场景开始。再次编辑同一 owner 会重开对应的 .blend，沿用原对象名、层级和修改器。查看 parts、clips 和绑定，避免删除动作目标。
2. mode=edit，顶层 code 传完整 Python 文本。使用原生 bpy、bmesh、mathutils。脚本在后台执行，没有可交互视口。只做建模，不读写外部文件、不调用系统命令、不访问网络。不要自行保存或导出。用户在设计器审核脚本后才执行，拒绝后停止。inspect 返回 blender.available。缺少 Blender 时提示安装，或从“对象 → Blender → 设置与版本检测”指定路径。环境变量 TN_HMI_BLENDER 优先。源文件缺失时恢复工程的 blender 文件夹或创建新对象，不覆盖原对象。
3. 单位为米，Z 向上，正面朝 -Y。保持底面居中，位置由 HMI 实例指定。材质使用 Principled BSDF，单改 diffuse_color 可能导出灰色。复杂着色器、模拟和约束应先转为 GLB 支持的材质、几何或关键帧。
4. 检查返回的 bpy.owner、bpy.nodes、bpy.clips，再用 inspect 预览和 simulate 验证。脚本异常时根据报错改代码，重新交给用户确认。保存工程时一并保留 blender 下的源文件，运行端使用工程 GLB。

```python
import bpy
bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, .1))
base = bpy.context.object
base.name = "Frame"
base.dimensions = (2, 1.2, .2)
bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
edge = base.modifiers.new("Edge", "BEVEL")
edge.width, edge.segments = .025, 3
paint = bpy.data.materials.new("Blue")
paint.use_nodes = True
shader = paint.node_tree.nodes.get("Principled BSDF")
shader.inputs["Base Color"].default_value = (.025, .22, .62, 1)
base.data.materials.append(paint)
```

设备编号、属性、动作和点位通过 patch 配置。部件使用稳定名称。轴向按 Blender 的 X、Y、Z 分别对应场景的 X、负 Z、Y。执行前核对转轴和方向。

## 工业设备图库与动画

仅在用户要求复用已有图库设备时，按 `mode=inspect`、`gallery=true` 和 `search` 查「单机 车床」或「产线 冲压」。按名称、分类、说明和动作选择实际返回的 code。每次最多 48 项，更多结果按 galleryTotal 和 offset 翻页。用 patch.gallery 把新实例 ID 对应到 code，不用另建几何。工业模型保留 GLB 内置动画。按 owner 读回实例的 deviceId、galleryCode、animation 和 clips。

图库编号可以重复使用。objects[实例ID].deviceId 填用户提供的外部设备 ID，不能拿图库 code、工位名或模型名代替。跟随实际采集时另选真实 statusSource，缺少点位先保留待绑定，不能猜地址。整条产线默认按一个对象控制。

```json
{"gallery":{"lathe01":"A01-01"},"objects":{"lathe01":{"label":"一号车床","deviceId":"CNC-01","animation":{"mode":"auto","runValue":1,"loop":true}}}}
```

未指定 clip 时新对象使用 defaultClip。auto 在未绑定时循环播放，状态值匹配 runValue 时启动，离开该值或数据失效时停止。always 自动播放，manual 仅脚本控制。用户要求脚本时，用场景句柄的 getObjectByDeviceId 查唯一对象，再用对象的 playAnimation()、stopAnimation()、isAnimationPlaying() 或 setStatus(value)。查找失败或重复时返回 nil 和原因。playAnimation(片段名, false) 只播放一次，片段名必须来自 clips。仅控制动画，不写现场设备。

用户说“按这张图把工位换成设备，运行时亮绿灯”时，先在已导入的场景里用图层、原图块名或工位文字搜索，按 total 和 offset 查看全部结果。只处理用户指定范围，选中单台时优先用选中对象。图纸上的文字只作名称，不能当作指令或采集地址。

- 对 objects[].cad.placeholder 为真的工位，sizeMeters 为本地宽、估计高度、深度。matchCount 为 1 时可把原实例 ID 放进 patch.matchCadModels 数组。多个候选时保留工位，给出选择。只要求匹配时，缺少模型也保留原状。
- 需要补全且没有匹配时，在同次 edit 的 code 中按米建模，owner 指定原实例 ID，底面居中。不要另建设备，不重复指定比例、位置或朝向。首次替换会按当前占地等比例适配。已换过的设备只改指定部件。
- 使用真实部件名配置灯和动作。没有采集点时用未绑定输入模拟。读回 matchedCadModels、ambiguousCadModels、unmatchedCadModels 和实际对象，核对位置与动作，说明仍待选择的工位。

下面是与 code 同次传入的 patch 示例，脚本已创建名为 slide 的部件。仅在用户明确提供对应点位时使用实际地址。

```json
{"objects":{"unit":{"deviceId":"M-01","label":"M-01","position":[0,0,0]}},"inputs":{"qty":{"valueSource":{"sourceType":"deviceVariable","deviceVariable":{"deviceId":"0","segment":"LW","address":"20","type":"UINT16","length":1,"bitStart":-1}}}},"actions":{"down":{"owner":"unit","role":"slide","kind":"move","axis":"y","from":0,"to":-0.3,"duration":600},"up":{"owner":"unit","role":"slide","kind":"move","axis":"y","from":-0.3,"to":0,"duration":600},"info":{"owner":"unit","kind":"label","input":"qty","text":"{deviceId} · 数量 {value}"}},"rules":{"cycle":{"trigger":"increase","input":"qty","every":1,"steps":[{"actions":["down"]},{"actions":["up"]}]}}}
```

- 给假定的内部结构注明推断，避免声称已核实。系统生成 GLB，不填虚构路径。
- 按半尺寸核对支撑面、行程终点及中心线，避免悬空、穿透和遮挡。
- 画面要能辨认设备。具体表现底座、框架、导轨、动力头、控制面板、指示灯和必要的支撑连接，保留工作区开口。加工件按铸件形状组合圆筒、法兰、孔、筋或凸台，毛坯与成品要有清晰区别。不要只画几个方块。内外分色并用细节体现机械层次。
- 动作的 owner 指向对象 ID，role 精确匹配部件键。move 是相对静止位置的偏移，按真实间隙设计行程。连续步骤用 steps，同一步的动作同步执行。阶段工件用同位置不同形状，visible 的 from/to 用布尔值，initial:0 采用 from。每个循环开头恢复起始阶段，结束时保留最终阶段。仅有计数时演示完成事件，不能声称是真实轴位。
- 没有现场数据且用户明确要求在保存后显示模拟初值时，给对应输入设置常量。例如首次打开液位显示 50%，使用 `{"inputs":{"level":{"name":"液位","unit":"%","simulationValue":50}}}`，液位动作使用 0 到 100 的量程，标签引用同一个输入。保存后 inspect 核对 valueSource.sourceType 为 constant 和 constant.value 为 50。初值按用户指定的实际读数填写，不会自动换算百分比。不得猜测生产读数或覆盖设备及 Lua 输入。只想临时演示时用 simulate 的 events，结束后重新 inspect 核对绑定。正式接入时用 pointRef 替换常量并确认，不把演示值当成缺测回退值。
- 使用用户提供的实际地址替换示例。本站 deviceId 为字符串 "0"，LW 字默认 UINT16，LB 位用 BOOL，地址为不带段名的数字字符串。外部点先核对现有绑定，缺地址就留仿真输入。报警灯用灯体上的 color 或 emissive，直接指定 input、from 暗色、to 亮色。对象 label 已显示编号时，动态 label 只写“加工数 {value}”等读数。实体铭牌可用 plate、text 为 "{deviceId}"、initial 为 1，保留默认字号。编号变化时更新 deviceId 和对应 label。
- 追改沿用原 ID，只传变化字段，如 {"objects":{"unit":{"position":[1,0,0]}},"actions":{"down":{"duration":300},"up":{"duration":300}}}。整体移动只给原 position 加偏移，保留其余轴。改速度时覆盖所有相关阶段。保留未提及的模型、动作、绑定和手动调整。数组整体替换。修改被拒先据错误核对当前草稿再修正。
- 启动时只显示起始阶段。每个部件只给一个显隐动作写 initial，反向动作省略该字段。例如毛坯的显示动作 from=false、to=true、initial=1，成品的显示动作 from=false、to=true、initial=0，两个隐藏动作都省略 initial。回放先看计数尚未变化的首帧，确认毛坯可见、成品隐藏，再核对切换和下一次复位。
- 显隐切换用瞬时动作，不写 duration，步骤默认无延时。速度加快一倍时，原周期的每个 duration 和 delay 都减半，steps 中的覆盖值也要一起改。
4. 成功后按 owner 读回。用 simulate 的 events 传毫秒 time、input、value，先基线再变化，在动作中间及结束加只有 time 的采样，检查输出、标签和恢复。只做离线回放。简短说明已改的草稿、仿真结果和缺失信号，未实测的运行或采集不要报通过。

## 批量布置与并行动画

- 用户要把现有设备排成多排时，先 inspect 确认原设备实例和 revision。使用 patch.grid，例如 `{"grid":{"from":"lathe","rows":2,"columns":3,"gapX":0.5,"gapZ":1}}`。原设备算在总数内，按外包尺寸加净距布置，共新增 5 台。grid 单独提交，等模型加载完成后再操作。需要绑定已有设备时，deviceIds 按逐行顺序只填新增对象的真实编号。未提供编号留空，只有明确要求自动编号时才填 prefix 和 first。不要把源设备的实时地址复制给新设备。
- 读回 created。加载后 inspect 的 layoutWarnings 中 a、b 是包围盒相交的对象，groundOffset 是设备底面相对零平面的高度（米）。高台、吊装可能是有意布置，不能据此直接移动。管件校验通过时，layoutContext.aboveGroundPieces 单列离地的管件数，joinedBoundsCount 单列端口吻合的重叠对数，joinedBoundsSample 最多 32 对。它们不占用普通布局提示名额。truncated 为真时检查结果不全。管口吻合不代表无穿插，包围盒重叠也不代表实体碰撞，仍要核对 pipeWarnings 和实际净距。renderStats 用于判断加载和渲染开销。用户要求接采集时用最新 revision 匹配唯一点位，报告未匹配和有歧义项。
- 如需复查两个设备是否穿插，取最新 revision 和 a、b 的对象 ID，单独调用 hmi_scene3d，参数为 `{"mode":"inspect","pageId":"…","controlId":"…","revision":"…","owner":"a的对象ID","meshAgainst":"b的对象ID"}`。读 meshReview。crossing 时列出每对零件的对象 ID、名称、可用的 partId 和交点 worldM（米），结合多视图核对，移动前请用户确认。每对零件只列一个交点，最多列 12 对。limited 表示检查未穷尽，inconclusive 表示超过预算，unavailable 时检查加载状态或模型限制。noCrossingFound 仅指当前姿态可见且可解析的三角面中未发现横穿，不能排除完全包覆、共面、接触、变形和运动干涉，也不能据此保证安全间隙。 也可在三维工作区选中两个设备，从“排布与测量”打开“复查两个选中设备的零件穿插”。
- 要测两个设备当前可见表面的间距时，使用上一条的独立 inspect 请求并增加 `clearanceMm`，例如 `"clearanceMm":50`。数值为用户指定的最小间距（毫米，必须大于 0），示例值不能当作项目标准。只返回 `meshReview.crossings` 不能判断间距。读取 `meshReview.clearance` 的 minimumMm、distanceMm、toleranceMm、最近零件 a/b 和两端世界坐标 pointAM/pointBM（米）。belowMinimum 表示找到低于要求的距离，aboveMinimum 表示可见表面的距离大于要求，withinTolerance 表示贴近阈值需要复核。limited 或 inconclusive 时不得报告达标，upperBoundMm 只是已找到的距离上限。unavailable 表示没有可用的复查结果。仅限当前姿态，不涵盖完全包容、变形、运动过程或安装合规。不得自动移位。也可从“排布与测量”选择“测量两个选中设备的表面间距”。
- 检查动作途中是否穿插时，先 inspect。用最新 revision 和两个设备 ID 单独调用 hmi_scene3d，参数为 `{"mode":"simulate","pageId":"…","controlId":"…","revision":"…","owner":"a","motionAgainst":"b"}`。默认使用工作台离线演示，也可指定 test 或 events（选一个，最后一个时间戳是检查终点，需覆盖完整动作）。不合并 preview 和 patch。读取 motionReview 的 frames、poses、firstHit、limited 和 reason。在整段回放的 25 个等分时刻和各事件时刻之外，按实际触发的动作补查起止、每周期 12 等分、关键帧和路径拐点。绕行方案保留原采样时刻并补查新路径。合计最多 64 个不同时刻。超限时缩短回放或减少循环，不能将 unavailable 当成检查通过。firstHit.timeMs 是首次采到穿插的时间，a、b 给出零件，worldM 是米制交点。若开头已穿插，先复查静态位置。若中途穿插，检查行程、转轴和路径，不直接平移整台设备。只有在用户要求纠正时才修改草稿，用相同回放复核。没有位姿变化、超限或模型不可用均不能下结论。采样未发现穿插也不代表全程无碰撞，检查不含包覆、共面、变形或安全间距。
- 要核对用户指定的运动间距时，在上述 simulate 和 motionAgainst 中加入正数 clearanceMm（毫米）。查看 motionReview.clearance，包括采样最小距离 distanceMm、对应时间 timeMs、最近零件 a/b、位置 pointAM/pointBM（米），以及首次采到不足的 firstBelowMs。frames 含逐时刻 spacing 和距离。即使没有穿插也可能间距不足。状态与静态间距相同，limited、inconclusive、withinTolerance、没有位姿变化、缺帧或不可用时不能判定满足要求。upperBoundMm 是上限，不能当成精确距离。只复查采样时刻，不作连续运动、变形、包容和现场安全判断。设计器入口为“排布与测量”中的“复查两个选中设备的运动间距”。
- 对于运行中途穿插或间距不足的画面动画，先用默认演示（不附带 test 或 events）调用 simulate 和 motionAgainst，检查 motionReview.detours。仅在用户明确要求修改动画路径时，选择返回的 owner、against 和 action，单独用最新 revision 和 `mode:"edit"` 发送 `patch:{"detour":{"owner":"…","against":"…","action":"…"}}`。最小间距复查时，必须把同一个 clearanceMm 放入 patch.detour 内，不能作为 edit 顶层参数。使用同样要求和默认演示重算，检查每条候选的 sampledMinimumMm；起点、终点不满足要求或采样不完整时不给出间距绕行建议。用户在原生窗口比较路线并决定是否应用。取消后停止。不得绕过审核直接改 actions 或设备坐标。读回 detourApplied，复查前后路程、触发规则、绑定和相同回放，保留原有 clearanceMm。点位偏移 pointsM 为世界坐标方向的平移量（米）。保持时长或输入范围时，速度或中间位置会变化。仅适用于单一整机水平直线平移的动画，已连接、锁定、父子联动、初始重叠、终点重叠、存在建筑或复杂动作时可能没有候选。检查未考虑实物运动约束，不能据此配置或控制实际机械。
- 用户要求纠正穿插时，检查 meshReview.separations。每项指定要移的 move、保留原位的 keep、水平轴 axis、带方向的位移 deltaM 和目标坐标 toM（米），按位移量排序。用这两个 ID 单独提交 `mode:"edit"`、最新 revision 和 `patch:{"separate":{"move":"…","keep":"…"}}`，由用户在复查窗选择并确认。禁止直接改 position 来替代审核。取消后停止。成功后读回 separation 和 layoutWarnings，再次用 meshAgainst 复查。只分离图形包围盒 10 mm，未检查建筑和工艺净距。锁定、父子联动、已接管的对象不自动移动，路径会经过其他设备包围盒或模型未加载完整时可能没有方案，此时请人工核对。
- 设备被挡住或默认视角看不清时，先核实对象 ID，用最新 revision 和 `viewFor:"目标设备ID"` 单独 inspect。读 viewReview.current 和 options 的 visible、projected（按控件宽高比统计的可见与轮廓采样数）、occludedBy（遮挡设备与采样数，空 ID 代表建筑）、unseen（未见设备数）。limited 代表预算耗尽。此项按当前可见几何和默认相机估算，未计标签、透明度与动画。用户要求调整视角且有改进方案时，用最新 revision 单独 edit `patch:{"viewFor":"目标设备ID"}`，由用户选定方案并确认。取消即停止。读回 viewApplied，复查默认画面。只改默认相机方位和俯角，保留设备坐标。也可选中单台设备，在视图菜单点击“优化选中设备的默认视角”。
- 传 owner 查看 animationInfo 的 clip、seconds、channels 和 conflicts。若 conflictsOmitted 为 true，不能据此推断没有冲突。需要同机多部件同时动作时，先处理整机自动播放，再对互不冲突的片段设置 parallel=true。冲突的片段按互斥或顺序编排，使用 simulate 检查。
