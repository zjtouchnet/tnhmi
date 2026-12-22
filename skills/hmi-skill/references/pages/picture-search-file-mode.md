# 外部文件模式：系统图库查询与完整预设

## 外部文件模式：静态 C++ 工具

### 接手已有工程

先运行工程检查。短名前的 `@` 不指定图库，保留工程中的原写法。优先核对工程 `resources/hmi_picture_custom.db`，再查实际安装的系统库和用户库。文件检查的 `pictureReferenceCounts` 汇总来源，`pictureReferencesPortable` 表示引用是否都能由工程随附库或目标机的同版系统库提供。

- `userOnly` 表示当前机器可用，移交前需让设计器保存并随工程携带资源库。在没有源机器用户库的环境中复查，并重开页面确认显示。不要复制整个用户库或把绝对路径写进页面。
- `missing` 和 `conflict` 分别表示缺图、系统库与用户库同名异图。`caseMismatch` 表示文件名大小写不符合打包要求。按错误给出的页面和属性修正，保留图库登记的原始拼写。未安装图库时，`unverified` 表示仍需核对，不可声称已通过。对自定义图表，使用实际命中的库与去掉 `@` 的短名核验数据声明。

### 查找新素材

遇到 `not-found` 且有 `broaderQuery` 时，可沿用原筛选参数，把 `query` 换成建议的主体词再查一次。第二次的结果只说明找到了相近主体。逐项复核原需求里的外观和用途，未证实的条件留在待确认项。例如“有刻度的玻璃转子流量计”可按“转子流量计”查找，再确认介质、刻度和材质。按钮和旋钮要对照实际状态帧，名称与画面冲突时以画面核实外观，按工程点表核实动作。

先按设备或图形主体查找。可以保留颜色、方向和档数，例如“蓝色指示灯”“卧式储罐”。查询结果中的 `needs-review` 表示要复核外观。颜色、方向或状态数没有证据时不要自动换成其他款式。没有精确结果时，将设备主体和业务用途分别查找，保留未确认的条件。液位容器和液位计分别对应容器和仪表，数值显示优先使用原生 LCD。

第三方工具可以通过环境变量 `TN_HMI_DESIGNER_PATH` 指向本地设计器，或分别指定 `TN_HMI_PICTURE_QUERY_PATH` 和 `TN_HMI_PICTURE_DATABASE`。需要多种素材且上下文有限时，可以运行 `python scripts/picture_lookup.py batch --requests - --brief --output <工程外的新文件.json>`，标准输入使用 UTF-8，例如

```json
{"requests":[{"id":"selector","query":"四档钥匙选择开关","stateCount":4,"kind":"picture"},{"id":"graph","query":"产量柱状图","limit":2}]}
```

标准输出仅用于挑选。按请求 ID 从输出文件读取选中的完整 `preset`。整批预设过大时脚本按请求拆分，保留每组全部帧。只有 `--brief` 时，候选带 `stateGroupId` 就把它和 `shortFileName` 一起交给 `batch` 精确重取。若有多个 `stateGroupChoices`，先核对所选组，单用 `show` 可能返回另一组。无分组歧义的短名可以直接用 `show`。

