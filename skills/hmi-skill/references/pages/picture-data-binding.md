# AI 生成图片与图表的数据绑定规范

适用任务包括直接设置图片 `value`、状态图随点位切换、SVG 仪表读数、图库图表绑定多列数据、SmartArt 更新和动态素材交接。纯素材选型仍走[图库查询](picture-search-fast-path.md)。

## 先选数据入口

| 画面行为 | 用哪个入口 |
| --- | --- |
| 静态设备或装饰 | 按用途查询并复用图库原图。需要新增静态图时按[图片制作与入库](ai-image-authoring.md)。 |
| 按离散值换整张开关图、灯图或工步图 | 用已登记的完整状态组。控件 `props.value` 匹配 `imageStates[].value`，设备读绑定或 Lua 更新同一个主值。 |
| 指针、液位、读数随一个值变化 | 选已声明 `value` 且有对应绘制绑定的单张 SVG。工程里可直接设初值，运行时再用标量点位或 Lua 更新。 |
| 图表多列、多个点位、节点图 | 选支持「图示数据」的已登记 SVG 图表或 SmartArt，使用 `json-value` 表格。 |
| 连续采样的趋势、历史查询 | 用[原生 chart](property-charts-gauges.md)及确切变体。按变体选择实时采样或历史数据。 |

先用本轮 `hmi_picture_query` 或[文件模式原生查询](picture-search-file-mode.md)确认实际资源，保留原始短名、完整 preset 和已登记状态。连接设计器时，用 `hmi_picture_details` 查选中的 SVG，将候选的 `sourceLibrary` 或 `previewRequest.library` 原值作为 `library`。也可用 `hmi_picture_query` 传 `includeSvgData:true` 和 1–4 个确切 `shortFileNames`。按 `svgDataModes` 选择入口，图表的实际渲染器和默认列名在 `svgDataContract["json-value"]`。`svgDataContract.status` 为 `read` 才能据此判断声明。普通关键字查询和独立文件查询只用图库目录信息择图，通用 `parameters:[]` 不能判断 SVG 是否有图示数据。

AI 自创动态 SVG 时按[创作与交付流程](dynamic-svg-authoring.md)自主判断该用单个当前值还是一份表格。单系列趋势可能仍是一份多行表。两套数据结构分别核实，普通静态图按常规选图和入库。

## 直接设 value、点位绑定和运行控制

1. 设置工程初值时改 `.tui` 的 `props.value`。连接模式使用当前工具 schema 中的 `properties.value`，例如 `widget.setProperties`。用 `picturePlacements` 放整组时，若工具发布 `stateValue`，可用组内实际值选择初始帧，保留全部状态。单张 SVG 的连续读数用控件初值或该实例参数。系统图库详情的 `svgDataContract.value.range` 按原图声明返回 `[下限,上限]`。按该量程选择本地点位和测试值，字段缺失时以实图刻度或原生参数定义核对。
2. 多态的根 `value` 是匹配值，每项 `imageStates[].value` 是已登记的对应值，内部 `pic_options.state` 依图库预设。按工艺点表确认含义和类型。普通 `picture` 未命中时先看显式 `fallbackImageSource`，再看默认项和首个可用项。位灯等专属控件按各自契约。当回退图可能被看作正常反馈时，按需求另显示数据质量。
3. 单张 `picture` / `svg` 有有效实例主值时，且 SVG 声明了 `value`，主值可以驱动图内绘制。内部实例覆写在图片状态的 `pic_options.svgParameters` 或原生保存的根 `pic_options`。未绑定且未保存实例 `value` 的初始零可能视为未设。需要初始读数确切为零时，保存明确的 SVG 实例值或配置有效读绑定，并验证实际图面。
4. 运行中使用 `ui:set(cid, tostring(value))`，检查返回值，再用 `ui:get(cid)` 核对主值。CID 用宿主保存回执。先以两个有效值检查针、液位、读数或实际帧有变化。设备读绑定或动画的后续刷新可能覆盖手动设值，按需求明确谁持有显示值。
5. 状态图绑定设备反馈点时，读取实际运行、停止或故障状态。已登记的外部点位用 `hmi_external_plc_bind` 传实际点位 ID，方向为读。本地设备 `"0"` 优先复制新增点位回执的 `readBinding`，也可从 `hmi_project_data_query` 的 `device_points` 取得实际段、偏移、类型和长度。在 `hmi_change_apply` 中提交读方向的 `binding.set`。同批放图时以 `tempRef` 标识新图，已存控件使用实际 `widgetId`。通过 `hmi_workspace_inspect` 读回目标的 `readDevice`。图片读绑定驱动 `value`，运行命令与反馈独立配置。验收回退图时，用一个未登记为图片状态的测试值，并把该值纳入本地模拟范围。详见[点位绑定工作流](../devices/device-point-binding-workflow.md)。

