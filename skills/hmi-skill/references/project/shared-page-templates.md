# 共享页面与单机继承

同类工位重复使用一张普通的 `.tui` 和同名 `.lua` 作为公共源。每台设备仍有可单独编辑和运行的原生页面。运行端只读生成出的原生工程。设计器手工编辑不需要安装 Python 或 MCP。

## AI 直接使用 template.sync

先查 `python scripts/hmi.py objects <工程.tnp> --kind page --id overview`。用控件精确查询可缩小例外范围。若已有关联，读取 inheritance。

- template.instanceCount 给出登记数量，instances 最多列出 8 个。instance.changedSinceSync 反映上次同步后的文件改动，sourceChangedSinceSync 核对公共页、Lua 及已登记参数版本。哈希匹配不能证明设备采集可用。
- instance.savedOverridePaths 返回最多 32 条已保存的例外路径，截断时查看 savedOverridePathsTruncated。控件级 widgetStatus 仅描述该控件的保存状态，页级 bindings、Lua 另查页面。遇到 review、映射不一致、缺失文件或新手改要先核对计划。
- 一轮只放一个 template.sync。首次指定 sources 和 instances，已登记的同一族也可以省略 instances。省略时只同步已登记实例，首次没建成的机台必须用原清单补齐。更新公共源已有的普通字段可放入 edits，只允许针对该公共页或其控件的 target 和 set。结构、绑定、脚本改动单独完成后再同步，它们不属于本轮公共字段撤销范围。

下面的例子可在 assets/examples/local-monitoring 的副本执行。把查询结果的 revision 填入 JSON，使用 [对象操作命令](objects.md) 的 prepare、plan、advance。只读检查停在 plan。该例明确沿用本机示范点位，多个真实机台需要分别核实各自点位。

```json
{
  "revision":"<objects 返回的 revision>",
  "operations":[{
    "id":"station",
    "op":"template.sync",
    "target":{"kind":"page","id":"overview"},
    "sources":{"pressure":"1001","command":"1002"},
    "instances":[{"pageId":"unit_a","displayName":"一号机","create":true,"points":{"pressure":"1001","command":"1002"}}],
    "edits":[{"target":{"kind":"widget","pageId":"overview","id":"title"},"set":{"text":"机组监控"}}]
  }]
}
```

已登记实例省略 displayName 或 points 时沿用该机保存值。已登记族的 sources、labels 不一致时需显式提交映射和实例清单。未登记的已有页只有明确授权接管时才能用 adopt。新页使用 create。拒绝嵌套模板和跨模板接管。

保留单机修改是默认行为。仅当用户要求将某个字段重新跟随公共源时，用上一次已核实的例外路径，例如下列操作。不要把整个控件或整页当作字段恢复。

```json
{"id":"restore","op":"template.sync","target":{"kind":"page","id":"overview"},"overrides":[{"pageId":"unit_a","restore":[["page","widgets","title","props","text"]]}]}
```

检查 templateRound.requestedPageIds、instances、deviceWarnings 和 pending。advance 返回 partial 时只报告已确认的页面，集中列出未解决机台，补齐后带新 revision 和原清单在新工作目录重试。已经满足的 edits 仍会核对。全部待处理时 template_pending 不落盘。unchanged 表示没有新写入。若有保存回执，`workflow <工程.tnp> undo --work-dir <原目录>` 一并撤销本轮公共属性、实例页、配对脚本和继承记录。后续冲突保留，重新核查后处理。

## 先判断修改范围

