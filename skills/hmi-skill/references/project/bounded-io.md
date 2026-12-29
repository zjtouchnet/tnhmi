# 小批生成、按需读取与中断续作

从技能根运行示例。把 `work` 换成工程、技能目录之外已创建的私有工作区。工作区可能含点表、代码与回执，只留在本地。每项任务独占一个目录，多个客户端不要共用写入者。

## 先缩小范围

- 找到目标再读正文。工程用 `hmi.py focus`、`objects`、`refs` 或 `trace`。先查页、控件或点位 ID 和版本，复用同版结果。看大文档先定位小节，避免把整套目录、源码证据或示例送进会话。
- 控件先查原生默认，单字段用 `catalog.py controls show button --property text`。动作先查定义，参数用 `catalog.py actions show control.update --parameter property`。确需完整字段或值合同时才加 `--full`。
- 相关问题合成小批。用 `lua_api.py --queries ui:set ui:read` 查签名，需要示例时再查一个函数。图库搜索先用 `picture_lookup.py search 离心泵 --brief`，选中后用 show 查原短名和完整预设。不可把候选摘要当作可写预设。
- 重复查询可把下列对象存成 `work/request.json`，再用 `python scripts/authoring_context.py --request-file work/request.json`。需要多次读取同一大结果时，一次加 `--output work/context` 导出到新目录，之后读 `context.json` 的所需字段。不要重新导出。

```json
{"tasks":["add-control"],"controls":["switch-gauge","thermo","edit"],"properties":["style"],"lua":["ui:set"]}
```

## 大结果

`--max-bytes` 按 UTF-8 字节计，不代表模型 token。一般只读目录和页面查询默认 8192，工程只读查询默认 16384。预算可设 1024 到 1048576。只有本地程序需要完整消费时才用 0。已有的 limit、offset、revision 仍控制业务记录范围。

普通结果保持原 JSON。出现 `paged:true` 表示本次查询结果只返回一部分。按需在**相同只读命令**后加 `--cursor <nextCursor>`，保留预算、输入、业务偏移和版本。每个 part 的 path 是精确键或数组下标列表，value 保留原类型。超长字符串用同路径的 offset 和 text 按字符顺序拼回。nextCursor 为空才是这一批末尾。游标失效时检查来源与版本后重新定位，不要跨版拼接。续读会重新执行查询，大结果需要多次访问时优先使用文件。

写入、导出、恢复和撤销不靠翻页重放。图库预览结果过大时，在新预览目录中保留 `results.json` 或使用指定的输出文件。保留原命令的退出码、回执、计划哈希、工作目录。对已有私有 JSON 先看状态与字段，再取单一子树。摘要不证明验收成功。

```sh
python scripts/response_budget.py work/context/context.json --summary
python scripts/response_budget.py work/context/context.json --path controls data results 0
python scripts/response_budget.py work/notes.md --text --max-bytes 2048
```

## 跨批回执

大工程在 `sequence` 或 `workflow` 命令后加 `--brief`。先核对范围、版本、写入影响、待复核项和计划哈希。需要逐项审查时，在保存前去掉该参数查看原计划。保存后用原工作目录查 `status`，不要为了补看细节重放写入。成功回执只精简对象、引用样例和临时 ID 映射，不改变落盘内容。仍需核对 state、saved 和回读结果。

序列步骤的 tempRefMap 最多展示 16 条。tempRefCount 是映射总数，tempRefOmitted 是未展示数。旧回执若无总数，精简时用 null 表示未知。workflow prepare 的完整映射保存在原工作目录 workflow.json 的 tasks[].context.tempRefMap，按任务 ID 查找。保存后要查具体 ID，用 objects 限定页面并固定保存后的 revision。

输出预算可能包含推理消耗。看到 length 或 max_output_tokens 时，即使可见文本很短，也应先查断点。让模型只返回下一小段结构化数据，重复设备、坐标和绑定由本地程序展开。未完成的 JSON 先校验再使用，不能作为已保存操作。

## 生成器还没写完时

优先复用 `page_builder.py`、点表导入、对象操作和模板。只为缺失逻辑写小模块。先把点表等唯一数据源保存在本地。用循环复用重复控件，Base64、整页 JSON 和大数组由程序生成，避免逐项让模型输出。

需要跨轮编写生成器时，用独立模块作为断点。示例以 `points.csv` 为输入。首次初始化创建新目录；每次传相同的输入文件，可重复指定 `--source`。

```sh
python scripts/draft_parts.py work/build --init core.py screens.py tests.py --source work/points.csv
python scripts/draft_parts.py work/build --source work/points.csv
python scripts/draft_parts.py work/build --seal core.py --sha256 <复核过的摘要> --source work/points.csv
```

- 读取状态后只写 next 指向的文件。missing 表示尚未创建，review 表示已有正文，先读尾部与实际内容，保留手改，缺少什么就补什么。中断后先执行第二条，不重复初始化。
- 每个模块写完再查状态，检查内容、接口和实际行为后才用当前 sha256 确认。脚本只检查 Python 编译、严格 JSON 或 Lua 文本编码，不运行代码，不修改模块。Lua 语法和运行效果另行验证。drafts_sealed 只代表草稿已逐项确认。输入或已确认模块改变时停止沿用旧结果，保留原目录，复核依赖。
- 遇到 max_output_tokens 时缩小下一次写入量，优先拆出独立函数、页面或数据块，避免再次输出同一大段。上下文压缩不能增加单次输出容量。

## 共享 Lua 分片与增量更新

新建多页工程的共用逻辑较长时，先固定 spec.json，再将完整函数按依赖顺序分片。普通短脚本仍用 `--shared-lua`。示例中的文件名由任务决定。