## 容器液位选型

内置 DSH 按下表匹配结构，用 `hmi_picture_query` 核对短名。

| 构型 | 系统图库短名 |
|---|---|
| 顶驱搅拌罐 | `top_drive_mixing_tank_pipe_legs_variable_level_base.svg` |
| 夹套搅拌釜 | `jacketed_mixing_vessel_metal.svg` |
| 锥底发酵罐 | `cone_bottom_fermentation_tank_braced_pipe_legs_variable_level_base.svg` |
| 循环罐撬装系统 | `inline_recirculation_tank_process_skid_variable_level_base.svg` |
| 锥顶立式储罐 | `cone_roof_liquid_tank_full_base_side_ladder_variable_level_base.svg` |
| 移动配料罐 | `mobile_batching_tank_curved_tube_caster_frame_variable_level_base.svg` |
| 双层保温罐 | `11_insulated_double_metal.svg` |
| 立式压力罐 | `22_vertical_pressure_metal.svg` |
| 穹顶储罐 | `20_dome_roof_metal.svg` |
| 卧式压力罐 | `03_horizontal_saddle_metal.svg` |
| 方形料斗 | `12_square_hopper_section.svg` |
| 螺旋混合槽 | `14_u_trough_metal.svg` |
| 锥底料罐 | `cone_bottom_vessel_metal.svg` |
| IBC 吨桶 | `15_ibc_section.svg` |

仅用其中的短名查询当前系统图库，预设、量程和可用性以实际返回为准。文件模式可用 `authoring_context.py --tasks choose-or-replace-picture --picture-query 顶驱搅拌罐 夹套搅拌釜`。用户指定的图片、构型或原有绑定优先。不匹配时按具体需求继续查，不能用相似但结构不同的容器代替。

新建罐、釜、槽、料斗时优先在系统图库 `03_容器` 下按构型找动态 SVG。先匹配设备结构和介质，再选液面清晰、附件完整的金属或剖面款。用“顶驱搅拌罐”“锥底发酵罐”等具体名称，或按实际目录 ID 浏览“工艺容器构型与支承”“封闭罐体与封头”“其他容器类型”。笼统搜“储罐”可能只返回原生容器，搜“反应釜”也可能只返回静态 PNG。此时继续查具体构型或精确短名，不直接采用首项。

- 对返回 `picture` 的单张动态 SVG，保留完整预设，确认 `value` 驱动液面。按该图量程设置 `props.value` 和读绑定。若声明 0–100，以 20、80 两档对照液面，不再除以 100，不把 `maximum` 搬到图片控件。未声明范围时核对参数和实图，不凭扩展名猜测。液位高度百分比与体积百分比须按罐形与标定关系区分。
- 用户指定、原工程已有、确需原生功能或没有合适的动态 SVG 时，才选 `component.container` 专用预设。短名以 `.svg` 结尾也可能属于这一类，不能把该预设改写成普通图片。

图库回执推荐 `widgetType:"container"` 时，保留这个原生控件类型并复制整项 `placementSelection`，再用同一 `tempRef` 绑定液位。该原生控件用 `value / maximum` 计算液位高度。百分比点位使用 `maximum:100`，图内 0–1 参数由原生容器换算。容器的图片状态值只用于识别图库素材，液位初值和运行点位使用控件的工程量。

对比实测与目标等多列数据时，优先选择能同时看清各系列的折线图。预览时让实测值分别低于、高于目标并相交，确认两条线都能辨认。重叠面积图可能遮住较低的数值。

验收 `ui:setJsonValue` 和 `ui:setHelpValue` 时，先检查写入返回值，再分别只改一列，对照更新前后的实际绘制。图表图片的 `ui:get(cid)` 可能只返回图库短名，不能用它证明表格已生效。纵轴自动缩放时，保持原值的另一条线也可能移动。保留输入数据和前后截图，复位后再核对一次。

以下是已选两态图的初值差量，保留原生字符串类型及完整预设。单图连续值按当前 schema 和模板尺度填写，例如经过核实的 0–1 行程可设 `0.37`。

```json
{"kind":"widget.setProperties","pageId":"home","widgetId":"actual_picture_cid","properties":{"value":"1"}}
```

## SVG 公开参数与动态源稿

SVG 根节点只放一个直接子节点 `<metadata id="tn-config">`。内容为 UTF-8 JSON，顶层只含 `schemaVersion`、`assetId`、`parameters`。`schemaVersion` 用数字 1，`assetId` 用素材稳定 ID。每个参数写 `name/type/default`。数值默认值用有限数，若定义 `range:[min,max]`，默认值在范围内。枚举用 `enum:[{"value":...}]`，值唯一，默认值与其中一项的值和类型对应。

