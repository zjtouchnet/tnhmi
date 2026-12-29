# 按件计时的本地培训工程

在空目录写 spec.json、logic.lua，执行一次生成命令。只用字段名，不手配点号和地址。由需求确定页面、风格和实际业务，示例只说明局部语法。

1. spec.json 顶层只写 name 英文、displayName 标题、size 数组 [宽,高]、theme 为 dark 或 light、cycle 对象和 pages 数组。不要写 points 或 fields。
2. cycle.seconds 填 2–6 段正整数秒，batch 填目标件数。cycle.localPoints 每项 [英文名,标题,类型]。active、locked 及每个工序各一个 BOOL，elapsed、count、remaining、target 和分类点用量程足够的整数。停机、闭锁必须关闭 active 和全部工序。cycle 片段如下，按需求替换。

```json
{"seconds":[7,13],"batch":60,
"localPoints":[["active","运行","BOOL"],["locked","闭锁","BOOL"],["a","前段","BOOL"],["b","后段","BOOL"],["elapsed","本件用时","UINT16"],["count","完成","UINT16"],["remaining","剩余","UINT16"],["target","目标","UINT16"]],
"actions":{"start":"guarded","reset":"guarded","pause":{"active":false,"a":false,"b":false},"trip":{"active":false,"a":false,"b":false,"locked":true}}}
```

若每第 N 件特殊，其余普通，在 cycle 增加 `"outcomes":{"every":N,"regular":"alpha","special":"beta"}`，N 换成用户指定整数，localPoints 增加两个同名整数点，alpha、beta 换成实际字段名。每件完成才归类，不另写分类 Lua。不分类则省略。

3. pages 每项如 `{"page":{"ui_code":"home","displayName":"操作"},"design":{"metrics":[["running","运行","active"]],"actions":[["start","启动"],["pause","暂停"],["trip","急停"],["reset","复位"]]}}`。首项首页，自动导航。所有动作 ID 与 cycle.actions 完全相同，按钮仅在操作页。
- design.metrics 每项 [控件ID,显示标题,字段名]，BOOL 状态灯、数值 LCD。跨页用相同字段名。首页可放各工序灯和分类数。
- 进度页 design 例 `{"metrics":[["t","用时 / s","elapsed"],["p","前段","a"],["q","后段","b"]],"timeline":["t","p","q"]}`。timeline 顺序是本页用时控件 ID、各工序灯控件 ID。
- 分析页 design 例 `{"metrics":[["total","已完成","count"]],"share":[["甲","alpha"],["乙","beta"]],"shareTotal":"total"}`。BCG 饼图 2–5 项。分类构成复用 outcomes 字段，总量用 count。完成和剩余图用 count、remaining，合计用 target。
4. 写 logic.lua，按按钮 ID 改函数名，只有 guarded 需要 cmd。生成器处理跨页、暂停、满量和闭锁。

```lua
function advance(s,dt) cycleBatch(s,dt) end
function cmd_start(s) cycleBatch(s,0,true) end
function cmd_reset(s) s.locked=false end
```

5. 执行 `python "技能目录/scripts/project_builder.py" ./NewPanel01 --spec spec.json --shared-lua logic.lua --receipt --check-batch`。替换技能目录和输出名，子目录必须尚不存在。DSH 的 pwsh 同时填 command、description。核对返回的 errors、Review 和分类规则。成功后按返回结果说明交付位置与验证范围，未实跑如实说明。无需读回整个工程或源码。
