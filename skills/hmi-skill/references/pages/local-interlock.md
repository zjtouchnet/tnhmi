# 本地多机共用一组报警与闭锁

只适用 2–3 台各自启停、发生同一事件全部停止、人工确认并复位、不自启的本地培训。模型设计业务、布局和 Lua，不接设备。只读草稿模式仅返回两个完整代码块，不写文件。

## json 块

顶层 {"name":"英文工程ID","displayName":"标题","size":[宽,高],"theme":"light或dark","cycle":{...},"pages":[...]}。标识符使用英文、数字、下划线，以字母开头。示意中的代号按需求，自行设计标题和页面。

cycle 只放以下键：

- interlock 字符串，用户允许同时启动或独立并行时必须填 "parallel"（共用余量也不互斥），只有禁止同时运行才填 "exclusive"。
- localPoints 数组，每项 [字段名,标题,类型]。必须包含 ["active","当前异常","BOOL"],["locked","运行锁定","BOOL"],["ack","已确认","BOOL"] 三个独立字段，字段英文名固定，中文标题按需求区分。每台声明自己的 BOOL 运行位和 UINT32 计数，另声明总量和其他业务量。人工触发共同故障时只需一个 ["fault","故障源","BOOL"]，注入和消除只改 s.fault，无需为各台另设故障源。余量触发时直接判断余量。
- actions 对象只列额外业务按钮的动作。仅停机允许的动作填 "stopped"，其他条件动作用 "guarded"。例如故障触发和恢复用 {"inject":"guarded","recover":"guarded"}，与 design.actions 按钮 ID 和 cmd_ 后缀完全一致。没有要求的动作不要添加。启停对、全停、confirm 和 reset 不得放进 cycle.actions。不要 resetOnly。

全局导航自动生成，切页绝不加入 actions 或 Lua。每页 {"page":{"ui_code":"home","displayName":"操作"},"design":{...}}。控件 ID 与绑定的字段名是两回事。
- 操作页 design.pairs 给每台一项 [设备标题,运行位,["goA","启动"],["offA","停止"],计数字段]，每台 ID 不同。第 5 项直接复制 localPoints 对应计数的英文名。自动显示运行、计数和两个按钮，勿再放入本页 metrics 或 actions。需要进度时给每项追加第 6 项，引用本机独立的数值点，如秒数。用户要求暂停保留进度时，第 4 项写 ["offA","暂停"]，继续从原进度累计。停止和暂停都需要时用不同的按钮和动作，分别核验进度。
- 各台独立、每固定整秒周期产出固定件数、无需库存或其他计时逻辑时，优先给 cycle 加 "periodic":{"total":"total","units":{"runA":[6,2],"runB":[9,3]}}。按实际台数列全运行字段，每项 [周期秒数,每次件数] 为 1–65535 正整数，替换示意数值。pairs 第 5、6 项分别是独立的 UINT32 完成件数和 UINT16 或 UINT32 进度秒数，总件数另用 UINT32。自动计件、暂停保留、长间隔结算、总量同步。此模式禁止自己写 advance。
- 仅当用户明确要求故障时丢弃未完成进度，给 cycle 加 "clearOnTrip":["secA","secB"]，列明要清零的 pairs 第 6 项字段。只有异常新发生时清这些进度，普通暂停不清，累计量不清。
- 同一操作页的 pairs 旁用 "unitLayout":"rows" 逐行对照多台，或 "unitLayout":"cards" 并排呈现。逐台配图且有计时、计件时优先 rows，宽屏可将两个数值放回同一设备行。只放在有 pairs 的 design 内。
- design.metrics 为其他读数和状态，每项 [控件ID,标题,字段名]，例如 ["lockLamp","锁定","locked"]。操作页要的提示另放本页 metrics。当前故障提示绑定 active，锁定提示绑定 locked。
- 独立中文故障页需要各台运行反馈、确认和复位时，首选 "eventPanel":"withControls"。自动读取操作页的 pairs，显示所有运行灯、active、locked、ack 三灯和确认、复位按钮。故障页禁止复制 pairs、设备图或重复声明这些灯和按钮。人工触发与恢复需显式按钮，如 {"eventPanel":"withControls","actions":[["inject","触发异常"],["recover","恢复"]]}，与 cycle.actions 和 Lua 一致。
- 需要自定义按钮文字或跨页摆放时改用 "eventPanel":"withRuns"（只生成上述灯）或 "eventPanel":true（只生成三种事件灯），并在 design.actions 显式加 ["confirm","确认"] 和 ["reset","复位"]。每项 [ID,标题]，全工程两个按钮必须各有一个。例如 ["inject","触发异常"] 对应 cycle.actions.inject 和 cmd_inject。各页按钮 ID 全局唯一。每页最多六个按钮。
- 只有用户明确要求手动全停按钮时，操作页 design 加 "groupStop":["stopAll","全停"]，自动绑定全部启停对，不再写入任何 actions。初始停机、故障联停均不要求这个按钮。
- 构成页 design 示例 {"share":[["甲","countA"],["乙","countB"]],"metrics":[["sumLCD","总量","total"]],"shareTotal":"sumLCD"}。share 仅列全部分项，不放总计，自动生成原生 BCG 饼图、分项数值和百分比。metrics 仅一项合计，独立建总量点。不要把件数当百分比或另加占比控件。