| 公开字段 | 类型与约定 |
| --- | --- |
| `data-tn-main-color`、`data-tn-ext-color` | `color`，分别连接经验证的绘制目标或角色。独立的第二着色区才声明扩展色。 |
| `value` | `number` 或 `enum`。明确值域、单位和端点行为。多态图外层选择值与图内实例参数各自保存。 |
| `value_ext` | `number`。例如新式仪表用它覆盖量程上限，且上限需大于下限。多过程量用表格图或原生多系列图。 |
| `visual_value` | `enum`，仅含 0、1，默认 1。当前公共渲染将已声明值置为 1，按读数可见设计。 |
| `tn-text` | `text`。允许保存显式空字符串，显示与回退按模板实测。 |

公开参数定义保持稳定。设计器保存在实例的 `svgParameters`、`svgEnabled`，沿用原生位置和类型。已核实的模板可能依靠现有节点角色或 `tn-gauge-internal` 的 `tn-gauge-bindings-v1` 执行绘制。要产生实际变化，复制模板的绘制节点、角色和白名单操作，验证 XML、参数、节点映射与缺值。只写 `tn-config` 不会让新图自己响应。

自绘动态素材通过 `hmi_resource_import` 的 `pictures[].svgContent` 入用户图库，也可用 `hmi_picture_place.authoredSvg` 导入后放置。上传保留通过原生解析的直接子级 `tn-config`、`tn-gauge-internal` 和 `tn-json-binding`，清理其他元数据。图表的 `tn-json-binding` 使用版本 1、`tableFormat:"tn-svg-table.v1"`、原生渲染器，并提供合法默认表。用 `resources[].svgDataModes` 核实入库模式，用原生点位或 Lua 改变两组实际输入，核实绘图效果。普通静态图无需数据声明，离散多帧图使用完整 `stateGroups`。

## SVG 图表多列数据和原生 chart

### 直接编辑工程文件

文件模式可执行 `python scripts/picture_data.py show <原始短名.svg>`。选定一两张系统 SVG 再读原图。按 `svgDataModes` 选择数据入口。单值读取 `svgDataContract.value` 的类型、默认值及可用量程。表格读取 `svgDataContract["json-value"]` 的渲染类型和默认列，按可编辑系列范围组织不同的实测值。SmartArt 只写已声明节点。没有声明该模式时另选素材。普通静态图片跳过此步。

可一次提交 1 到 30 项，命令为 `python scripts/picture_data.py --requests -`，标准输入使用 UTF-8。下面第二项同时检查拟写入的表。文件模式也可直接将这份输入传给安装目录的 `hmi_designer.exe --picture-data`，仅在已确认该版本支持此命令时使用。整个查询无需启动图形界面或 MCP。

```json
{"requests":[{"shortFileName":"pressure_gauge_single_pointer.svg"},{"shortFileName":"chart_pie_01_light.svg","jsonValue":"{\"columns\":[\"label\",\"value\"],\"rows\":[[\"合格\",83],[\"返工\",17]]}"}]}
```

`jsonValue` 只用于查询。写入控件仍使用下文的 `json-value`。逐项核对 `valid` 和错误原因，顶层 `success` 只表示查询执行完毕。缺少设计器、原图或未返回验证结论时，保留已知内容，将无法确认的项目一起列出。不要把 `parameters:[]` 当成静态图片的证据。

普通设备图片直接保留图库 preset，无需补绑定。单值仪表用 `props.value` 或已核实的读绑定。只有明确支持图示数据的 SVG 才设置整表。先读当前控件和图库实际预设，按保存结构选择位置。

- 单图预设只有 `props.imageSource` 时，将表格放进 `props.pic_options["json-value"]`。合并已有选项，保留原图名和其他属性。无需补造状态组。
- 有状态组时，定位目标 `imageStates[i]` 的实际 `value` 和 `imageSource`，合并到该状态的 `pic_options["json-value"]`。保留其他状态，避免运行端选中状态后覆盖根选项。
- 已有工程若只有一帧且该帧选项为空，运行时会读取根层 `pic_options`。核对该帧图源，沿用现有数据位置。多帧按实际选中的状态分别检查。
- 键名为 `json-value`，值是序列化一次的 JSON **字符串**。避免 `json_value`、直接写入 `props["json-value"]` 或将表格对象赋给选项。文件编辑只校验新增或变动的数据，完整深检覆盖现有输入。找到本地图库及支持该命令的设计器时，还会按原图检查表格与节点。检查通过后再预览并核对实际运行时的取值和绘制效果。

