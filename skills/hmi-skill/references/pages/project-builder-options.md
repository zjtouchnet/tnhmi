# 本地多页工程补充契约

基础规格见[新建多页工程](project-builder.md)。

**选图**。units、stages 的第二项可填 `{"subject":"储气罐"}`。全工程最多 30 种精确主体，允许同一主体的任一外观。仅选系统图库确认的静态单图，成品保留原短名，回执展示前 8 种。需指定外观或主体有歧义时用 `python "技能目录/scripts/picture_lookup.py" candidates 设备名1 设备名2 --limit 2`，核实后改填短文件名。多态图、需完整预设的图片另按[图库契约](picture-search-file-mode.md)处理，不截单帧。

多行共享脚本优先单独写到 logic.lua，规格省略 sharedLua，生成命令追加 `--shared-lua logic.lua`。保留原稿，只修相关函数。长脚本中断或已有工程需保留手改时，见[共享 Lua 分片与增量更新](../project/bounded-io.md#共享-lua-分片与增量更新)。成品页面内含脚本，不依赖生成目录。

```json
{"name":"Example","displayName":"读数","size":[1280,800],"theme":"dark",
 "points":[[1001,"累计","UINT32",0]],
 "sharedLua":"function inc() local v=tonumber(ui:read('0','LW','0','UINT32',1)) if v and v<4294967295 then ui:write('0','LW','0',tostring(v+1),'UINT32',1) end end",
 "pages":[{"page":{"ui_code":"home","displayName":"读数"},"design":{"metrics":[["count","累计 / 件",["0","1001"]]]}},
          {"page":{"ui_code":"op","displayName":"操作"},"design":{"metrics":[["current","累计 / 件",["0","1001"]]],"actions":[["add","增加"]]},"lua":"function onClickadd() inc() end"}]}
```

- **操作**用 design.actions，最多六个 [英文ID,短标题]。同页按钮、读数、灯和设备 ID 不重名。确认、复位、启停各自独立。故障停机同时更新运行反馈。可选 design.monitor 格式 `{"feedback":["0","1010"],"alarm":["0","1011"],"on":"运行","off":"已停","fault":"故障待确认","unknown":"状态未知","ack":["0","1012"],"acknowledged":"故障已确认，未解除"}`。三路独立二值反馈，无确认流程同时省略 ack 与 acknowledged。

**自定义 Lua** 不用 cycle 时，每个按钮对应全局 function onClick加ID()。任一页可写与 design 同级的 `"lifecycleScripts":{"init":"initPage()","userTimer":"tick()"}`。完整读写如 ui:read("0","LB","1","BOOL",1)。pcall 保护失读，BOOL 仅接受 true、false、1、0 及对应字符串，其他为 nil。显式区分 false 与 nil。仅在初始化标记明确未初始化时写初值。必要反馈未知时禁止启动、确认、复位或累计，保留独立停机，同步时间锚点防止补算。正常慢回调按 os.time() 秒差结算。动作前先结算旧状态。

read 返回字符串，空值不可当零，write 的第四参数是值字符串，返回布尔。BOOL 写 1 或 0 的字符串。百分率用 REAL32 工程值如 90.9。

特殊布局再查[工序、配管与控件组合](page-compose.md)。手排页面用 widgets 代替 design，每项形如 `{"id":"share","type":"pie-chart","x":40,"y":80,"width":500,"height":400,"props":{}}`。自定义导航设顶层 navigation 为 false 并自行连通，否则底部保留 max(48,min(68,高度整除13))。手排页也可用 lifecycleScripts，显式开关和周期优先。

### 运行验收

需要运行文件时，按[设计器验证](../verification/designer-cli.md)用一次 `hmi.py verify 工程 --output 报告目录 --brief --build` 同时导出全部静态页和运行文件。按报告逐页核对，勿先做同一轮无构建校验。仅对改动后的版本重新验收。

在隔离测试副本分别注入抛错、空串和未知值，检查中断时的动作、恢复首帧、恢复后的正常推进及独立停机。另测正常读数下同等时长的慢回调。仅运行已审查的本地脚本。

逐项核对按钮、状态转移、跨页保持、计时及[图表采样](chart-styles.md)。有正式运行端可见 QA 记录时，用 scripts/maintainer/runtime_evidence.py 的 Replay(记录目录, 启动前构建文件的SHA256)，按顺序调用 run.step("记录名","页面ID","反馈控件ID",button="所按按钮ID") 获取读数元组。每份记录对应同名 .json，有按钮时还需 .action.json。独立核对数值和状态。缺记录、读数不可用、版本不符或未运行时明确标为未验收。

对本版生成的整数 `shareTotal` 页，可用 `run.integer_share("首次来数", "stats", "sumLCD", ["甲线", "乙线"], button="nav_stats")`。传入事先核定的页面、总量控件和按顺序排列的分项名，自动核对同一帧的总量、分项、比例条、图表显隐、已显示的扇区文字和空值提示。返回分项整数元组。连续采样没有按键时省略 button。跨帧还应独立核查运行时增长、停机后不变，以及截图中的扇区面积。仅显示数据匹配不能证明像素或业务正确。

固定整拍、同一时间基准、区间内启停状态未改变时，用 `check_rate_window("跨页计数", 前帧元组, 后帧元组, 每拍各项增量)`。从需求独立给出每项增量，停机项填 0。运行项须按相同的正整数拍推进，已知拍数时传 `ticks=拍数`。两帧间要留足至少一拍。全部停机只能证明数值未变。变速、复位、耗尽、饱和等边界另作检查。
