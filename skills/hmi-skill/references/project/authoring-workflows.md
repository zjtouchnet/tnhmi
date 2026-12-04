# 历史工作流兼容参考

> DEPRECATED 入口：当前任务从 [SKILL.md](../../SKILL.md) 分流到[设计器连接模式](designer-connected.md)或[外部文件模式](external-file-mode.md)。本页保留旧引用和历史文件契约，不作为当前操作顺序或默认必读；下方 CLI 仅在明确授权的文件模式中按需参考，完整旧上下文对应 `--detail full`。

## 先确定执行模式

- **设计器连接模式**：可信 `hmi_context.executionMode` 为 `designer-connected` 时，先查询实际能力和本轮目标，再通过 `hmi_change_prepare` / 宿主受控提交执行工程修改。不要调用 Shell、Python 文件编辑器或旧 `designer.*` 工具绕过 MCP。普通可撤销修改由宿主自动处理；危险操作必须针对精确计划另行确认，模型不能生成批准或宿主就绪 token。
- **外部文件模式**：明确授权直接编辑所选工程的入口，使用本技能已有的原生文件契约、模板、脚本和版本保护流程。它不是另一套 DSH，也不是连接中断的降级；插件的只读查询不授予文件写入权限。

两种模式共享相同 `.tnp/.tui/.lua`、控件、Common Pic 原名和 Lua 接口契约，但不能混用写入通道。MCP 返回的实际能力与版本优先于静态快照；未注册的发现、部署、真实设备或外部写入能力必须明确报告缺口，不能伪造执行结果。设计器三个入口绑定同一工程，按工程/脚本/事件保留各自会话，历史与附件不因上下文压缩而删除。