同一页可在 `picture_lookup.py batch` 后指定 `--requests requests.json --brief --output picks.json --preview-dir previews`。输出文件和预览目录均须是技能目录之外的新路径。只查元数据时省略 `--preview-dir`。显式预览时，每项用 `pageChoice` 或首个候选的命中帧，重复帧共用同一张 PNG。查看 `previewImages`，按请求 ID 从完整结果取预设。预览优先使用设计器，缺少时尝试独立预览器，需复核文字和单位。分批重试时不合并各批次的系列建议。参见[同一页的设备选图](picture-search-fast-path.md#同一页的设备选图)。

也可单独传 `{"usageCategories":true}` 浏览用途，或传 `{"directoryQuery":"仪表"}` 查实际目录。按关键词继续检索时保留用途、目录和状态数筛选条件。精确重取时不传仅供关键词使用的 `usageCategory` 和 `stateCount`。要绑定数据时，按[实际 SVG 声明](picture-data-binding.md#直接编辑工程文件)查询选中图的原始短名。

默认调用 `resources/tools/hmi_picture_query.exe`，与 `resources/hmi-skill` 同级。**search、show、batch一次返回完整typed preset、注册参数和整组状态，不再调用Python读取preset。**查询不依赖Python、Qt DLL、VC运行库或模型服务；已有安装目录的查看器仅用于按需导出PNG。

技能与随包目录不包含预生成的图库单图、缩略图或合页，索引不提供本地图库PNG路径。先查数据库，再只导出选中的原短文件名；`assets/examples`中的案例效果图继续保留，仅用于学习界面布局和配色，不充当图库资源或搜索结果。独立复制技能时仍可编辑工程；图库查询需要实际数据库与C++工具，预览另需安装包已有查看器，缺少时明确报告，不静默转用Python或编造图像。

```powershell
$picTool = Join-Path (Split-Path $env:TN_HMI_DESIGNER_PATH) 'AI/resources/tools/hmi_picture_query.exe'
& $picTool search '离心泵' --limit 1
& $picTool search '设置图标' --kind icon --limit 3
& $picTool show '000_centrifugal_pump_4.svg'
& $picTool batch --requests '<工程内的 UTF-8 请求 JSON>'
```

未设置设计器路径时，从已知技能根定位同级 `../tools/hmi_picture_query.exe`，不扫描磁盘。数据库按 `--database`、`TN_HMI_PICTURE_DATABASE`、`TN_HMI_DESIGNER_PATH` 旁的 `ini/hmi_picture.db` 优先级解析；没有配置时沿工具父目录找安装库。

整页图片需求合并成一个UTF-8请求文件，一次batch。已知原名用shortFileName，不当用途反复搜索；需要比较外观才取多个候选。

```json
{"requests":[{"id":"pump","query":"离心泵","kind":"picture","limit":1},{"id":"settings","query":"设置图标","kind":"icon","limit":2},{"id":"known","shortFileName":"000_centrifugal_pump_4.svg"},{"id":"level","query":"液位容器","limit":1},{"id":"pipe","query":"管道"},{"id":"switch","query":"开关"}]}
```

- 每批1..30项；每项limit=1..5，batch默认1，单独search默认3。`--requests -`支持UTF-8 stdin，也接受UTF-8 BOM文件。
- kind 可用 any、icon 或 picture。设备图、实体按钮和仪表用 picture，只查图库候选。icon 限公共图标，any 可推荐功能控件。使用实际 `directoryId` 或 `groupKey` 约束分类，按查询结果保留完整预设。
- 用途检索只匹配bs_file的独立AI字段：ai_name、ai_subject、ai_aliases、ai_features、ai_main_color、ai_style、ai_description、ai_review_status；主体和外观条件优先，说明作为低权重细节。不要靠文件名推断含义，也不搜索旧search_info JSON。可直接描述“我要一台带支架的离心泵图片”，不用手工拆成空格关键词。缺少特征说明不能证明“没有该特征”。
- 先匹配各状态外观，再按原有family合并候选，不让五态泵占五个名额；整组状态始终返回。moreCandidates=true表示还有其它匹配，可收敛用途/分类，不枚举全库。
- 精确短名只证明资源存在，不证明它符合用途。若用途检索未命中，不能拿文档中的示例文件名反向认定设备种类；先看 ai_subject/ai_features 和 reviewRequired。描述写明“具体类型待核实”的图不能被宣称为已确认的离心泵或其它具体设备。保留原未命中结果，不修改图库含义或放宽用户硬条件来制造通过；泛化示意需求可如实标注“泵示意/类型待核实”，并把资源完整性与主体匹配分别验收。
- 普通开关和管道可能返回 `status=native-control` 和 `widgetTypes`，空 `items` 表示应继续查控件属性。普通开关用 `switch-gauge`。
- 管道优先使用原生 `pipe`，包括静态管网和带流动效果的管段。默认使用 `kind:"any"`。用 `recommendedProperties` 选择直管、弯头、三通或四通，再按 [管网规则](pipes.md) 校准方向、外框和端点。弯头的默认方向仅是起点。禁止新建 `pipeh`、`pipev`。只有明确要图片时才指定 `kind:"picture"`，历史文件名按原引用精确查询。管道泵、三通阀等仍按设备查找。
- 在 any 且未限定目录时，“液位容器”或“tank liquid level”可返回 component.container 的原生控件配置。新建液位画面优先按[容器液位选型](picture-data-binding.md#容器液位选型)用具体罐型查动态 SVG，确认量程、单位和绘制。找静态罐图时使用 picture 和罐体主体词。

查询数量上限不是性能保证。新界面先查少数实际用途，每项默认1个候选；未命中表示这个检索词没有结果，不等于工具故障。可针对同一用途补一个准确英文关键词或已知分类，不扩散成十几个近义词反复搜索。已有完整preset直接复用；没有合适专用图时说明缺口，使用语义正确的原生控件，不用泵等无关素材代替充电桩。`success:false/error:interrupted` 是本次查询被中断，不能读取缺失的results当成功；先减少本次批次/候选或改用已知原名精确查询，不增加超时、不绕过边界。工具确实不可用与正常not-found分别报告。

### Windows PowerShell接收UTF-8 JSON

C++工具stdout是UTF-8 JSON。Windows PowerShell 5.1默认编码与原生命令输出可能不一致；`>`默认落盘也不保证UTF-8。先在**当前命令进程**设置编码，再调用和解析，不改系统编码，不把stderr、格式化表格或诊断文字合入JSON。无需Python解析图库：

```powershell
$utf8 = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = $utf8
$OutputEncoding = $utf8
$response = & $picTool show '<已知原短文件名>'
$queryExit = $LASTEXITCODE
if ($queryExit -ne 0) { throw ('图库查询失败：' + ($response -join "`n")) }
$json = $response -join "`n"
# 本轮需要复用时，在同一次命令中保存；目录须已确认属于当前工程。
$cachePath = '<当前工程已有.tn-ai目录的绝对路径>/<本轮用途>.json'
[System.IO.File]::WriteAllText($cachePath, $json, $utf8)
$result = $json | ConvertFrom-Json
if (-not $result.success) { throw '图库未返回成功结果' }
$item = $result.results[0].items[0]
```

无需保存时省略cachePath和WriteAllText两行。需要复用时，先在当前工程已有`.tn-ai`目录按UTF-8保存本次原始JSON，再解析同一个$json；不要先show显示结果、随后为了保存又执行第二次show。不另存到宿主TEMP或技能目录；读取时兼容是否带BOM。解析错误先保留原始输出并区分编码、混入stderr、工具失败，不因JSON未解析就重复扩大图库搜索。原短文件名、typed preset及全部状态仍原样保留。

### 同一帧属于多个状态组

下面演示只有原短名时如何选择两态组。沿用上面的 `$picTool` 和 UTF-8 设置。已有候选时直接取其短名和选中的组 ID，跳过 `show`。完整结果的组 ID 在 `stateGroup.groupId`，简表在 `stateGroupId`。同一帧在不同组中的值可能不同，按组内实际值核对。

```powershell
$name = 'start_button_wide_flat_outline_state_2.svg'
$first = & $picTool show $name | ConvertFrom-Json
if (-not $first.success -or $first.results[0].status -ne 'matched') { throw '原图未命中' }
$choices = @($first.results[0].items[0].stateGroupChoices | Where-Object { $_.stateCount -eq 2 })
if ($choices.Count -ne 1) { throw '请先核实所需的状态组' }
$request = @{shortFileName=$name; stateGroupId=$choices[0].stateGroupId}
$result = @{requests=@($request)} | ConvertTo-Json -Compress -Depth 4 | & $picTool batch --requests - | ConvertFrom-Json
if (-not $result.success -or $result.results[0].status -ne 'matched') { throw '状态组未命中' }
$item = $result.results[0].items[0]
if ($item.stateGroup.groupId -cne $request.stateGroupId -or $item.preset.imageStates.Count -ne 2) { throw '状态组不一致' }
$item.preset.imageStates | Where-Object { $_.imageSource -ceq $name } | Select-Object value,imageSource
```

本例输出用于核对该帧的值，放置时保留完整的 `$item.preset`。指定组未命中时保留为待确认项，不去掉组 ID 重试。

## 返回键与直接应用

C++ 工具的三个查询命令都使用 `results[].items[]`。已取得选中组的完整预设时直接复用。Python 转发脚本的完整输出按命令区分，`batch` 返回整批，`search` 返回单项结果行，`show` 直接返回图片对象。

| 字段 | 用途 |
| --- | --- |
| shortFileName | 命中的原始短文件名，精确查询非默认状态时仍保留该状态原名 |
| picture | 资源的原始family名，通常为默认状态文件，不是AI改名 |
| matchedSource / matchedState | CLI 关键词检索命中的具体状态文件与原状态值。精确短名查询没有这两个字段，多态图在所选组的 `preset.imageStates` 中按 `imageSource == shortFileName` 找对应 `value`，保留原类型。MCP 的 matchedState 为原状态对象 |
| matchReasons / aiReviewStatus | 实际命中的主体/特征和外观核实状态；needs-confirmation不能当作已核实的工艺含义 |
| recommendedWidgetType | picture/button/container等实际控件类型 |
| preset | 完整合并到控件props的原生配置，不包含控件ID、几何、动作或绑定 |
| states | 登记的状态值、文件名、默认标记 |
| stateGroup.states | 整组imageSource/value/isDefault/useImage/color及每个状态自己的pic_options |
| parameters | 参数名、注册类型、原始默认值及完整枚举/范围信息 |
| preferredSize | 参考插入尺寸，实际几何仍写控件顶层 |
| presetComplete / presetReadRequired | 正常图片结果分别true/false，不需再次检索 |
| presetSource | 登记状态组为 `hmi_picture.registered_state_group`，其他资源为 `hmi_picture.resource_metadata`，未包装单图使用原生单图回退规则 |
| previewArguments | 本工具导出选中原名PNG的参数，替换绝对输出路径占位符 |

matched表示找到完整登记配置，不证明外观符合意图或编号等于PLC状态；reviewRequired=true时核对用途/必要预览。not-found不得编造资源名。状态文件缺失、值重复、损坏/超大头信息或参数非法时返回success=false/error、退出码1，不能把半组配置当成功。已有工程引用不要因搜索未命中就擅自删除或改名。

把选中 `items[].preset` **完整合并**到目标控件props，并采用/保留对应类型。替换图片不重建ID、几何、读写绑定、动作或Lua。只改某一状态时保留原数组其余项；明确更换整套资源时采用目标资源整组状态，不按旧状态数截断。picture和所有imageSource仍为原短文件名，不写预览路径、assets路径、URL或AI搜索别名。

`insertDefaultSize`是插入尺寸提示，不是既有控件的运行配置；替换时按原生buildReplacementPropertyChanges规则不从新preset复制此提示，仍保留原顶层几何，不把缺少这个提示误判成状态组不完整。

### 单态与多态互换不能只深合并

当前原生`CommonPictureCatalog::buildReplacementPropertyChanges`同时返回属性变化与移除项。图片组件换整套资源时，先按真实目标preset更新，再移除旧图片归属但目标没有的字段：`pic_lib/pic_category/pic_group/pic_options/imageSource/iconSource/imageStates/value`，以及由旧图库组实际声明的参数键。只清已确认属于该图片配置的键，不把其它控件业务参数或未知字段一起删掉；专属按钮的状态数量等仍按其契约。

- 单图表示资源/有效状态数量，不规定字段形状。`recommendedWidgetType:picture` 的单图preset仍可带`value:"0"`及一项`imageStates`；必须保留并整体替换数组，不能因为“单图”就改成自己猜的顶层imageSource，否则可能只显示“未选择图片”。以本次返回的类型和完整preset为准。
- 只有真实目标preset确实仅提供`fitMode/imageSource`、且目标控件schema支持该结构时，才移除旧imageStates/value；不能用单图分类推断目标缺少哪些字段。图片控件正常补入的空text、showText=false、默认textStyle不是原资源丢失，完整性检查应逐一保留preset已有资源字段与类型，不以新增合法默认字段判失败。
- 真实多态preset可能只有完整imageStates/value而没有顶层imageSource；保留整组、状态值类型和参数，清旧单图来源，不另造每态文件名。
- 沿用原非空fitMode和原顶层几何，不应用insertDefaultSize重排已存在控件。ID、绑定、交互和Lua不随图片替换重建。
- 现有page_builder的props更新是合并，不提供通用删键。需要清除互斥字段时用唯一widgetId上下文直接编辑该控件原生props，不能以null冒充删除、编造unset/delete参数，或仅合并后声称完成。只改一个状态时不清其它状态。

这些规则依据原生替换函数；查询成功只证明当前库给出该preset。仍需核对目标实际显示，外观与业务/PLC状态含义分别验收。

同一页可能有多个控件复用相同preset，不能只拿重复的props/imageStates文本做edit定位。已有编辑helper时，先按真实widgetId做inspect取得页面hash，再用一次update的changes合并目标完整preset及相关标题，规则见[批量修改](page-builder.md)；不传触发再查图库的picture辅助键。直接编辑时使用含唯一widgetId的准确上下文，不用replaceAll。重复匹配被拒后只重新定位目标，不能重查已成功的图库、修改对照控件或重写整页。

若使用page_builder且已取得preset，把整份preset放入该控件props，不再填写触发重复图库查询的picture辅助键。没有Python时可按真实ID直接编辑原生.tui；图片查询/预设读取本身完全不依赖这些编辑脚本。

容器外层phase是数字、showTop/showAccessories是布尔；value/wallThickness按原生规则从0..1转换为百分数。内层pic_options仍保留注册字符串，不机械全部改为数字/布尔。两态图片保留原生hoverDarken=true。状态号/颜色不证明运行、停止、故障含义；formalStateBindingAllowed也不表示已确认PLC语义。

没有状态登记的普通用户图片只返回原生单图preset和单图状态说明，不按文件名后缀猜多态组。AI用途排序只读bs_file的8个ai_*字段；显示名和用途分别读picture_display_name及换行分隔的picture_usages，不再解析旧search_info。普通名称搜索和界面交互保持原有行为。技能不复制图库内容索引，匹配规则和数据均以当前 C++ 工具及实际库为准。用户明确要求多态图片初始显示命中外观时，用所选组中核实过的帧值设置初值，保留整组 imageStates。不要据此猜 PLC 地址或运行、故障定义。

## 只导出本次需要看的PNG

```powershell
& $picTool preview '000_centrifugal_pump_4.svg' --output '<工程内已有目录的绝对路径>/pump-state4.png' --width 256 --height 192
```

默认预览使用安装目录的 `common_picture_viewer.exe`。旧查看器读取资源失败（退出码 3）且还没有创建输出时，工具会用同目录 `hmi_designer.exe` 的离屏导图入口重试一次，继续使用同一个数据库和原始短名。显式指定 `--viewer` 时只用指定程序。可请求 32..2048 像素的 PNG，默认 256×192。设计器回退按原比例适配，长边最多 1024 像素，以回执中的实际宽高为准。使用已有目录下新的绝对路径，已有文件不会覆盖。预览失败不代表可以替换旧工程的图片引用。

批量检索先用 `--brief` 查看 `assetHints`、`reviewRequired` 和 `stateGroupChoices`。这些是选型提示，不写入工程，不把默认配色或量程当作 PLC 定义。需要放置时读取完整 preset。同一帧存在多个组时，使用选中的 `stateGroupId` 和 `shortFileName` 在 batch 中精确复查。旧版工具没有这些提示时，继续核对原生预设与实际 SVG。

对动态素材，核对 `assetHints.renderChecked`、`noPixelChange`、`invalidJsonDefault` 及 `sameFrameAppearance`。未验证的参数、数据契约或无法区分的帧不能直接承诺可用。若存在 `requiresColorChange`，说明需要另行改色并预览各状态。字段含义见[快速查图](picture-search-fast-path.md)。

搜索只查有界元数据；完整preset仅按候选原名读各状态的12字节前缀和最多64 KiB登记JSON，不读/解压图像载荷、不导出全库、不修改数据库。整批共用只读SQLite快照和状态头缓存，最多5秒；完整JSON最多256 KiB，超限报错并提示减少候选/批次，**不截断状态或配置**。metadataHeaderReads/blobReads统计头信息读取，imagePayloadReads=0区分其与图像解压。

选中预览读一次，不反复复制、改名、裁切同图增加上下文。最终页面需用已提供的--export-ui-image导出受影响页核对布局；素材预览不能代替页面视觉、运行或PLC验收。

需要按钮切换图片状态时，先选实际多态 preset，直接按 [图片状态的Lua入口](property-svg-state-media.md#lua-按钮切换已有图片状态)
使用已有 `ui:get/ui:set` 和真实 `imageStates[].value`；不要因找“下一状态”方法而搜索全部 catalogs。
查询已返回完整 preset 时直接复用，不再为取得同一 preset 调用 show。需要机器落盘的计划时用同一有界 C++ 查询保存输出，
不能把重复查询或全库 grep 当成生成配置的必经步骤。

## 设计器连接模式与兼容命令

内部助手继续调用真实hmi_picture_query，不是本EXE，也不运行Python：完整配置在queries[].items[].preset，原名在shortFileName/picture；显式shortFileNames在exactMatches[]，未找到必须found=false。已有原名可合并请求hmi_context_prepare：

```json
{"task":"配置顶驱搅拌罐液位","widgetTypes":["picture"],"pictureShortFileNames":["top_drive_mixing_tank_pipe_legs_variable_level_base.svg"]}
```

内部native-control返回后继续查控件schema；MCP不使用外部CLI的results布局或Python分组补查。旧版 Python 命令只转发到同一实时 C++ 查询；技能不保留图片清单或静态检索兜底，不自动安装 Python。查询不可用与正常未命中分别报告。四套图标的登记信息、完整目录和旧合法引用继续保留，Material不用于新生成。