- 用户只要求修改某台时，按[文件模式](external-file-mode.md)直接修改该实例。允许增加、删除控件，改变属性、绑定或配对 Lua。按页面和 `widgetId` 定位，保留其他控件 ID。随后同步会识别这些差异。
- 要修改所有设备时，先查 `inspect` 的 `inheritance` 和 `refs --page` 返回的 `templateInstance`、`override`。这里是最近一次同步的记录。先试算以识别之后新发生的手改。只改公共源中用户要求的部分，再同步。
- `inheritance.overrides` 只统计上次同步已保留的例外。`changedSinceSync` 中的 `page`、`lua` 标出此后内容变化或缺失的文件。`[]` 表示保存的两个文件仍与当时一致，仍需保留已有例外。`null` 或缺少此字段表示无法核对。遇到变化或未知，先重读实例及配对脚本，按控件和属性与公共页对照。只变了排版、换行也可能触发文件变化，不能直接认定整页独立。
- 要换某个用途的数据来源时，按点位 ID、设备、地址段、类型、长度和读写方向核实，更新对应实例的 `points`。查 `refs --point` 中的 `templateRole` 区分模板定义 `sources` 与实例映射 `points`。再核对实际地址引用与独立绑定。
- 逐台核对[点位原生读写方向](../devices/device-point-binding-workflow.md#先分清反馈与命令)。若摘要与 `fields.read_write_type` 冲突，按原生字段判断。反馈点不能选触发写，读写共用地址必须选可读写点。将不满足条件的实例列入 `pending`，其余实例继续同步。不要用第一台设备的地址补缺。
- 仅有文件读写能力时，直接按下述映射及继承规则编辑原生页，保留当前手工差异。没有可靠基线时只改明确指定的字段，列出不确定项。不要自行伪造继承状态或撤销回执。

## 首次建立映射

用 `python scripts/hmi.py inspect <工程目录>` 取得 `projectId` 和 `manifest.projectKey`。把计划存在工程外的私有工作目录。下面按 `assets/examples/local-monitoring` 的页面结构示范，假定已在工作副本的设备文件中核实第二台的点位 2001 和 2002。原样例仅内置 1001 和 1002，不能用示例 ID 代替现场数据。

```json
{
  "projectId": "从当前工程读取",
  "projectKey": "从本次 inspect 读取",
  "template": "overview",
  "sources": {"pressure": "1001", "command": "1002"},
  "labels": {
    "title": "{{displayName}} · 压力监控",
    "pressure_range": "压力读取 {{pressure_value.readDevice}}",
    "command_hint": "指令 {{command}}，反馈 {{command_value.readDevice}}"
  },
  "instances": [
    {"pageId": "unit_a", "displayName": "一号机", "create": true,
     "points": {"pressure": "1001", "command": "1002"}},
    {"pageId": "unit_b", "displayName": "二号机", "create": true,
     "points": {"pressure": "2001", "command": "2002"}}
  ]
}
```

一个计划包含同一模板的 1 到 64 个实例。`sources` 记录公共源中各用途的真实点位 ID，`points` 必须覆盖这些用途。一个源地址只对应一个用途。名称不得含点或占用 `displayName`。新页用 `create`。接管已存在的副本必须明确指定 `adopt: true` 并先核对试算。与原模板相同的字段会跟随新映射，其他差异沿用本机值。不要把无关的同名页面当成副本。

`labels` 的键是文本标签的控件 ID。按用途插入该实例的映射地址，按 `控件ID.readDevice` 或 `控件ID.writeDevice` 插入控件当前实际地址，包括独立绑定。只替换已声明的标签。检查其余提示文字、按钮与导航是否仍然适用。

```text
python scripts/hmi.py sync <工程目录> --changes-file <计划.json> --dry-run
python scripts/hmi.py sync <工程目录> --changes-file <计划.json> --receipt <新回执.json>
python scripts/hmi.py refs <工程目录> --page unit_b --widget pressure_value
python scripts/hmi.py refs <工程目录> --point 2002
```

试算不落盘。保存时指定 `--designer` 或 `TN_HMI_DESIGNER_PATH` 可自动预览实际改动的页面。核对 `instances`、`pending`、`files` 和预览结果。部分实例可完成时，先保存可确定的部分，集中询问剩余的设备、用途和写入权限。没有变更时不生成新回执。对缺失、类型不符、未映射地址及可识别的直接 Lua 读写，不借用其他机台的点。动态调用、别名、拼接地址和自定义脚本仍需人工或独立仿真检查。

首次同步或补齐缺项时保留工程外的原计划。核对返回的 `mappingScope` 和 `requestedPageIds`。

- `submittedPlan` 表示本次提交的实例。即使 `success=true`，仍可能只有部分实例完成。若 `allRequestedResolved=false`，补齐 `pending` 中的点位或权限，核对原计划中的创建、接管和恢复继承范围，再用 `--changes-file` 和新回执重试。已完成的实例继续按保留单机修改的规则同步。
- `savedInstances` 表示 `--template` 仅检查已登记实例，`allRequestedResolved=null`。首次缺点而未创建的页面不会自动出现。即使本次 `pending=[]`，仍须对照原计划逐页核实。
- 检查 `deviceWarnings` 的页面、用途及点位。禁用设备可以显式映射做离线设计。遇到 `deviceDisabled` 或 `deviceEnableConflict` 时单列说明，不自动启用或宣称现场采集成功。

### 相同地址的绑定与复核

- 同一个字里的不同标志位可以分配给不同用途。对齐设备、地址段、地址、类型、长度和 `bitStart` 后再同步。源点与目标点的类型、长度和位偏移必须一致。查询 `refs --point` 时，`sameAddressPoints` 是共用基础地址的点数，`overlappingPoints` 包含当前点和不能排除范围重叠的点。互不相交的位段分别列出引用，整字读取与重叠位段仍需复核。
- 同地址、同布局的别名靠原有点位 ID 区分。仅有地址且命中多项时，将该实例留在 `pending`。若控件同时带有 ID 和地址，先核实它们是否一致。不要为了消除歧义给未经确认的字段补 ID。
- 页面 `bindings[].variableId` 支持本地地址简写及 `EXTERNAL:` 描述符。按[运行时读取顺序](../devices/bindings-and-value-sources.md#判断运行时实际读取哪个来源)先解析实际类型，再匹配全工程唯一的已登记来源。实例中写入该用途对应的目标点 ID。地址歧义、用途缺失或读权限不符时，保留原实例并核对 `pending`。
- 模板新增的页面绑定可能遮蔽单机的 `readDevice` 或图表、表格列。若同一控件、同一属性的独立读源会被覆盖，该实例暂停同步。核对 `trace` 中的实际生效点和写入目标。需要保留单机差异时调整公共绑定范围，仅在明确要求恢复继承时使用 `restore`。
- 实例手工添加的共用写入会跟随读地址。合并可能改变命令目标时，该实例保留原状，其他实例继续同步。先确认命令和反馈的用途，选择明确的独立写入目标，或按用户明确要求恢复相应绑定的继承后重试。

## 接手已同时改过公共页和实例的工程

内置 AI 或其他文件编辑器可能已把同一次改动写到多个页面，但没有更新继承记录。如果在此时直接第二次修改公共源，实例的中间值可能被当成单机修改。应在公共源仍是上一轮结果时完成核对。

1. 有离线命令时，先运行 `python scripts/hmi.py sync <工程> --template overview --checkpoint --dry-run`。核对已有批次和单机例外。不得仅凭多台设备文字相同推断继承。
2. 确认本次只需记录现有差异时，执行 `python scripts/hmi.py sync <工程> --template overview --checkpoint --request-dir <本轮私有目录>`。这只更新继承记录。存在待写页面、Lua 或 `pending` 时不写入，先核对差异，不能自动改用普通同步。若公共源已经再次改动，必须根据上次实际保存证据或用户确认逐项处理冲突。
3. `baselineUpdates` 列出需要更新记录的实例。即使 `files` 为空，继承记录也可能已保存并占用一批。`history` 中的 `templateBaselineCount` 和 `nextPlan` 可用来确认下一批编号。修改公共源并同步时沿用同一个 `--request-dir`，整轮撤销会一并恢复记录。

仅能直接读写文件时，先读当前公共页和实例，逐属性核对修改前值、已有例外和本轮要求，保留不确定的单机改动。不要手工改写继承记录。交接时注明哪些公共属性已联改、哪些实例独立、是否已更新继承记录。

## 重开、同步与恢复继承

工程源目录下的 `.tn-ai/templates/<实例ID小写>.json` 保存基线摘要、用途映射、动态标签和差异路径。复制源工程时一起保留，勿手改。更新公共页后执行以下命令。换目录后显式计划需要重新读取 `projectKey`。

```text
python scripts/hmi.py sync <工程目录> --template overview --dry-run
python scripts/hmi.py sync <工程目录> --template overview --receipt <另一份新回执.json>
```

按控件 ID 和属性继承。地址对象、事件数组、位置数组及整份配对 Lua 分别作为整体。单机删除的控件保持删除，单机新增控件保持独立。要恢复某项，沿用完整映射，只在目标实例中加一次 `"restore": [["page","widgets","pressure_value","props","readDevice"],["page","widgets","pressure_range"],["lua"]]`。仅传用户要求恢复的路径。下一轮不继续携带 `restore`。新旧公共用途定义不一致时，先检查各实例再提交统一的计划。

原生实时趋势的 `chartBindings`、动态表格的 `gridBindings` 均按每项稳定的 `id` 识别。单独改动一个系列的 `binding` 后，名称、颜色和其他系列继续继承。反查点位时核对 `bindingCollection` 和 `bindingId`。只恢复压力系列的读源可以用 `"restore": [["page","widgets","trend","props","chartBindings","pressure","binding"]]`。工程文件中仍保存完整数组，不能把 ID 当数组下标。自定义表格还要核对 `gridBindingCells` 的行、字段和绑定 ID。图库 SVG 的 `json-value` 整表另按[图片与图表数据绑定](../pages/picture-data-binding.md)处理。

公共模板删除并重新加入同一 ID 的列或系列时，保留单机独立修改的属性，其余字段跟随公共版本。单机主动删除的项不自动重建。恢复某一项的 `binding` 时使用该设备当前的用途映射。缺少稳定 ID 时先核对，已有的整项覆盖不自动推断成局部修改。

有多份工程或盘符别名时，命令使用目标目录的真实路径。回执及私有恢复资料保存在工程和技能包之外。遇到 `project_busy` 先等当前保存结束再重新读取。若进程意外中止且 `.hmi-task.lock` 仍在，按[保存或撤销中断](external-file-mode.md#保存或撤销中断)核对本次输出回执，不删除锁或重放计划。

### 人工分组和删除后的引用

- `group_id` 属于当前页面。若模板新增组与手工独立分组碰巧同号，且没有共同继承成员，保留人工组并将冲突实例列入 `pending`。其他可确定的实例继续同步。先核对分组成员，再给新增组选择可用编号，禁止只按相同数字合并。
- 删除模板控件后核对各实例自己的 Lua、按钮动作和事件引用。模板新增逻辑也必须检查目标在各实例内是否仍存在。单机删除的控件保持删除，不能靠自动补回控件来掩盖断开的引用。跨页面同名事件不能替代本页的 `event.invoke` 目标。
- 遇到冲突先列出页名、组号或缺失的控件与事件、受影响的单机修改。集中确认不能确定的部分，修正后仅重试待处理实例。再次同步应没有额外写入。动态生成的 Lua 名称需结合实际运行读回检查。

## 整轮撤销与验收

`python scripts/hmi.py undo <工程目录> --receipt <本轮同步回执.json>` 撤销这次同步。回执旁的 `.undo.json` 含受影响文件的原文，只留在本机私有目录，不上传、不放入工程。成功时生成 `.undone.json`。后续无关属性保留。同字段冲突、脚本另有编辑、新建页已被手改或存在其他依赖时，先核实冲突，不能强制覆盖。修改公共源本身属于它原来的编辑轮次。

最后保存读回，检查两台设备的显示、操作与反馈。用不同的本地模拟值分别验证，观察另一台的命令值是否保持不变。模板同步只处理页面、绑定与配对脚本，设备创建、历史、报警、配方、首页和导航仍按工程要求单独核对。静态预览无法证明实际动作。
