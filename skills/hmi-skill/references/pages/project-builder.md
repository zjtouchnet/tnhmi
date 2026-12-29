# 新建本地多页 HMI

只在工作目录写 spec.json、logic.lua。工程输出填尚不存在的子目录，如 `./NewPanel01`，生成器自动创建。禁止把工作目录本身、`.` 或已建目录当输出。无需列目录或建文件夹。按需求独立构图，保留指定的页面、metrics 和 actions ID。

#### 并列设备展示

已有 units 或本地 pairs 可用 `design.unitLayout` 选择 cards（默认）或 rows（按行对齐设备、反馈、主读数和启停）。两种布局使用相同控件和回调。rows 中每台有主、辅读数且公共区只有少量指示灯时，可同排显示图、运行反馈、双读数、按钮。标题栏剩余空间不足、行高不足或存在其他公共操作时仍使用汇总栏。长标题、多台对照时宜选 rows，设备形象为主时宜选 cards。仅有明确设备种类时给带主读数的 pairs 指定 `design.pairPictures`。每个键是该页的实际运行字段，值是核验过的系统图片短文件名或单个 `{"subject":"设备全名"}`。与 units 和 stages 共用一次去重查询。没有确切匹配时复查图库，不能把相近设备当成同一种。无图片的余下各台不需要填占位项。

用户要求每台配图时，宿主给 local_draft.py prompt 和 project_builder.py 同时加 --require-pair-pictures。模型根据原需求填写 subject，宿主构建时一次核验，缺项或不匹配先停止。构建被拒绝需修复时，local_draft.py repair 同样加 --require-pair-pictures，先批量核对已填的设备名称，将候选和原错误一并送审。若已有确认过的设备全名，宿主也可给 prompt 加重复参数 --pair-subject "设备全名"。只使用已确认的设备种类，最多 12 项。命令先批量精确查询，失败则复核缺项。要求逐台配图且没有给出已确认全名时，提示生成器可从本机系统图库的名称索引提供少量细分名称候选。缺索引就沿用需求原文，不读取图片内容，也不代选文件。未请求配图或设备全名时不加载图库。候选只供选择，构建仍核验实际引用。重排设备时图跟随运行字段，不跟随序号。

### 以业务用途核对绑定

用原始需求约束可见的读数和反馈灯。页面或控件尚未命名时，带 cycle.localPoints 的工程可使用 --require-metric "@pairs=active" 要求每个启停页显示当前异常，或 "@pairs=locked" 要求显示未复位锁定。仅在需求指定时使用。确认页需要所有运行反馈时加 --require-metric "@confirm=@runs"。也可用 @reset 或指定其他已知字段。参数可重复，按最终原生点位核对，其他页面的灯不能替代。仍需检查文字含义、实际动作和运行效果。

## 可选的只读草稿交接

仅当宿主明确选用只读草稿模式，且任务是新建本地联动工程，宿主可将[本地联动](local-cycle.md)开头到“生成”小节之前的接口说明和原需求一次交给模型。约定“只返回一段 json 代码块和一段 lua 代码块，分别是完整 spec.json、logic.lua，不调用工具，不读写文件，不执行”。不要给模型预填实际布局和业务逻辑。手工修改、真实设备、已有工程或超出该接口的需求保留正常流程。

2–3 台设备共享一组异常全停与手动复位，且仅需并行或互斥时，可选 `prompt --interlock`。用[共用报警闭锁](local-interlock.md)约定替代普通草稿约定。已明确是否允许同时启动时，按原始要求给构建命令加 `--require-interlock parallel` 或 `--require-interlock exclusive`，不能依据模型返回内容推定。

该路径支持设计页简写。故障页 `design.eventPanel: true` 只补缺少的三种状态显示，沿用 localPoints 的标题和已有绑定。独立故障页的 "withRuns" 再补各台运行灯，"withControls" 同时补运行灯和中文确认、复位按钮。后者不再手写 confirm、reset，需定制文案时仍用显式按钮。操作页 `design.groupStop: [ID,标题]` 生成可编辑的总停按钮并关闭全部配对运行位，不触碰其他状态。仅在明确要求手动总停时声明，必要时以 `--require-action ID` 检查按钮是否存在，另验实际动作。原有显式写法保持有效。同一动作两种写法不可混用。