连接模式的工具路由、精确参数、权限、批量和恢复说明见 [MCP 工程入口](../../references/mcp/index.md)。读取正文直接用[技能正文读取示例](../../references/mcp/index.md#技能正文读取示例)，`maxBytes` 在请求顶层，续读原样回传完整 `nextRequest`（旧 `files[]/nextRead` 仍兼容）。先取当前实际 schema，不照抄过期工具参数或令牌示例。

内部修改先按精确 kind 查询参数，例如 `hmi_capability_query{"operation":"page.create"}`；返回的是 `hmi_change_prepare.changes[]` 单项 schema，不是可直接调用的工具。新页面可与该页普通控件合批；`page.create` 必填 `pageId/displayName/width/height`，没有 `geometry/properties`，控件位置尺寸才用 `geometry`。只创建本轮请求的行为。新控件间的事件或管道引用先批量创建取得真实 widgetId，再以最新 revision/新 operationId 合批补引用；tempRef 不是 `control.update.target` 或 `peer_id`。失败未写项仍需完成，已提交对象不可重建；修正被拒参数后换 operationId。详见 [类型化差量](../../references/mcp/typed-changes.md)。

`page.create` 自动保存同名的空 Lua；“保存页面及同名 Lua”不等于要求添加脚本。静态页面不要附加仅含说明注释的 `script.patch`。需要脚本行为时，已有页只能使用 `hmi_script_read` 对该目标页返回的原始文件 hash，不能借用首页或其它页的 hash；同批创建的新页首次 patch 使用空文件 SHA-256，详见 [新页脚本基线](../../references/mcp/typed-changes.md#新页脚本基线)。

工程级配置 `project.set.path` 从选定的 `section` 内部开始，数组下标用 JSON 数字，不重复 section 名、不用配方/记录名称代替下标。具体路径和最小差量见 [工程级字段路径](../../references/mcp/typed-changes.md#工程级字段路径section-relative)。

内部新增 BCG 图表时，查询 `variantKey` 只取资料，不会替创建操作选择变体：例如折线图必须在 `widget.add.properties` 同时写字面键 `"bcg.commandKey":"line-chart"`，才能使用所选变体的轴、图例和数据字段。批量请求顶层与 `changes[]` 是不同 schema；`dependsOn` 只放在单条 change，控件友好名称用该新增 change 的 `displayName`，不放在整批请求顶层。直接参照 [最小差量与图表例子](../../references/mcp/typed-changes.md)。

编写控件 Lua 事件先读 [页面事件连接](../../references/logic/lua-events.md)，不要仅查 `ui:set` 的签名。自动点击函数名是 `onClick` **直接拼接实际 widgetId**：ID=`button_demo` 时为 `onClickbutton_demo`，不是 `onClick_button_demo`。内部 `hmi_script_read` 如返回 `expectedButtonClickHandlers`，直接采用对应的精确函数名；其它函数名需显式注册。Lua 语法或保存通过不代表事件已连接，需检查绑定方式并按实际执行结果报告。

仅查一个图表/仪表预设时，用 `hmi_capability_query{"widgetType":"chart","variantKey":"line-chart"}` 并省略 `domain`。`variantKey` 不会缩小显式 `domain:"full"`；full 会额外返回完整 Interaction V2 资料。只有当前任务确实需要这些完整资料时才请求它，不为查单个外观预设加载全部动作说明；完整功能与原始收据仍保留，可按需查询。

内部任务已给出 Common Pic 短文件名时，用 `hmi_context_prepare.pictureShortFileNames[]`（或 `hmi_picture_query.shortFileNames[]`）精确读取原生 preset；`pictureQueries[]/queries[]` 只搜索精选用途，返回 not-found 不代表该原生文件不存在。使用原生状态图预设时，保留返回的完整 `imageStates` 数组及各项原名、`value/isDefault/useImage/pic_options`；“显示默认状态”只选择 preset 的当前 `value`，不是把其余状态删掉。属性按本轮 schema 写入，`insertDefaultSize` 是插入尺寸提示，不是控件可写属性。不要反复换关键词查同一个文件，也不要据此要求用户改名；批量示例见 [选图快路径](../../references/pages/picture-search-fast-path.md)。

下文文件脚本快路径适用于外部/离线模式。内部模式的提交、源检查、页面预览和宿主刷新是不同证据；按实际工具能力请求检查与预览，不能假定每次提交都会自动导图，更不能把“文件提交成功”当成“视觉合格、运行端或 PLC 验证通过”。

以文件工程方式工作，类似开发 React 项目，但产物使用 TN HMI 原生格式，不使用 JSX/HTML。AI 只需要本技能目录与文件读写能力；生成和编辑不要求设计器、运行器、插件 DLL、在线目录查询或 MCP。Python 3 标准库脚本提供可选的初始化与检查；无 Python 时也可直接复制模板、编辑文件。

## 首次执行的默认快路径

先确定**本轮允许修改的对象/文件/字段**。用户只要求命名或外观时，不顺带改脚本、表格字段、地址、动作或测试断言；提到“下一轮、之后、计划”不是当前实施授权。即使以后会需要，也先保持本轮未请求文件不变。具体引用和增量保护见 `references/project/editing.md`。

用户要求新增一个界面/页面、没有指定覆盖现有页面时，在当前工程新增独立页面并保留旧页面、旧首页与其内容；“当前工程”不等于“把新界面堆在当前页”。只有明确向现有页新增控件或修改指定页时才编辑该页。检查真实页面树和内容后确定目标；不删除旧控件来迁就新布局，目标确有歧义时再问。

新增界面或明显改变布局、图表、表格、图片时，内部模式通过 `hmi_ui_preview` 取得对应当前源 revision 的页面图并实际查看；外部模式用下面的前置导图命令。核对标题、可读性、非装饰控件遮挡、量程/单位、图表类型与数据、表格列与内容，发现问题继续修改后再看新图。源检查通过、PNG成功生成或控件数量正确都不能替代这些判断；不能在删除失败配置、退回默认示例后仍称完整需求已完成。视觉输入不可用时明确保留未验收项。

视觉修复仍须保留用户明确指定的坐标、尺寸、列宽、标题和数据。先调整用户未固定的字体、单位或显示选项；无法在这些约束内做到可读时，说明具体冲突并请求调整，不能擅自改大列宽或控件来消除裁切。每次修复后同时核对原需求中的精确值和新页面图，不能只看“更好看”。见 [明确约束下的视觉修复](../../references/pages/creation-fast-path.md#明确约束下的视觉修复)。

多区域监控页先分配设备流程、数值、趋势和表格各自的矩形区域，再批量创建；后续补区时同时检查旧控件的完整占位，不能只按已填数据的行数判断表格底部空白可用。`grid` 的整个 `width/height` 都会绘制，覆盖其空白区也可能遮挡；`chart` 的标题、坐标轴和图例需要自己的空间。管道可以连接设备图片，但不应穿过数值、按钮或表格。修复布局优先保持 ID，合批调整相关几何，不删业务内容来消除重叠。具体操作见 [快速创建](../../references/pages/creation-fast-path.md)。

修正已有混合量纲趋势时，所有原系列和各自的全部时间点/数值仍须在修正后的图表中保留；不能将原三系列图直接改成单压力图，也不能用数值面板替代被删掉的趋势。按 [拆分趋势的数据保留规则](../../references/pages/property-charts-gauges.md#拆分已有趋势时保留全部原数据) 重新分配系列与空间。

内部任务要求原生构建时，可以把 `validation.build:true` 放在本轮实际需要的修改计划里。工程已无修改需要时，查询当前能力；若公开安全两阶段 `hmi_project_build`，直接以精确 revision 请求构建准备，宿主检查与提交由应用负责。不要为触发构建新增标签、改显示名称或提交同值属性。旧版本没有该模型可用工具时如实报告缺口，不能伪造修改或构建成功。参数和失败对账见 [构建与恢复](../../references/mcp/recovery-and-batching.md#独立原生构建)。

同一文件的多处修改合并到一个 `page_builder.py update` / `json_delta.py` 计划；不要在一个模型响应里并发多个 edit 改同一文件。不同文件可并行。同文件出现 “File changed after permission approval” 是旧内容保护，不是会话丢失；重读真实文件后形成新的单次差量，不重放旧快照或关闭保护。复杂新增/修复按页面或独立功能分阶段，每阶段先落盘并检查，避免把准备资料、全部控件、翻译和视觉修复都堆在一次有界工具预算里。

最终回复保持简明：工程/页面位置、关键修改、实际检查结果、具体未验证项即可；详尽证据留在工程内报告。不要复述所有默认属性、工具输出或附带大段“逐像素验收”叙述。语言遵循设计器传入的当前语言，未传入时跟随用户语言。

看图采用“一张选图合页（仅需要比较时）+ 本次最终页面图”。不重复复制/重命名/裁切旧图来试读，不生成颜色探针；如果视觉输入不可见就如实报告具体未确认项，不用像素程序冒充完整视觉复核，也不无证据归因于应用串图。

设计器只通过本技能明确的前置命令行调用。**禁止执行设计器 --help、--version、无参数或猜测的开关**，它们可能进入普通GUI。导图优先 `hmi.py preview <page.tui> --output <工程>/.tn-ai/preview`（读取 TN_HMI_DESIGNER_PATH），它等待进程退出、使用全新输出目录并返回真实退出码/PNG路径/hash。不要用 PowerShell直接 `&` 后立刻读旧PNG；主窗口无需启动。

Windows 工具名 `bash` 不保证 GNU shell/命令可用；读取/搜索/目录发现用本轮实际开放的宿主 `read/grep/glob` 工具，不在命令里假设有 `ls/grep/head/sed`。宿主权限可能隐藏搜索工具：未列出的工具不要调用，明确返回 unavailable 后不重复调用；改读已知目录入口，或在本轮允许执行技能助手时一次获取 `authoring_context.py` 的相关资料，不因此修改宿主权限。只查一个已知 Lua 方法时，直接 `python <技能绝对目录>/scripts/lua_api.py ui:getGrid --max-examples 1`（替换为本轮真实方法）；对象/表格生命周期见 `references/logic/lua-objects-and-tables.md`。不要猜 `lua-api.md` 文件名、扫描整个技能库或重复读取已返回的同一资料；返回具体缺失/矛盾时再定向补查。

页面翻译用 `scripts/translations.py <page.tui> --expected-sha256 <实际hash> --input <UTF-8条目JSON>` 合并并自动编码；不要手抄、截断或拷贝长 Base64。损坏旧表默认拒绝，获准修复才用有原页备份的 `--replace-invalid`。完整输入与合并规则见 `references/pages/text-and-translation.md`。

有 Python 时，先用 `scripts/authoring_context.py --tasks <任务索引中本轮所需ID> --output <当前工程绝对路径>/.tn-ai/context` 取得本轮完整必读内容。普通新页面任务ID用 `create-basic-project add-control choose-or-replace-picture`；修改用 `modify-existing-project` 再追加确有需要的功能ID。修改已有控件的属性或几何时，同次追加 `modify-control`，它已提供 page_builder 的 update 契约；没有新增控件就不为获取这份文档再查询 `add-control`。图片请求、精确控件类型、Lua方法可以同次通过 --pictures/--controls/--lua 传入。直接各读一次返回的 mustReadParts Markdown，**不要拆成更多文件，不要随后重复读原文**。本命令已满足下述对应文档的阅读要求。

普通页面优先 `hmi.py init` 复制模板，再用 `page_builder.py update` 写小的布局/属性差量；新页面则用 create。脚本完整补齐真实默认值，不必手抄几十份 props。多业务工程可先读 `assets/examples/pump-station-business/README.md`，按匹配程度使用该模板，再按用户参数修改。功能全集与精确属性仍按下述分层目录查询；模板不匹配或行为缺失时继续相应专题，不为了减少交互省略功能。

新建首先保存真实工程骨架。尚不存在的目标目录用 `hmi.py init <新目录>`；DSH 已创建的空工作区用 `hmi.py init <当前工作区> --into-workspace`，该模式也允许已有 `.tn-ai/.git` 元数据并原样保留。任何已有工程或其它用户文件仍拒绝初始化，转增量编辑。不要因为前一步生成了 `.tn-ai/context` 就反复调用普通 init 或删除工作区。

用户明确要求纯静态展示、无点位/动作/报警/写入时，用 starter 和本轮页面类型的上下文；不要因画了泵或水箱就读取整套业务模板、配方、PID 和设备资料。先建立真实 `.tnp` 与页面骨架，再批量补控件并检查，不能把全部工具预算花在读示例或 todolist 上。一个任务含多页时可按页面分批写入，不手抄成千行完整默认 props。

普通泵站页面的可直接执行查询（`<工程>`替换成当前工程绝对目录）：

```text
python scripts/authoring_context.py --tasks create-basic-project add-control choose-or-replace-picture --controls label lcd switch-gauge pipe picture --picture-query "离心泵" "设置图标" --output <工程>/.tn-ai/context
```

`--controls` 必须是精确类型。新增只读数值显示默认用 `lcd`，用户明确指定的类型或现有控件继续沿用。普通数据表格用 `grid`。`--picture-query` 直接接搜索文字。`--pictures` 只接受已经存在的 requests JSON 文件路径。查询失败先看 stdout 的 `queryErrors`，复用已生成资料，只补查缺项。其它用途按任务索引选择对应类型。

## 入口与分工

完整层级与字段检索方式先看 [分层目录](../../references/project/catalog-navigation.md)，覆盖范围和验证边界见 [覆盖清单](../../references/project/coverage.md)。资料按功能拆分，不以一份大文档或默认 schema 代替全部配置。

1. 先读 [需求判定](../../references/project/requirements-intake.md)，把高风险缺失项标为必须由用户确认，不能用示例或常识补猜。
2. 新建再读 [工程清单](../../references/project/manifest.md)，运行 `scripts/hmi.py init <新目录> --template <精确模板名>` 直接复制随包完整工程（`list-templates` 列出可用模板，默认 starter）。业务演示参数必须按用户需求调整，不能直接充当生产配置。
3. 修改已有工程先读 [增量编辑](../../references/project/editing.md)，以实际文件为基础保留未知字段和稳定 ID。
4. 按 [任务索引](../../catalogs/task-index.json) 只加载相关参考和目录项，直接产出最终 `.tnp/.tui/.lua/JSON`。
5. 修改后先运行 `python scripts/hmi.py check <project.tnp>`；检查失败时先修源文件，不要进入昂贵的原生渲染，也不要用临时控件绕过错误。
6. 有设计器且离线检查通过时，使用 [命令行验证](../../references/verification/designer-cli.md) 导出一次目标页面，再用图片读取工具实际查看 PNG；不要只根据 JSON 成功状态判断视觉合格。

## 普通模型的快速分流

- 新建多功能工程优先使用 [单次上下文](../../references/project/batched-authoring.md)：`scripts/authoring_context.py --tasks ... --controls ... --pictures ... --lua ...` 一次取回本轮完整必要文档和配置。不要逐文件重复读取。已知信息充分就先写出可检查的真实工程，再针对具体缺失或错误补查；不要长期只做背景研究。
- 页面尺寸不等于 HMI 型号。新建的 `settings.site.hmi_model` 只取设置目录中的真实选项或模板合法值；用户指定尺寸另写页面 `pageWidth/pageHeight`，不能按尺寸编造型号。具体见 `references/logic/system-and-hmi.md`。
- 内置 `local_hmi` 是固定设备0，不是 PLC 插件型号。直接用 starter 本地设备，或 `catalog.py devices show local_hmi`，见 `references/devices/local-hmi.md`。Lua精确名称用 `ui:read/ui:set/ui:setClickEvent/ui:setValueChangeEvent`，不要用裸方法名搜索。
- 批量创建控件优先用 [原生页面差量生成](../../references/pages/page-builder.md) 的 `scripts/page_builder.py`：模型只写布局和所需属性差量，脚本自动完整合并真实控件默认值和原名图片预设，避免逐控件长篇抄 props。已有页面使用 hash 守卫的 update，保留未请求字段和ID；不能为了重建删除旧页面。
- 视频/推理请求先读 [真实媒体控件与安全静态配置](../../references/pages/property-inference-video.md)。不播放、不推理不等于不用真实控件；创建 `video` / `inference`，不要生成描述其属性的普通表单来代替请求。

- 已有工程的单页/单控件小改动只读取目标 `.tnp`、目标 `.tui` 和对应专题，不要扫描整个技能包或重复读取无关目录。修改集完成后按“离线检查 → 一次导出 → 一次图片复核”闭环。
- 纯图库查询、换图或只读任务先复用目标图库，不擅自创作。整体视觉设计或新页面需要新素材时，可按实际能力设计或导入静态图、多状态图和GIF，无需用户再逐项说“生成图片”；使用[设计与入库](../pages/ai-image-authoring.md)的受控入口。预览文件或工程 `assets/` 路径不能直接当图库引用。
- Common Pic 页面背景直接写 `backgroundFillType: "image"` 与已登记的短文件名 `backgroundImage: "<basename.ext>"`；设计器和运行器都通过图片库解析它。不要把它改成全屏 `picture` 控件，也不要因为一次导出失败就推断字段不支持；先检查短文件名、图片库版本和导出日志。
- 需要视觉确认 Common Pic 时，用C++查询结果的previewArguments导出选中原名，读取生成的PNG；外部agent不需要MCP或selectionId。不再读取技能内的contactSheet/previewImages文件，技能只保留案例效果图。详见 [按需预览](../pages/picture-search-file-mode.md#只导出本次需要看的png)。
- 仅外部文件模式使用随包静态 `hmi_picture_query.exe search/batch`，整页图片一次batch返回完整preset、注册参数和状态组，不依赖Python、不再逐个show。四套图标登记信息保留、Material排除，不预导出图库PNG或合页。详见 [批量选图](../../references/pages/picture-search-fast-path.md)。按recommendedWidgetType完整合并preset到props，不通过picture辅助键重复查询；用途不明或reviewRequired时查看必要预览，不凭标题猜业务状态。
- 常用控件一次调用 `scripts/catalog.py controls show-many <types...>` 取得 typed defaults 和属性语义路由，按 [快速创建](../../references/pages/creation-fast-path.md) 保存。启停/切换开关优先使用标准 BCG 多造型 `switch-gauge`，不以图片模拟，也不要把普通 switch 的属性直接套过去；用户明确指定其它原生开关时遵循其要求。
- `numeric-indicator` 要显示小数点时同时配置 `decimals` 与 `drawDecimalPoint:true`；仅设小数位不会启用小数点，可能把 118.5 显成 1185。核对实际图中的数值与单位，不按源 value 或文字说明认定显示正确。完整语义见 [图表与仪表](../../references/pages/property-charts-gauges.md)。
- 任何原生工具命令失败都要记录退出码和 stderr，修正命令后再重试；不能把 PowerShell 解析错误当成工程错误，也不能在未执行 `hmi.py check` 时报告“已验证”。
- 管道控件只允许 `widgetType: "pipe"`。禁止新建或保留 `pipeh`、`pipev`，也禁止把它们写入 `props.bcg.commandKey`；横向/纵向分别用 `pipe.rotation.orientation` 的 `0/1` 表达。遇到旧工程类型必须迁移为 `pipe`，并按 [管网](../../references/pages/pipes.md) 保留几何和业务属性后重新验证。
- 内部 MCP 明确要求管网连接时，先确认当前已发布 `pipe.connections`，新管段先批量创建取得真实 widgetId，再同批写双方互反连接与必要几何；`peer_id` 不接受上一批 tempRef。连接声明不会自动吸附，实际接缝也必须验证。精确差量见 [管道连接](../../references/mcp/typed-changes.md#管道连接差量)，旧工具缺字段时报告缺口，不伪称已连通。
- 明确要求管道物理相接时，使用 `hmi.py verify ... --require-pipe-joins` 核对原生实例端点距离/朝向，再看PNG；连接表互反或管体交叉不代表端点相接。旧设计器没有几何证据时如实报告未验证，不猜坐标。`hmi.py check` 也会检查 tab/ui_list/list_view 的真实页面引用与承载环；普通页面导航往返不是承载递归。

| 功能分类 | 入口 |
|---|---|
| 工程目录、清单、版本、模拟数据、变量 | [工程格式](../../references/project/manifest.md)、[工程变量](../../references/project/variables.md) |
| 页面、控件、几何、多语言、管道、图片 | [页面与控件目录](../../references/pages/index.md) |
| 图库检索、真实状态图、参数与预设 | [批量选图](../../references/pages/picture-search-fast-path.md)、[选图](../../references/pages/picture-selection.md)、[图库参数含义](../../references/pages/picture-options.md) |
| 控件属性的含义、单位、优先级和常见错误 | [属性语义](../../references/pages/property-semantics.md) |
| 驱动、型号、接口、地址段、点位、变量、读写绑定 | [设备与绑定目录](../../references/devices/index.md) |
| 驱动、控件、设置的精确离线查询 | `python scripts/catalog.py --help` |
| 事件、Lua、报警、历史、配方、PID、权限、计时器、工程设置 | [业务逻辑目录](../../references/logic/index.md) |
| 多轮修改、文件并发、编码、引用维护 | [编辑规则](../../references/project/editing.md) |
| 检查、渲染、编译及证据解释 | [离线检查](../../references/verification/offline.md)、[原生命令行](../../references/verification/designer-cli.md) |
| 文档与源码不一致、包升级 | [源码依据与版本](../../references/project/source-authority.md) |
| 源工程交付、资源、部署边界 | [交付](../../references/project/delivery.md) |
| 学习、模仿和改造完整工程 | [教学示例](../../references/examples/index.md) |

## 不可丢失的文件契约

- `.tnp` 是工程清单与工程级配置；`.tui` 是 JSON 页面；页面脚本是同名 `.lua`。`.xdp` 是编译产物，不作为源编辑入口。
- `.tui` 控件位置尺寸是顶层 `x/y/z/width/height`，属性位于 `props`。不可机械套用内部状态目录的 `size.width`。
- 控件 ID 为英文标识符，页内不区分大小写唯一；页面绑定键是 `controlId`，不是 `widgetId`。具体结构以分类文档和随包源码契约为准。
- 字符串、布尔、数组、对象、数字保留真实类型；地址保留字符串、进制和位后缀。显示名调整不重建 ID。
- 页面背景、图片控件及图片状态引用 Common Pic 时，`backgroundImage`/`imageSource` 只保存图库登记的短文件名（含扩展名）；禁止创建或写入 `assets/...`、绝对/相对目录、URL 和图库预览路径。批量查询返回完整preset，复制其正确类型；新图片必须先导入图片库。
- `catalogs/` 是静态、可携带的知识快照，`catalogs/package.json` 记录源码与目录版本。最终使用者不需要源码仓库；文档内的源码位置仅用于溯源，详细源码契约副本见 `catalogs/source-contracts/`。
- 遇到容易按名称误解的字段，先查 `catalogs/ambiguities.json`；不得用看似自然的解释覆盖其中的精确处理规则。
- 控件生成禁用项以 `catalogs/controls/generation-policy.json` 为准。禁用类型即使仍可在历史源码契约中检索，也只能用于识别和迁移，不能作为生成依据。
- 某参考 schema 未覆盖全部属性不代表产品不支持。实际类型全集先查 `catalogs/widget-types.json`；真实源码默认值和字段类型查 `catalogs/controls/authoritative-index.json`。空数组元素、动态字段和属性面板额外保存项按分类文档与 `field-evidence`/源码契约核实，旧参考 schema 不能作为字段删除白名单。
- 文件生成、设计器验证、运行器验证和真实 PLC 采集是不同结果。不得把未执行的步骤报告为通过。

完整交付包含源目录、必要资源依赖说明、修改范围与已执行检查。不要用计划或中间规格替代真实工程，也不要因缺少 TN 程序而停在方案阶段。