深检响应中的 `pictureDataNativeChecks` 按实际提交的不同图源与输入组合统计，分别列出通过、拒绝和无法验证的数量。未出现该字段表示没有送交原生读取器的输入。`nativeValidationExecuted` 说明是否完成原生整工程验证，两项证明的范围不同。

以下是已确认支持双系列的单图选项片段，实际编辑时只合并对应键。

```json
{"pic_options":{"json-value":"{\"columns\":[\"label\",\"实测\",\"目标\"],\"rows\":[[\"08:00\",12,15]]}"}}
```

### 图种与运行更新

- 图库图表先确认 SVG 根的 `data-tn-json-profile="touchnet.chart.v1"`、`data-tn-chart`（或默认数据的 `_meta.type`）、XML 转义的根 `json-value` 和 `tn-json-binding` 中的 `renderer`。保留所选模板的几何、默认数据、列、单位、系列数限制和专属绘制参数。SmartArt 按模板声明的节点 ID 和字段，流程、文本框、思维导图按其实际 profile。
- 设计器用「图示数据」编辑并保存对应图片状态的 `pic_options["json-value"]`。AI 为图库 SVG 设置初始表时，先通过 `hmi_workspace_inspect` 读回完整 `imageStates`，再用 `widget.setProperties` 的 `pageId`、`widgetId` 指向现有控件，在 `properties.imageStates` 提交完整数组。保留其他状态和选项，将数据按素材的 `svgDataContract["json-value"]` 编码为 JSON 字符串。设计器按原 SVG 校验新增或更改的数据，列数不一致等错误会在保存前返回对应状态和字段。属性 schema 未发布该选项时，使用可用的原生编辑入口，或者在 Lua 中更新运行实例。分别验证保存回读、脚本更新和点位来源。
- 运行 Lua 用 `ui:setJsonValue(cid, json)` 或 `ui:setHelpValue(cid, CSelectHelp对象)`。JSON 用 `columns` 和 `rows`。最多 32 列、256 行、64 KiB，图种可能更窄。列名唯一非空，每行与表头等宽，数值用有限数，缺测按模板和业务用 `null` 或保留上一份有效表。非法输入返回 `false` 时保留当前图面。用 `hmi_runtime_verify` 测试故意缺列时，预先在 `expect.pageError` 声明实际图表校验错误，例如 `SVG data row width does not match the columns.`。同时核对回调拒绝反馈和画面，后续合法刷新应恢复为空错误。普通 `ui:set` 和标量 `readDevice` 不会替代整表更新。
- 先明确每列的真实点位或查询字段、采样时刻、单位、质量和刷新频率。Lua 有已登记点位时用实际 `pointId`，按[点位读写](../logic/lua-action-quick-start.md)确认返回类型和错误，再把同一批观测组成整表。独立变更两列，核对各自图元和单位，覆盖空值和异常行。
- 原生实时趋势先用 `hmi_capability_query` 查询精确 `chart` 变体。支持实时采样的变体用完整 `chartBindings` 数组，每系列显式保存自己的读绑定，并配置 `realtimeSampleIntervalMs` 与 `realtimeMaxPoints`。静态数据列和历史查询以实际变体为准。

下例为支持两个系列的图库柱形/折线模板的模拟表。柱线组合要核对 `barSeries` 和两侧单位，饼/环图使用固定的 `label,value`。各图种的完整表格与 Lua 示例见[SVG 统一表格数据](../logic/svg-json-value.md)。

```json
{"columns":["label","实测","目标"],"rows":[["08:00",12,15],["08:01",14,15]]}
```

## 验收

- 保存并重开，核对实际 CID、图库引用、完整状态、初值和绑定。验证两次值变化、合法零、未知状态回退、缺测与恢复，区分保存回读与运行图面的证据。
- 数据图至少改变两个系列并分别观察，验证列宽、缺值及错误表。核对压缩入库后原图声明仍可用，工程重新打包后全部资源可解析。
- 可在模拟点位验证本文使用的动作。真实设备数据尚未接通时，标明模拟覆盖和待验证的点位或数据源。

## 区分标量、状态帧和多列数据

- 生成或配置带数据的图片、仪表、图表时，先读[图片和图表数据绑定规范](picture-data-binding.md)。图片可直接设置 `value` 或绑定标量点位。多态图按值选帧，单张参数 SVG 按模板绘制，多列数据图用 `json-value`。先核实图库原图和数据能力，再生成配置或 Lua。

- 自创新的动态图时，按画面要表现的数据，自行选 `value` 或 `json-value`。一项当前值可用 `value`，单系列的多行趋势也可用 `json-value`。按照[动态 SVG 创作和交付](dynamic-svg-authoring.md)核对来源、模板结构、脚本接口和实际绘制结果。