宿主从标准输入向 `python -B scripts/local_draft.py prompt` 传入 UTF-8 的原始需求。将标准输出直接作为只读模型输入，不把需求插进命令行。保存单轮 DSH 无工具会话的完整 JSONL，其他模型仅保存已确认正常结束的最终回答文本。必须另查调用是否正常结束，普通文本本身无法证明完成状态。

内置 DSH 单轮草稿或修正时，可用 `python -B scripts/local_draft.py dsh-patch` 输出可选补丁，仅追加到本轮临时 headless 模型补丁的顶层列表，使用独立空工作区、独立可信配置和 `--permission-mode read-only --json`。关闭当前内置版的常用工具，减少模型误查文件。不能代替权限隔离，不能应用于用户配置、桌面会话或正常工程编辑。其他版本先核对插件 ID。发生工具调用即停止本轮并排查，不能裁剪事件重送。

1. `python -B scripts/local_draft.py inspect answer.jsonl` 只核验格式并返回 replySha256。审核两段源码可分别加 `--part spec` 和 `--part lua`，仅在成功时保存输出，供后续文件编辑和断点续作。
2. 确认内容并获准生成后，执行 `python -B scripts/project_builder.py ./NewPanel01 --reply answer.jsonl --reply-sha256 审核时的哈希`。保留独立验收条件，如 --require-stop。只创建新目录，自动启用 --check-local、--unique-pair-readings 和 --receipt。其他模型把 answer.jsonl 换成最终回答的 .md 文件。只读要求下只执行第一步。

只读回答没有保存或运行工程。截断、缺段、重段或有额外命令时停止，不推测缺失内容。获授权后由宿主核对两段、设备范围和实际逻辑，保存原文并按该页生成命令处理。若 --reply 的失败回执中有 replySha256，保留原回答和完整失败回执。宿主可向 `python -B scripts/local_draft.py repair answer.jsonl failure.json` 的标准输入传入原需求，仅形成修复提示，内容与失败回执必须对应。一次修正后用新文件重新核对和生成。禁止提交重复的失败输入或自动重放已保存的操作。运行验收失败要另按实测差异复核，不能伪造构建失败。

仅 Lua 行为偏差时，宿主保留原始测试证据，另建反馈 JSON，含 success=false、replySha256、requestSha256（原需求 UTF-8 无 BOM、保留换行）、level（lua-test 或 runtime-test）、steps、expected、actual（后三项为非空文本，各不超过 1200 字）。有相邻的已通过反例时，另用 preserve 文本记录其步骤和正确状态，最多 1200 字。由宿主核实测试确实针对该构建，哈希关联无法证明实测。向 `local_draft.py repair answer.jsonl feedback.json --built success.json` 传入同一需求与成功构建回执。用 `local_draft.py inspect revised.jsonl --same-spec-as answer.jsonl` 拒绝页面、点位、绑定等漂移，按返回哈希复核脚本并生成到新目录，重跑原测试和正式验收。需要改界面时另走正常编辑流程。只读和审批边界不变。首次构建、返工、正式运行、画面检查分别记录，失败轮次也计入。

### 普通文件生成

1. 静态设备图直接在下方图位填 `{"subject":"精确设备名"}`。生成命令会统一查系统图库并返回 resolvedPictures，不预查、不另读示例。需指定外观或未精确匹配见[选图](project-builder-options.md)。DSH 的 pwsh 必填 command 和 description，避免管道、重定向。
2. 写 UTF-8 spec.json、logic.lua。最小规格如下，首项为首页，自动导航，theme 可改 light。

```json
{"name":"Meter","displayName":"读数","size":[1280,800],"theme":"dark","points":[[1001,"累计","UINT32",0]],"pages":[{"page":{"ui_code":"home","displayName":"仪表"},"design":{"metrics":[["count","累计 / 件",["0","1001"]]]}}]}
```

