# Lua 脚本建议与 API 查询

先回答“这个调用在我的流程里承担什么”，再查名称；不要把数千项发布声明当教程或全部可调用的函数，也不要把旧例子的 `reviewed/verificationLevel` 当这次工程已经执行的证明。

## 按任务查常用脚本

在设计器连接模式中，`hmi_lua_query` 可直接按任务查脚本建议。知道要做什么时直接查，避免先读取完整 API 目录。

| 意图 | 请求 |
| --- | --- |
| 浏览分类 | `{"mode":"scripts"}` |
| 用中文按需求查 | `{"mode":"scripts","query":"按钮点击后表格追加 10 行","limit":2}` |
| 查看设备和点位脚本 | `{"mode":"scripts","category":"device-io"}` |
| 精确取按点位读写建议 | `{"mode":"scripts","query":"point-by-id"}` |
| 查某个方法的签名与帮助示例 | `{"owner":"CUILuaUtil","name":"readByID"}` |
| 维护旧标签页脚本 | `{"owner":"CTNLuaTab","name":"selByIdx","includeCompatibility":true}` |

建议包含摘要和可直接传给 `hmi_skill_read` 的 `readRequest`。命中后读取所选资料，再用当前工程的真实控件 ID、点位、事件挂接和运行条件补齐输入。资料中的例子用于取材，实际工程的脚本正文用 `hmi_script_read` 或精确的 `hmi_context_prepare.luaTarget`。

离线或文件模式时，可按分类查阅 [脚本建议目录](../../catalogs/lua/script-suggestions.json)，只打开选中条目的 `reference`。

旧接口的精确查询默认返回签名及兼容标记。使用背景和例子见 [Lua 兼容接口与运行日志](lua-compatibility.md)。新脚本用默认推荐目录。表格选中行回填属于当前推荐接口，直接查询 `CUILuaUtil.gridToControl`。

## 标准库离线查询工具

```text
python scripts/lua_api.py ui:read
python scripts/lua_api.py CLuaGridUtil.setHelp
python scripts/lua_api.py CUILuaUtil.allThreadStop
python scripts/lua_api.py CTNHttpUtil.get
python scripts/lua_api.py cutil.trim --max-examples 1
python scripts/lua_api.py --list-owners
python scripts/lua_api.py --search setClickEvent --limit 5
python scripts/lua_api.py --queries ui:read CLuaGridUtil.setHelp
python scripts/lua_api.py --queries-file apis.json --output signatures.json
```

以上从技能根运行，只读包内 JSON，不调用设计器、不联网、不安装依赖。`ui:read` 映射到 `CUILuaUtil.read`；实例变量名 `grid` 不是类型名，写 `CLuaGridUtil.getValue`。大小写和重载保留真实发布目录；构造器内部项可以用 `CLuaGridUtil..call` 查询，不代表页面脚本需要写这种调用形式。

只记得裸方法名时用 `--search`，结果包含真实公开的 owner/method、精确名称及各匹配项的签名。遇到同名 `read` 时根据对象选择。多个精确名称用 `--queries` 或 `--queries-file` 一次查签名。文件内容为 UTF-8 JSON 字符串数组，例如 `["ui:read", "CLuaGridUtil.setHelp"]`，也可用 `--queries-file -` 从标准输入读取。如果同时需要任务文档和控件属性，用 `authoring_context.py --lua` 合并查询。

标准输出默认受 `--max-bytes` 限制。超限时返回 `parts` 和 `nextCursor`，保持查询、输入文件和字节预算一致，以 `--cursor <nextCursor>` 继续读取，直到 `nextCursor` 为 null。`--output <新文件.json>` 保存所选查询范围内的完整 JSON，文件父目录须已存在；有输出文件时直接读取其中所需字段。

## 输出分四层解读

1. `signatures`：当前包公开目录的所有匹配重载，含 returnType、签名内参数/默认值、来源。先确定你要用的重载。
2. `sourceReviewedSemantics`：本轮逐项核对源码后的参数意义、返回、失败和生命周期纠正，来自 [semantic-overrides.json](../../catalogs/lua-api/semantic-overrides.json)。其覆盖是有限且明确的。
3. `examples`：原帮助库示例及前置上下文。`originalCatalogVerificationClaim/originalCatalogReviewedFlag` 只是原目录声明，不是本查询或你工程的验证结果；模板化说明不足以证明语义完整。
4. `executionPerformed=false`：查询没有执行任何代码。没有语义复核的项会显示 `semanticReviewAvailable=false`，不会编造参数含义补满页面。

同名重载要单独看返回值，例如 setHelp 的容器重载为 void，JSON 重载为 bool。精确查找返回全部签名，标准输出默认给一个示例，示例只在 `examples` 中显示一次。查看 `exampleCount` 和 `examplesTruncated`，需要更多示例时提高 `--max-examples`。

## 新旧示例与语言

新任务优先当前精确方法返回的示例及 `scenarios_v2/examples_v2`；旧 `scenarios/examples` 保留兼容和溯源，不把同名旧文件再当第二套最新教程。`en/` 路径不能证明内容已经完整翻译：部分示例仍复用中文正文，部分英文场景省略了设计器准备说明。对照时以当前中文场景的完整前置条件、同一签名与源码修订为准，再按用户语言解释；不因英语说明较短就省略初始化、清理或校验。不删除这些兼容路径，也不把语言或 reviewed 标签当作实际运行证明。

## 学习路线

完整 [练习工程](../../assets/examples/script-workflows/README.md) → [值和错误](lua-values-and-errors.md) → [事件](lua-events.md) → [原生对象/表格](lua-objects-and-tables.md) → [线程](lua-threading.md)。涉及数据库、HTTP、文件或设备写入时，先读相应业务专题和安全前置条件，不能仅凭一个查询成功就执行。

当前已明确纠正：事件没有自动位置参数；tn_ 宏须 CIntent；allThreadStop 是查询而非停止命令；run 共享页面全局表；Grid 容器重载 void；getGrid 返回包装的 GC 边界；setHelp 会重建列宽/标题。更广 API 的深语义没有在本轮全部原生验证，不用“完整解释”掩盖这个边界。

