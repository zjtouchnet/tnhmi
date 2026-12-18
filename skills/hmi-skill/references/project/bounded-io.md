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

## 工程已经开始改动时

用 [workflow 恢复说明](workflow.md) 中的 `hmi.py resume` 检查原工作目录。未保存的 sequence 需要原 `--steps-file`，给出已记录的 `--work-hash` 防止换用别的输入。ready 需核对计划，waiting 只处理缺失项，applied 查原保存结果，undone 查撤销结果。遇到 write_pending、blocked、stale 或保存状态不明，先处理未决写入、核对手改或修正失败输入。不得自动修复、删锁或换操作号重放。普通文件批次用 [history 与 recover](external-file-mode.md#保存或撤销中断)，设计器内用原宿主操作记录。