- points 每项 [整数ID,名称,类型,整数地址,可选连续个数]。BOOL 用 LB，INT16、UINT16、INT32、UINT32、REAL32 用 LW，32 位占两字。地址不重叠，不编造现场地址。
- design.metrics 每项 [英文ID,带单位标题,["0","点ID"]]，数值用 LCD，BOOL 灯。design.actions 最多六项 [英文ID,短标题]。指标可跨页重复，cycle 的按钮 ID 全工程唯一，只放在指定页。不能给 ID 加页名前缀或改验收参数。
- 人工复位的本地联动可声明 cycle.resetOnly，将闭锁 BOOL 映射到唯一 guarded 复位动作。仅检查直接赋值；约定 s 为状态表，不用别名、多赋值、动态键或外部修改。仍需运行验证触发、确认、条件恢复、复位与重新启动顺序。
- [本地联动](local-cycle.md)中 2–3 个对象各自启停、停止仅清一个 BOOL 时，使用 design.pairs，每项 [标题,运行字段,[启动ID,标题],[停止ID,标题],可选主读数字段名,可选辅读数字段名]。自动生成灯、按钮及可选 LCD，同页不重复声明。用 --require-stop 停止ID=字段 逐项检查指定按钮只清本机运行位。需要联动清理多个字段或条件停机时保留自定义动作。不能据此断言启动逻辑正确。
- 自主布局优先使用 [design.canvas](local-process.md#自主设计画面优先)，在正文内按业务关系自由摆放设备、标尺、操作及状态，也可整页使用下列自动布局。
- 单机和量程面板用 design.station [图ID,已核验单图短名,标题] 或 design.scales {数值控件ID:[整数下限,整数上限]}，均配 metrics，可组合。详见[按任务组织画面](local-process.md#按任务组织画面)。只在有明确范围时加标尺，灯不设标尺。多页工程的大屏简版 metrics 会按读数和反馈分区。
- 每页可配下列一种主体。并列设备优先选 units，2–4 项 [标题,图位或单图短名或null,数值ID,状态灯ID,[本机按钮ID,...]]。rows 下可在每项末尾追加本机第二个数值 ID。仅引用本页已声明的 metrics 和 actions，不重复，每台至多两按钮，剩余最多四读数三按钮归公共区。仅无需图片时用 null。
- 三维主体用 design.scene，1–32 项 [实例英文ID,内置三维图库准确名称或编号,短标签,可选[本页 BOOL 指标ID,关态文案,开态文案]]。如 `"scene":[["m1","立式三轴加工中心","加工中心",["active","待机","加工"]]]`。按工程尺寸自动排布，共用 metrics、actions，dock 可选 side 或 top。通过已配置的正式设计器离线查图库，自动打包 GLB，无需自行填路径。示意尺寸，不用于测绘。
- 工序 stages 用 2–5 项 `[英文ID,{"subject":"精确设备名"},工序名,用途]`。第二项由生成器批量选图，也可直接填已核实的二维单图短文件名。这里不接受 null 或三维模型名。分段计时见下。分析 share 用 2–5 项 [分项名,["0","点ID"]]，同单位互斥分量自动生成 BCG 饼图及占比。另有合计点时 metrics 只放该合计，design 加 `"shareTotal":"合计控件ID"` 自动对比并避免重复显示。
- [特殊布局及报警](project-builder-options.md)涵盖配管、monitor、自定义 Lua 和手排页面。

### 本地培训的周期逻辑

在规格顶层加 cycle。新工程没有指定点号或地址时，按[本地联动](local-cycle.md)或[定量培训](timed-batch.md)传 cycle.localPoints，省去 points 和 fields。以下为明确指定点号时的接口。新建本地培训工程优先用 `"internal":true`，省略 clock、ready 和对应点。定量循环未单独显示运行位时也省略 active 点及其 fields 映射，停机赋值仍用 active。生成器在已声明范围后追加独立的周期时钟、初始化完成和所需运行位，返回 internalPointIds。所有用户可见读数仍显式声明，fields 用不同的整数点 ID。若指定了内部地址，省略 internal，分别给 clock、ready 专用的 UINT32、BOOL 点。ready 不代表暂停或运行许可。

- cycle.actions 必须覆盖全部按钮 ID。失读仍执行的停机、闭锁只给布尔赋值，键必须是 cycle.fields 中的字段名，不能用数字点 ID，不写函数。停机只关对应反馈，闭锁同时关全部相关反馈并置闭锁标记。启动、复位、确认等用 "guarded"。
- logic.lua 只写全局 `function advance(s,dt) ... end` 和每个 guarded 的 `function cmd_动作ID(s) ... end`，直接改 s 的字段。仅非零初值加 initialize(s)。生成器处理读写、动作前按秒差结算、跨页同步和失读冻结。不另写 onClick、计时器、ui、lifecycle 或 sharedLua。
- 定时工序优先用时间轴。cycle.seconds 填 2–6 段正整数时长，进度页 design.timeline 填 [已用秒数指标ID,第一段反馈指标ID,第二段反馈指标ID,...]。每段对应独立 BOOL，均声明在本页 metrics 和 cycle.fields，可另放四项读数。
- **定量自动循环，每周期一件**。cycle 内同时写 seconds 和正整数 batch。先写实际 points，再从每行第一项抄整数 ID 到 fields，不照抄示例编号。若显示运行灯，active 必须指向该灯的 BOOL 点。每段反馈灯可在首页和进度页绑定同一来源，首页据此显示当前工序。例中进度页 `design.timeline=["elapsed","a","b"]`。目标和余量自动初始化。停机不需要额外 paused 点。

```json
{"points":[[24,"闭锁","BOOL",0],[25,"本件秒数","UINT16",0],[26,"完成","UINT16",1],[27,"剩余","UINT16",2],[28,"目标","UINT16",3],[29,"第一段","BOOL",1],[30,"第二段","BOOL",2]],
"cycle":{"internal":true,"seconds":[7,13],"batch":60,
"fields":{"locked":24,"elapsed":25,"count":26,"remaining":27,"target":28,"a":29,"b":30},
"actions":{"start":"guarded","reset":"guarded","pause":{"active":false,"a":false,"b":false},"trip":{"active":false,"a":false,"b":false,"locked":true}}}}
```

**定量培训工程**生成命令加 `--check-batch`。每个显示点都进 fields，所有页的同一量只建一个点。运行灯用 active，已完成总数用 count。分类统计时首页、share 复用同一组分量点，shareTotal 绑定 count 对应控件。固定周期分类优先用[定量培训](timed-batch.md)的 cycle.outcomes.every。复杂轮序可将 outcomes 改为 2–64 个 fields 字段名的数组，按每件完成顺序从头循环，至少两类。不再给这些字段写 Lua。其他分类规则省略 outcomes，自己写在 advance 内 cycleBatch 之后，逐项 `s.字段 = 表达式`，根据累计 s.count 推导，兼顾一次跨多件和首末件，分量和等于总数。普通完成/剩余图直接用 count、remaining，两者合计是 target。核对首个分类边界与满量结果。不要增加用户没要求的阶段或耗时。

定量模式以这三个函数为起点，按实际按钮改名。cycleBatch 自动处理全部时长、反馈、跨件、满量截停和启动联锁。禁止再用 cycleStep、手算阶段或额外加一。仅 guarded 写 cmd 函数。

```lua
function advance(s,dt) cycleBatch(s,dt) end
function cmd_start(s) cycleBatch(s,0,true) end
function cmd_reset(s) s.locked=false end
```

- 非定量或自定义周期省略 batch，设了 seconds 用 `local pos,done,i=cycleStep(s.elapsed,dt,s.target-s.count)`，无 seconds 用 `cyclePhase(s.elapsed,dt,{各工序正整数时长},s.target-s.count)`。无限循环省略余量。按返回值更新周期秒数、完成数与反馈，工序从 1 开始，满量时 i=0 须停机。启动与恢复用 dt=0 立即同步。禁止逐秒循环。
- 多个整数分量及总量用 `local full=cycleAccumulate(s,"total",{"a","b"},{s.x and dt or 0,s.y and 5*dt or 0},4294967295)`，按实际字段、非负整数增量和上限替换。自动按余量分配整数并更新总量。正常完工和急停分开。满量停机、禁止重启用数量条件，不能擅自置急停位。复位不清产量、不自动重启。

3. 执行 `python "技能目录/scripts/project_builder.py" ./NewPanel01 --spec spec.json --shared-lua logic.lua --receipt --require-action 动作ID`。逐个重复必需动作选项，要求失读可用的另加 `--require-independent 动作ID`。已有验收约定时，对每个指定读数或反馈附加 `--require-metric 页ID.控件ID=点ID`，按需求原文填写。无脚本或动作省略相应参数。仅修正报错项。成功返回后不重复列目录或读取工程。生成检查不等于运行通过，见[验收与续作](project-builder-options.md)。
