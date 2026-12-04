# 单次获取本轮需要的信息

当前工程的选定页面/设备摘要、Lua业务模板及跨文件标量/脚本差量，使用 [Lua任务助手](lua-tasks.md)。`authoring_context.py` 只提供本轮契约资料；不要将它的目录内容当作当前工程数据，也不要为已知字段的小修改重复取两套摘要。

CLI 默认 `--detail compact`：返回本轮路由、指定字段和精确 Lua 信息，不复制参考全文或全部默认 props。已知字段的小修改直接用 page_builder inspect/update，不需要此命令。复杂专题加 `--detail full`，下述完整分块规则仅用于 full；全部功能与原文保留，精简目录不能代替业务契约。

例：`authoring_context.py --tasks modify-control --controls edit --properties formatConfig decimalPlaces`。有实际 hmi_picture 库时，compact 的 --picture-query 优先有界数据库元数据查询，只在选定后取完整 preset。

宿主工具输出存在上限；不要依赖大量输出不被截断。多功能任务建议加 `--output`：脚本将完整文档和JSON记录输出为每份不超过40,000字节、1800行的 Markdown（通常2–4份），返回 mustReadParts 列表。直接逐份各读一次，不要再拆成更多文件；避免大输出被截断后再翻找目录。文件只写工程的隔离暂存目录，不修改技能库，不覆盖旧上下文。无 --output 时直接返回紧凑JSON，仅适合小查询。

多功能页面不必逐份工具调用读取十几份文档。一次调用 `scripts/authoring_context.py`，按任务索引去重返回完整 mustRead 文档、控制默认配置、图片 preset 和精确 Lua 签名。

只修改已有控件时，用 `--tasks modify-existing-project modify-control` 同次取得增量保护与 `page_builder.py update` 契约；不需要为了读取 update 的说明再查询新增控件任务。仅当当前值/枚举/字段含义需要核对时，同次加 `--controls <精确类型>`，或定向读对应属性专题，不重复读取整份创建流程。

```text
python scripts/authoring_context.py --tasks create-basic-project add-control choose-or-replace-picture --controls label button lcd switch-gauge pipe picture --pictures assets/examples/picture-lookup/requests.json --lua ui:read ui:set ui:setClickEvent --output <工程绝对路径>/.tn-ai/context
```

`--pictures` 是请求 JSON 文件，可将全部选图需求合并到同一文件（最多30项）；相对路径按当前工作目录解析。控件类型、Lua查询、任务均最多20个，只传本轮真正需要的功能。业务功能追加任务 `configure-alarm-history`、`configure-recipes`、`configure-pid`、`configure-timers`、`configure-security`、`configure-external-services` 等。失败项返回具体查询结果；不能忽略 `success:false`。

不需要指定 kind/group/limit 时，直接 `--picture-query "离心泵" "设置图标"`，脚本内部组成一次 batch；不必先写请求文件。该选项不能与 --pictures 同用。精确分组或比较多个候选仍用 JSON请求文件。

`--controls` 同时接受空格分开的多个参数和逗号分隔的单个参数，例如 `--controls label button pipe` 或 `--controls "label,button,pipe"`；展开并按控件类型不区分大小写去重后最多20项。混合写法也在展开后检查上限，避免逗号列表被当作一个未知类型。

返回的 documents 是完整文档，不是模型摘要。阅读这批内容后，不再用 read 重复读取这些文件。每种图片结果已带完整 preset/原名/预览；只能读对应合页或单图确认外观，不再搜索索引、源码和整个图库来重找同一个候选。已返回 exact 默认值时，不重复查看几百行历史示例验证同一字段。

首次工作流：一次任务上下文 → 一次初始化/复制合适例子并写真实工程 → 离线检查 → 设计器导出目标页 → 读取 PNG → 必要时针对性修复。不要把工作停在 todolist 或不断收集背景资料。需要新业务行为而文档缺失、有明确矛盾或检查失败时，仍允许顺着返回的专题、源码证据补查，不能为了速度猜字段。

Windows 多行 JSON/Lua 优先文件写入工具；执行 Python 辅助转换时写工程内 `.tn-ai/` 脚本再运行。不要反复用带引号、美元号和正则的 `python -c` 拼接 PowerShell 命令；也不要把未声明的临时脚本散落到别的工程或安装目录。工具叫 `bash` 不代表 Windows 宿主安装了 Bash/GNU 命令；文件读取、搜索优先本轮开放的宿主工具或技能 Python 脚本，不默认执行 shell 的 `grep/head/sed`。`grep/glob` 若被宿主隐藏，不尝试调用；明确 unavailable 后不重复调用，使用已知目录入口或本节批量上下文，不自行调整权限。命令失败先看真实 shell 与退出码，不将“命令不存在”归因为工程或模型服务故障。

Lua 示例查询必须包括对象/类：`ui:read`、`ui:set`、`ui:setClickEvent`、`ui:setValueChangeEvent`。不能用 JS 的事件属性或裸 `setClickEvent` 推断 Lua 调用；注册的回调必须是全局函数，并保留已有事件绑定。

`--lua` 后可以用空格列多个方法，也接受一个逗号分隔的参数（如 `--lua "ui:read,ui:get,ui:set"`）；会逐个精确查签名并去重。只写方法名，不把包含参数的整段函数调用当作查询。任务ID只是本次要读的资料范围，不会授权修改用户未请求的脚本或业务。

布局先尊重外观授权：普通新增且只指定文字/位置时，用原生 `defaultProperties`，不主动传 `textStyle` 或改变字号/单位；不是看到“新增”就套视觉设计字号。用户明确要求视觉设计或给出参考画面时，新建 label/button 才可明确 `textStyle.unit:"px"`，字号与页面几何都是逻辑像素；省略 unit 时默认是 pt，96 DPI 时约乘96/72，不能把 size=20当20px。已有控件保留原单位，不擅自换算。中文可按每字约一个像素字号再留20%余量估算，实际仍受字体和DPI影响；长说明增宽、拆行并加高或分开标题与地址字段。授权视觉设计的常规说明可参考16px起，较小字号需按画面实际可读性确认；这不能覆盖普通新增的产品默认9pt，也不能靠反复缩字掩盖布局问题。任何 `check success=true` 都不能替代 PNG 视觉检查。