## lua 块

运行端为 Lua 5.1，整除用 math.floor(a / b)，余数用 a % b，禁止 //。只写必要业务代码。

- function initialize(s) 设定业务初值。仅没有 periodic 时必须写 function advance(s,dt) 按整秒推进计量。function alarmActive(s) 返回当前故障是否成立，只能从实时业务量判断，比如 return s.level <= 最低保留量 或 return s.fault。绝不能读 s.active、s.locked、s.ack 判断异常。function resetAllowed(s) 返回是否满足附加复位条件，如 return s.level>=指定值，无附加条件写 return true。两函数仅读取业务量并返回布尔值。
- 仅给 cycle.actions 中的 "guarded" 和 "stopped" 按钮写 function cmd_ID(s) ... end，例如 cmd_inject。故障注入与排除修改同一个业务源。仅停机才允许补充时用 "stopped"，框架先结算和检查全部停机，Lua 负责限幅。指令前的时间结算、互斥、报警时全停、锁定、确认保持、再触发清确认、复位条件和启停都由框架完成。不要写启停、总停、确认或复位函数，不能写入 s.active、s.locked、s.ack 或运行位。
- 仅无 periodic 时适用以下计量函数。其他自定义周期必须逐台检查运行位，未运行的设备不计时、不计件。
- 共享余量恒速消耗时，在 advance 内只调用一次 cycleConsume(s,"level",保留量,"total",{"countA","countB"},{s.runA and 2 or 0,s.runB and 1 or 0},dt,4294967295)。替换为实际字段、最低保留量、顺序和每秒用量。该函数自动扣余量并累计各项及总量，最后一秒按顺序分配。
- 无余量约束、按秒恒速计量时，在 advance 内调用 cycleAccumulate(s,"total",{"countA","countB"},{s.runA and 3*dt or 0,s.runB and 2*dt or 0},4294967295)。按实际台数和速率展开，第四项是每台本次增量。
- cycleConsume 和 cycleAccumulate 由生成器提供，勿重复定义。业务 Lua 不读写文件或设备。

## 生成

用户要求每台设备配图库图时，生成命令必须追加 `--require-pair-pictures`。在有 pairs 的同一 design 内加 `"pairPictures":{"runA":{"subject":"设备种类"},"runB":{"subject":"设备种类"}}`，按实际运行字段和设备种类填写。同类可重复。用精确设备名，不加台号。已有匹配的图库候选时直接用完整名称。生成器批量核验系统图库。若返回候选细分型号，先核对用途、构型和用户约束，合适时只改对应 subject，同类多台一起改，保留配图检查。匹配不唯一时再查[设备图与布局](project-builder.md#并列设备展示)，不能省图或取消检查。

文件模式直接写 ./spec.json 和 ./logic.lua，工程输出必须是另一个尚不存在的子目录。无需再读通用联动说明。原始需求明确允许并行时，执行以下命令。互斥改用 exclusive，未指定则省去 --require-interlock 及其参数。替换技能路径和未创建的工程子目录名。

```sh
python -B "技能目录/scripts/project_builder.py" ./NewPanel01 --spec spec.json --shared-lua logic.lua --check-local --unique-pair-readings --receipt --require-interlock parallel
```

只按需求追加检查。启停页要求当前异常加 `--require-metric "@pairs=active"`，要求锁定加 `--require-metric "@pairs=locked"`，确认页要求所有运行反馈加 `--require-metric "@confirm=@runs"`。单独停止要求按实际按钮和运行字段追加 `--require-stop offA=runA`。保存前对照 cycle.actions 核对 cmd_ 函数，注入与恢复只改故障源，例如 `function cmd_inject(s) s.fault=true end`。不要定义启停、确认或复位函数。失败按诊断一次修正所有冲突，保留验收参数。成功检查回执，静态检查不能代替运行。

仅用于新建可编辑本地练习。现有工程、分区报警、独立联锁、定时批次、额外启动条件、不同确认规则走原有通用路径。临时读数失效时保持原有冻结和独立停止逻辑。始终复核触发、恢复、确认、再触发与复位的先后顺序，检查异常与锁定显示是否分离。
