# 新建本地联动工程

适用本地运行、状态控制、计量和构成分析。这里给出完整输入接口。只写两个 UTF-8 文件，按实际需求自行设计流程、页面和 Lua。无需查阅源码、控件定义、文件格式或图库索引。

## spec.json

name、ui_code、字段和控件 ID 只用英文字母、数字和下划线，不能以数字开头，最长 48 字符。工程名例如 Panel_01，禁止连字符。顶层只填 name 英文、displayName 标题、size 数组 [宽,高]、theme 为 light 或 dark、cycle 对象、pages 数组。不填 points、fields、时钟、地址、脚本路径或导航。

- cycle.localPoints 每项 [字段英文名,标题,类型]。状态用 BOOL，整数用 UINT16、INT16、UINT32、INT32 等，小数用 REAL32 或 REAL64。累计量用 UINT32，注意上限。一个量只建一个字段，全工程同名引用。
- pages 是页面数组。每页以 `{"page":{"ui_code":"home","displayName":"操作"},"design":{}}` 为外层，design 内按需求组合以下内容。
- **各自启停**，只清本机运行位即可停机时，选 design.pairs。例（仅结构，名称与对象按需求定）：
  `"pairs":[["一号","run1",["go1","启动"],["off1","停止"],"count1"],["二号","run2",["go2","启动"],["off2","停止"],"count2"]]`
  每项 [标题,运行 BOOL 字段,[启动ID,标题],[停止ID,标题],可选主读数字段,可选辅读数字段]。2–3 组。每台有两个读数时，第五项填主读数字段、第六项填辅读数字段，例如 `["一号","run1",["go1","启动"],["off1","暂停"],"count1","sec1"]`。每台都有两个读数且空间充足时，rows 将两项放在同一设备行，共用灯移到空闲标题栏。其他情况辅读数放在汇总栏。读数沿用 localPoints 标题，同名辅读数自动加设备标题。用户给出设备代号时，同一个代号必须出现在设备标题、三维短标签及统计分项，不要另改编号。只有一项就省略第六项，没有读数就只写前四项。**既有 pairs 又没有其他量时，操作页不填 metrics。禁止重复运行灯、主读数或辅读数**。run1、run2 在 localPoints 声明，自动生成反馈灯及启停按钮，不在 metrics、actions、cycle.actions 再列它们。每组都必须写启动函数（如 `function cmd_go1(s) s.run1 = true end`，有闭锁时必须先检查已声明的闭锁字段），停止自动清各自运行位，禁止写 cmd_off1、cmd_off2。总停另列，不能代替分停。
