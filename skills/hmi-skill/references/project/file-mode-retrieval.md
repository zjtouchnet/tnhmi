# 独立文件模式的定向读取与批量编辑

适用于能读写工程文件的第三方 AI 和独立 DSH。受设计器管理的只读或草稿目标遵守会话权限。

无命令行时，先读指定 `.tnp` 的 `paths`，在对应目录按稳定 ID 查找所需的页面、设备或点位。读取包含该 ID 的最小完整对象及其引用，只改命中字段。脚本查同目录同名 Lua 的实际回调。按[纯文件流程](external-file-mode.md#仅用文件读写完成一轮)保存和复核，接下来各项命令均可跳过。

有命令行且知道稳定 ID 时，可用 `python scripts/hmi.py inspect <工程>`。已有文件和目标 ID 时可直接读取，无需额外扫描工程。多文件任务分别使用各自的 SHA-256，页面和脚本也有各自的版本。

### 自然语言定位与跨页依赖

用户说“看看压力连了哪些报警和画面”“把点位 1001 改绑到 2002”，先对已保存的工程定位。将请求压缩为不含敏感信息的短句，保留原名称、设备或页面限定、ID 和方向。文件命令不连接模型或设备。已有目标片段的小修改可以直接处理。

```text
python scripts/hmi.py focus <工程> --request "查找压力实时值控件"
python scripts/hmi.py focus <工程> --request "把点位 1001 改绑到 2002"
python scripts/hmi.py focus <工程> --list-kind point --limit 10
python scripts/hmi.py focus <工程> --device 0 --point 1001 --depth 1
python scripts/hmi.py focus <工程> --page overview --widget pressure_value --depth 2
python scripts/hmi.py focus <工程> --review-code luaDynamicPoint
```

1. success 只表示查询成功。读 plan.status 和 targets。matched 才可沿来源核对，ambiguous 或 unresolved 只收集必要问题。按名称、别名、稳定 ID 和上下文检索，无法推断所有同义词。可改用 --list-kind 枚举 page、widget、device、point、alarm、history、recipe、pid 或 template，再指定 ID。
2. matches 中 source 与 target 给出方向。path 指向引用所在文件，pathComponents 或 line 定位原文。--depth 为 1 至 3，默认 2，分别查看直接关系和后续依赖。跨页导航、读写和模板引用不代表现场动作已经发生。review 为候选，禁止据此直接改写。按 summary.reviewCounts 和 --review-code 查看按文件合并的记录与少量样本。需要全部位置时使用 audit、impact 或查原文。
3. sourceHashes 给出本页显示的来源文件和目标定义的内容哈希，编辑前仍需核对原文。分页保持原条件，增加 --revision 和 --offset，使用 nextOffset。点位切换若双方唯一，projectWidePreview 复用 relink 的全工程预检。它可能超出用户指定的单个控件或页面范围。只改局部时按指定路径单独编辑。预检失败、同名或方向不明时不得自动改绑。确认范围与业务含义后，按下节的流程生成计划并保存。focus 本身不写工程。
4. 在大型工程上多次运行 focus 时，复用同一个 --cache-dir，指定已有的工程外私有目录。首次检索建立索引，后续按内容复用。单次检索可省略此参数。索引包含相对路径、标识、名称、地址和引用位置，禁止上传。每轮重读内容哈希，复用未变文件的提取结果，重新解析跨文件关系。缓存损坏可停用或切换目录。默认无持久缓存。未保存的设计器草稿不在索引内。

### 跨文件改动前核对影响范围

工程范围不清或批量修改前，按需选一条命令。支持工程目录或指定的 .tnp，使用工程自己的页面和设备路径。无须 MCP、仿真配置或联网。

```text
python scripts/hmi.py impact <工程>
python scripts/hmi.py impact <工程> --device <设备ID> --point <点位ID或名称>
python scripts/hmi.py impact <工程> --page <页面代码> --widget <控件ID>
```

无目标时看 summary 和来源清单。可只给设备、点位或页面。重名点位指定设备，控件限定到页面。byDomain、affectedPages 和 needsReview 统计全部静态命中，包含定义、停用或被覆盖的候选。pageIds 最多预览 24 页，按 matches 的文件和属性路径定位原文。outgoing 单独列出本页动作和可能读回，review 行仅提示待核对项。动态 Lua、地址重叠、实际反馈需另查。页面初始化、关闭、定时器脚本按保存内容读取，不执行。

分别按 nextOffset 和 outgoing.nextOffset 取后续结果，重复原查询并加 `--offset <偏移> --limit 24 --revision <上次revision>`。任何源变更后重新分析。revision 可用于固定查询和改绑计划的源版本，写入时还会校验文件原始哈希。遇到保存中、未落盘编辑或只读工程，遵循当前宿主的保存与恢复规则。静态分析不能证明设计器或设备已运行。

已知页面和控件时，用 [`hmi.py trace <工程> --page <页面代码> --widget <控件ID>`](external-file-mode.md#从一个控件看动作和反馈) 查事件、函数、点位和反馈去向。沿结果中的行号或属性路径读取原文。核对外部影响再按 ID 使用 `refs`，不把同名控件跨页拼接。

### 工程引用审计与点位改绑

用户要“找坏绑定”“检查工程引用”时，先看 audit 的 summary.byCode 和 errors。按 --severity error 或 --code 加返回的类型名筛选，使用 --offset、--limit 和 --revision 续查。筛选只影响 matches，成功标志和汇总始终反映全工程。review 表示静态无法确认，按 path、pathComponents 或 line 读取必要片段。直接 PLC 地址可以没有点位定义。动态 Lua、条件分支和共享脚本要结合调用上下文判断。

对于多目标，先查 [objects --impact](objects.md)。focus 返回的 plan.suggestedOperations 可直接作为 workflow prepare 的 --operations-file 内容。先判断用户要求的是否是全工程替换，核对写入影响与待复核项，再走 workflow advance。只换单个读数使用 bindRead。以下 relink 也支持直接按 ID 映射执行，两种流程选一种即可。

用户授权将已有点位的引用切换到另一个兼容点位时，查 impact 并核对设备、用途、单位和读写权限。把精确的源 ID 与目标 ID 写为工程外的 JSON 对象，例如 `{"1001":"2002","1002":"2003"}`。避免链式、循环或未命中的映射。无需改点位定义或连接设备。要改变点位自身的地址，请走设备任务的地址迁移流程。

```text
python scripts/hmi.py audit <工程> --severity error
python scripts/hmi.py relink <工程> --revision <源版本> --mapping-file ../map.json --plan-out ../round.json
python scripts/hmi.py apply <工程> --changes-file ../round.json --receipt ../saved.json
python scripts/hmi.py audit <工程> --revision <回执中integrity.afterRevision>
```

relink 只预检，省略 --plan-out 可只看摘要。检查返回的改动范围和私有计划后再执行 apply。计划和回执使用工程外的新路径，计划可含脚本片段，避免提交或上传。控件、图表、动作、报警、历史、PID、配方单项及 Lua 直接字面量按可验证的结构处理，保留独立覆盖。动态引用、模板关联、模拟关联、重叠地址等有歧义时不生成部分计划，集中列出待确认项。保留原始问题并拒绝新增确定断链。工程有变更就刷新版本重算，不手改计划，不用全局字符串替换。每轮改绑最多 256 个文件，每文件 256 处，计划最多 8 MiB，目标文件修改前后合计最多 16 MiB。luaSyntax 为 unavailable 时补做语法验证。

需要撤销时用 `python scripts/hmi.py undo <工程> --changes-file ../round.json --receipt ../saved.json` 并复查。手工修改与撤销冲突时保留现场，重新核对。以上仅验证已保存的源文件，不能据此认定设备已运行或反馈符合业务要求。

## 小修改优先定向读取与同页批量

本节的文件脚本命令用于独立文件模式；设计器连接模式保留相同业务契约，通过实际 MCP 的定向读取和批量变更执行，不运行这些命令覆盖实时工程。
1. 已有控件：用 `page_builder.py inspect` 一次读取目标 ID 和本轮字段，取得真实 hash。已有资料未变时直接复用，不重复读整页/历史示例。
2. 同页同类修改合并进一次 `page_builder.py update`；新控件也批量创建，默认值由脚本补齐。模型不逐控件抄整段 JSON，不并发改同一文件。详见 [批量输入](../pages/page-builder.md)。
3. 有知识缺口时才查询，例如 `python scripts/authoring_context.py --tasks add-control --controls label button --properties text textStyle`。新增控件选 `add-control`，修改选 `modify-control`。默认 compact 只返回任务路由、所需属性、Lua 签名和图库候选。需要完整控件默认时，使用结果中的 `fullQueryBatch` 一次取得。需要任务文档正文、Lua 示例或图库完整预设时选 `--detail full`，选定单个候选后也可以按 `presetLookup` 取得完整预设。目录查询用于核对已发布契约，实际支持和运行行为仍需按改动验证。
4. 图片统一用随包静态 `hmi_picture_query.exe` 批量查询 **hmi_picture 数据库**，一次返回完整 typed preset、注册参数和状态组，不依赖 Python、不再重复查预设；已知短文件名直接精确查询。技能不附带图库缩略图或合页，必要时用同工具 `preview` 按需导出；案例效果图只用于学习布局。完整合并选中 preset，保留所有状态与注册类型，不扫描全库。见 [图库查询](../pages/picture-search-fast-path.md)。

多项内容要保存或续读时，用 `python scripts/authoring_context.py --request-file <查询.json>` 固定输入。UTF-8 JSON 对象至少包含 `tasks`，例如 `{"tasks":["modify-control"],"controls":["label"],"properties":["text"],"lua":["ui:read"]}`。可选 `detail`、`pictureQueries` 和 `pictures`。`pictures` 接受原生图库请求对象数组，或相对查询文件的图库请求文件路径。也可从 `--request-file -` 读取，图库相对路径从当前目录解析。

只读查询超过 `--max-bytes` 后，用相同查询和预算加 `--cursor <nextCursor>` 继续。`--output <目录>` 每次创建独立的上下文子目录，保留当前详情级别的完整 `context.json`、原生图库预设和阅读部件清单 `parts.json`。回执包含 `resultFile` 和 `partsFile`。巨大文档可跨多个 Markdown 部件，按顺序读取；需要精确 JSON 时读取 `resultFile` 中对应字段。恢复已导出的查询直接读取现有回执文件。

已给出的脚本或专题路径直接相对技能根读取，不先 glob 确认。DSH 的 glob 将搜索命令运行在会话工作目录；技能根在工程外时，`scripts/*.py` 等带目录前缀模式可能未命中，不能据此判断文件未随包。确需定位只用已知文件名（如 `catalog.py` 或 `**/catalog.py`）一次，命中即读，不再列整个技能树。需同时取得多个控件默认值时，用一次 `python <技能根>/scripts/catalog.py controls show-many switch-gauge bit_lamp pipe`（类型换成本轮真实列表），默认 compact；复用完整 typed defaults 和语义路由，不逐项重复 show。已有完整结果不因换按钮或修改文案再查询默认值。

跨文件修改可直接编辑相关原生文件，并参考[任务助手](../project/lua-tasks.md)的可选摘要、标量差量和错误回执；自定义业务确需Lua且模板适用时才取按钮/读写/刷新模板，不为普通脚本编辑增加规划层。助手内部Lua不是工程必须新增的Lua，不需要启动设计器。已有同页page_builder快路径保留，小修改不额外做摘要；错误先看code和回执，只重算冲突部分，不重放已派发或结果未知的按钮/写入。

读取含中文的技能说明或工程文本优先用原生 read；Shell 返回乱码时不要据其猜语义或改源编码，按[文本编码边界](../pages/page-builder.md)处理输入与输出。

Lua 已知方法先用 `python <技能根>/scripts/lua_api.py --queries CSelectHelp.addFieldMult CSelectHelp.addStringLine5 CSelectHelp.valueString` 一次取所需签名（替换为真实方法）；需要某个例子时再用 `lua_api.py CSelectHelp.addStringLine5 --max-examples 1`。不要为几个方法读取整个 owner 示例JSON或grep整个技能树；单份owner文件可能数百KB，会挤入无关上下文并触发长时间整理。没有Shell时先grep精确apiId定位，再用read的offset/limit只读目标例子。

以上脚本以本轮确有 Shell/命令执行工具为前提。只有 read/edit/write 的会话不假设能执行 CLI，也不把命令交给用户当作已完成：按真实控件 ID 定位后，用 read 的 offset/limit 读包含目标完整块的最小范围，按唯一 ID 上下文做同轮精确 edit。DSH 编辑前先等待该文件的 read 成功，再发依赖它的 edit；旧轮对话里的代码不代替本轮读取，不并行派发 read 与依赖它的 edit。若返回 file has not been read，先读取目标再修改，不原样重试。不要为几个属性反复读整页或全库；无本轮能力的工具明确说明，不编造执行结果。

## 按控件追踪、保存与接手

文件模式有本地命令行时，用户问某个按钮做什么、为什么没反应、修改时要保留什么，先用 [`hmi.py trace` 追踪该控件](external-file-mode.md#从一个控件看动作和反馈)。反查点位、设备、页面或控件的使用处用 `hmi.py refs`。[增删、复制控件和配套回调](../pages/structural-file-editing.md#控件和回调一起改)可自动分配设计器风格的 CID。[跨页复制或移动](../pages/structural-file-editing.md#跨页复制或移动一个组合)先核对源页和目标页版本，再处理分组、事件、绑定和配套 Lua。把相关属性和 Lua 修改按[一轮保存与撤销](external-file-mode.md#一轮保存与撤销)合并为一次 `hmi.py apply`，保留计划、回执及私有撤销文件。指定设计器后会自动预览，撤销用对应的 `hmi.py undo`。无需 MCP。普通文件工具直接写入的操作由该工具管理历史。

同一条需求涉及多批保存或模板同步时，从第一批起共用[本次需求的私有目录](external-file-mode.md#跨批记录与整条需求撤销)。在 `hmi.py apply/sync/undo` 中用 `--request-dir` 代替各自的 `--receipt`。重新接手时先用 `hmi.py history` 找已保存批次和后续改动。遇到 `project_busy`、遗留锁或[保存或撤销中断](external-file-mode.md#保存或撤销中断)，保留现场，先查状态，禁止删锁、重发或另开批次。需要交给设计器内置 AI 继续时，用 `hmi.py handoff` 导出版本摘要，内置 AI 按[接手流程](designer-connected.md)核对当前草稿。

重复设备、批量复制同类画面、修改公共布局或单机例外时，先看[共享页面与单机继承](shared-page-templates.md)。按数据用途核对每台设备的点位。只修改单台时直接改实例页或配对 Lua。上轮已联改公共页和实例时，先在修改公共源前核对并用 `sync --template <公共页ID> --checkpoint` 记录继承状态，再改公共源、执行 `sync`。逐项处理 `pending`，未确定的写地址不能照抄第一台。无命令行时按文件规则逐项核对。