```sh
python scripts/draft_parts.py parts --init io.lua cycle.lua events.lua --source spec.json
python scripts/draft_parts.py parts --source spec.json
python scripts/draft_parts.py parts --source spec.json --seal io.lua --sha256 <复核过的摘要> --check-lua
python scripts/project_builder.py 新目录 --spec spec.json --shared-draft parts
```

续作从第二条开始。直接使用进度结果，不再读取隐藏记录。只补 next，review 时先读该分片，检查它依赖的函数签名和状态约束。已确认的部分不重写。第三条按实际文件逐一执行，`--check-lua` 需要 Lua 5.1 宿主，只编译不执行。全部 drafts_sealed 后才构建，沿用原 `--require-action` 清单。分片在同一作用域按序合并，最终还要检查整体语法、跨页反馈、启动与复位的失读保护。

已有工程只改共享业务脚本时，保留原规格、修改前和修改后三份输入。先核对用户指定的工程。原规格中的 cycle.localPoints、design.pairs 和内部时钟会按原生成顺序解析，不会重排已有点表。只把需要改的业务函数写入原稿的副本，保留全篇其余内容。不要重建用户页面。计划和回执用工程外的专用路径，以下文件名按任务实际替换。

命名点位工程使用 shared_lua_plan.py 生成计划或查证时追加 `--check-local`，校验 s.字段。其他工程省略。hmi.py resume --shared-lua 自动按 cycle.localPoints 选择该检查。

```sh
python scripts/shared_lua_plan.py 工程 --spec spec.json --before 原稿.lua --after 修正.lua --output plan.json
python scripts/hmi.py apply 工程 --changes-file plan.json --receipt receipt.json --brief
```

使用 spec.json、before.lua、after.lua、plan.json 和 receipt.json 时，首选[只读 resume](workflow.md) 的 --shared-lua。宿主可直接消费结果，无需模型重读回执或脚本。短入口的 ready 对应下文 planned，stale、blocked、write_pending 都要停止，不能再走别的路径重新判定成功。

自定义文件名且已有计划、中断或未收到保存结果时，**不要重跑保存**。用原计划及原回执路径做只读检查，即使尚无回执也使用同一个路径。

```sh
python scripts/shared_lua_plan.py 工程 --spec spec.json --before 原稿.lua --after 修正.lua --output plan.json --status-receipt receipt.json
```

- 仅只读检查可将工程参数写为存放计划和回执的同一个私有目录。只查直接子目录中的 project.tnp，按原计划的 projectKey 精确匹配，最多检查 256 个目录项。工程已移动或目录过大时请指定原路径，不按同名工程猜测。写入必须明确指定工程。
- planned 表示仍是保存前的版本。核对 planHash、目标和授权后才可用原计划保存一次。
- applied 表示回执与当前文件相符，继续验收。undone 表示本轮已撤销，不自动再应用。
- review 或失败时保留所有文件。checkpointVerified=false 不能证明本轮已保存，即使脚本哈希匹配也可能有手工修改。不要换文件名重新规划。already_current 只是脚本相同，planWritten=false 表示没有输出新计划。存在写锁或恢复日志按下节检查，页面或点表另有修改先核实。新需求使用新计划和新回执。已生效的逻辑是下一次增量修改的原稿。
- 状态检查不执行工程代码，不证明业务正确。

上面的计划生成命令适用于 1–256 页、原点表及可唯一匹配的共享前缀。超过 32 份待改脚本时用 sharedLuaPrefix 保存一次替换内容和逐页摘要，单独执行一轮，不与其它变更混用。计划上限 8 MiB，变更前后脚本合计上限 16 MiB。review 时先核对独立改动，保留用户修改。already_current 仅说明脚本已经匹配，查原回执，不重复保存。prepared 时审核计划并按权限用 hmi.py apply 保存，核对回执和实际运行。撤销用同一命令将 apply 换为 undo。计划与回执放在工程外私有目录。更大范围使用现有 workflow 分批处理。

### 单函数更新

用户只改一个已知的顶层业务函数时，保留完整共同原稿 before.lua，先查看一个函数。遇到未知依赖，按名称补查相关函数和点位。确认函数名称、作用域、参数不变。after.lua 只放修改后的函数，从 local function 或 function 到对应的 end。不要把整个页面、测试、Markdown 或独立的注释放入。示例命令中的 calculate 换成实际名称。

```sh
python -B scripts/lua_function.py before.lua calculate
python -B scripts/shared_lua_plan.py 工程 --spec spec.json --before before.lua --after after.lua --function calculate --output plan.json
```

有命名本地点时仍加 --check-local。计划中 sharedLuaFunction 只有一份函数变更，各页按摘要锁定。其余函数、按钮、绑定和页面保留。目标不同、缺失、嵌套或多义时整轮停下，核对 conflicts。不能因此用整页替换或自动跳过。检查涉及的页面和保留的业务差异后走上方 apply、resume、undo。resume 会从原计划识别该模式。不要把单函数 after.lua 当作下轮完整原稿，需在工程外将已核实的变更同步到完整原稿的副本。只修改单页的要求不能套用共享更新。

## 工程已经开始改动时

用 [workflow 恢复说明](workflow.md) 中的 `hmi.py resume` 检查原工作目录。未保存的 sequence 需要原 `--steps-file`，给出已记录的 `--work-hash` 防止换用别的输入。ready 需核对计划，waiting 只处理缺失项，applied 查原保存结果，undone 查撤销结果。遇到 write_pending、blocked、stale 或保存状态不明，先处理未决写入、核对手改或修正失败输入。不得自动修复、删锁或换操作号重放。普通文件批次用 [history 与 recover](external-file-mode.md#保存或撤销中断)，设计器内用原宿主操作记录。