- 同一操作页的 pairs 旁用 "unitLayout":"rows" 逐行对照多台，或 "unitLayout":"cards" 并排呈现。只放在有 pairs 的 design 内。
- 其他数值、共享状态放 design.metrics，例 `[["v","累计 / 件","count"],["faultLamp","报警","fault"]]`。每项 [控件ID,标题,字段]，自动生成 LCD 或状态灯。**逐页核对要求的反馈**，pairs 仅在本页自动显示运行灯。其他页面也要求显示时，在该页 metrics 逐个引用相同字段，如 `["mirror1","一号运行","run1"]`，不可遗漏或新建点。
- **非 pairs 按钮**：每页 design.actions 是标题数组，如 `[["clear","复位"],["halt","总停"]]`。整个工程只有一个 cycle.actions，必须是对象，如 `{"clear":"guarded","halt":{"run1":false,"run2":false}}`，汇总所有页非 pairs 按钮，不含标题、启停对或其他属性。条件动作只写 "guarded"，另写 cmd_clear(s)。直接停止只写布尔赋值，不写函数。每页总计最多六个按钮，ID 全局唯一。按钮 ID、cycle.actions 的键、cmd_ 后缀三者完全一致，例如 clear、clear、cmd_clear。不要另加 Btn。
- **三维监控页**：把用户指定的系统三维图库准确名称或编号直接写入 design.scene。名称不确定时可先用用户原称，按生成器返回的候选核对。无需检索二维图库或手工打包。每项 [实例ID,图库名称或编号,短标签,[本页灯控件ID,关态文案,开态文案]]，静态物体省略第四项。多台同型号重复引用名称，实例 ID、灯和点按实际设备分别绑定。完整结构为 `{"metrics":[["lamp1","一号运行","run1"],["qty1","一号累计","count1"]],"scene":[["unit1","图库准确名称","一号",["lamp1","待机","运行"]]]}`。每台都要在三维页 metrics 声明灯和所需读数，反馈填 lamp1，不能填 run1。灯标题优先写“设备代号 + 亮灯含义”，例如“P1 运行中”。多台灯与读数按设备交替排在 metrics，独立操作页另用 pairs，统计页另用 share。
- 仅当每台设备都有独立数值和状态时可加 design.units，每项 [标题,null,本页数值控件ID,本页灯控件ID,[本机按钮ID,...]]，2–4 组，每组至多两按钮，每组的两个控件均先在 metrics 声明，按钮也必须在本页 design.actions 中声明。独立启停的 pairs 不和 units 混用。可选插图没确认时保留 null；有明确需求才用已核验图库文件名替换 null，不用其他设备凑图。
- 构成分析页的 design 如 `{"share":[["第一组","groupA"],["第二组","groupB"]],"metrics":[["sum","累计","total"]],"shareTotal":"sum"}`。share 引用 2–5 个同单位互斥分量字段，自动生成原生 BCG 饼图与占比。总量必须在 localPoints 单独声明 total 字段，Lua 初始化并同步维护 s.total 等于各分项之和。不可引用某一分项代替总量。metrics 只放总量，shareTotal 填总量控件 ID。

## logic.lua

运行端为 Lua 5.1，整除用 math.floor(a / b)，余数用 a % b，禁止 //。只写必要业务代码。

用全局 `function initialize(s) ... end` 设初值，`function advance(s,dt) ... end` 处理经过的整秒，只给每个 guarded 写一个全局 `function cmd_按钮ID(s) ... end`。s 专用于状态表，直接读写 s.字段，布尔用 true 或 false。跨页、动作前结算、掉读冻结和点位读写由生成器负责，不写 onClick、计时器、ui 或生命周期。

独立周期计件时，每台保留运行位、已用秒数和累计量。启动只置运行位，暂停只清运行位，通常不另建暂停位。**pairs 只写启动函数，单停和直接赋值的总停均不写函数**。核对合计字段也已在 localPoints 声明。

无库存限制，有多个非负整数分项且需维护合计时，先计算本轮新增量。周期型示意，按实际字段和周期展开，每台单独计算，最后统一结算一次。

```lua
local da, db = 0, 0
if s.run1 then
  local elapsed = s.sec1 + dt
  da = math.floor(elapsed / period1)
  s.sec1 = elapsed % period1
end
-- 另一台同理算出 db 和余秒，period1 等必须替换为实际周期
cycleAccumulate(s,"total",{"a","b"},{da,db},4294967295)
```

函数会把增量加到原有分项并更新总量。**禁止提前增加分项或把累计值 s.a、s.b 当作增量传入**，否则无新增也会重复计件。dt 为 0 时不能增加，跨周期要一次补足，停机期间余秒不变。

先核对边界，再写函数。整秒整数速率按 rate * dt 计算，无需小数余量。无库存限制的连续流量型非负整数分项与总量则用 `cycleAccumulate(s,"total",{"a","b"},{s.run1 and rate1*dt or 0,s.run2 and rate2*dt or 0},4294967295)`，替换所有实际字段、增量和上限。自动按剩余容量分配并更新总和，不再手动累加。s 中每个字段都必须在 localPoints 声明。
- **共用库存或水量、整数恒速、每秒按给定顺序取用或互斥**：在 advance 中只调用一次 `local empty, full = cycleConsume(s,"stock",reserve,"total",{"a","b"},{s.run1 and 2 or 0,s.run2 and 1 or 0},dt,4294967295)`，按需求替换字段、保留量 reserve、优先顺序和每秒速率。速率不要乘 dt。自动扣除实际消耗、更新分项及总量，不能再调用 cycleAccumulate 或自己扣减。达到保留量当次 empty 为真，达到计数上限 full 为真。**由你的 Lua 当次停机并处理闭锁**。补充库存不累计。非整数速率或分配规则不同则自行处理。
- 低余量闭锁时，确认只能在新触发和成功复位时清除。持续低余量期间重复扫描不能清确认。补充后剩余量恢复也要保留闭锁及确认，复位条件按需求核对。
- 要求人工复位时，先在 cycle 声明 `"resetOnly":{"locked":"reset"}`（换成实际闭锁 BOOL 字段和 guarded 复位 ID）。只在 initialize 和 cmd_reset 中写 s.locked = false。触发时写 s.locked = true。每次独立赋值，直接写字面值。此项只检查直接赋值，不能代替运行验收。
- 需要“条件消失 + 确认，顺序不限，手动复位”时，按下列转移写独立命令。active 是当前条件，locked 是尚未复位的事件，ack 是本次确认，三者不能混用。字段名按实际需求替换。
  - 触发：先 `if not s.active then s.ack = false end`，再置 active 和 locked 为 true 并停机。持续触发保留确认，条件消失后再触发清确认。
  - 恢复条件：只清 active。确认：`if s.locked then s.ack = true end`（条件已消失仍可确认）。
  - 复位：`if s.locked and not s.active and s.ack then s.locked = false; s.ack = false end`，不得自启。核对两种顺序和重复触发。
- 所有能重新启动的命令必须检查互斥和未解除的锁定。按需求逐个推演“触发 → 恢复条件但不复位 → 尝试启动”，必须仍拒绝；操作页也要有要求的报警反馈。
- 逐项核对：按钮及动作规则同名。持续条件下重复触发保留确认，已恢复后再次发生才清确认。有限余量只用 cycleConsume 结算，检查互斥操作、切页、长间隔、边界不足一次增量、两种确认顺序与重复操作。不把模拟行为用于现场。

提交前按需求逐项核对。要求各自启停时必须有分停，不能只有启动。pairs 的读数直接复制已声明的数值字段名。分别推演初始单开、长延迟、故障持续、确认后未恢复、恢复后未确认、全部满足后手动复位。复位逐项检查原始条件，不用未更新的报警位代替恢复条件。每个 pairs 页的 metrics 不含本页运行位和第五、六项。总停在 design.actions 放按钮，在 cycle.actions 声明赋值规则，不写总停函数。每个 scene 反馈 ID 都必须出现在当前页 metrics。分项只增一次，cycleAccumulate 的第四个参数必须是增量。

## 生成

需要插图且有明确设备种类时，见[设备图与布局](project-builder.md#并列设备展示)。


已生成工程仅改速率、逻辑或联锁且有原稿时，使用[共享 Lua 增量更新](../project/bounded-io.md#共享-lua-分片与增量更新)，无需重新生成页面。

在当前可写工作目录运行一次 `python "技能目录/scripts/project_builder.py" ./NewPanel01 --spec spec.json --shared-lua logic.lua --check-local --unique-pair-readings --receipt`，替换技能目录和新工程名，spec.json、logic.lua 与新工程目录同级，输出子目录须尚不存在。要求各自停止时按实际按钮和字段名逐台追加 `--require-stop off1=run1 --require-stop off2=run2`。仅明确要求同页重复显示同一组读数时去掉 --unique-pair-readings，其他页不受影响。DSH 的 pwsh 填 command 与 description。报错保留所有 --require-* 参数，按 fix 和 error 一次修正原文件再运行，禁止重复未改的命令或检索源码。成功核对生成结果和 Review 后交付，无需再扫描生成目录或源码。staticReceipt 复用了本轮文件校验，links 是导航目标，localReads 是读地址，sharePointIds 是构成分量点号。成功且 omitted 为 0 时不再用命令重复核对这些项目。静态检查不证明业务已实跑。
