# 独立文件模式的定向读取与批量编辑

适用于能读写工程文件的第三方 AI 和独立 DSH。受设计器管理的只读或草稿目标遵守会话权限。

无命令行时，先读指定 `.tnp` 的 `paths`，在对应目录按稳定 ID 查找所需的页面、设备或点位。读取包含该 ID 的最小完整对象及其引用，只改命中字段。脚本查同目录同名 Lua 的实际回调。按[纯文件流程](external-file-mode.md#仅用文件读写完成一轮)保存和复核，接下来各项命令均可跳过。

有命令行但还不知道目标路径时，先用 `python scripts/hmi.py inspect <工程>`。已有文件和目标 ID 时可直接读取，无需额外扫描工程。多文件任务分别使用各自的 SHA-256，页面和脚本也有各自的版本。

已知页面和控件时，用 [`hmi.py trace <工程> --page <页面代码> --widget <控件ID>`](external-file-mode.md#从一个控件看动作和反馈) 查事件、函数、点位和反馈去向。沿结果中的行号或属性路径读取原文。核对外部影响再按 ID 使用 `refs`，不把同名控件跨页拼接。

## 小修改优先定向读取与同页批量

本节的文件脚本命令用于独立文件模式；设计器连接模式保留相同业务契约，通过实际 MCP 的定向读取和批量变更执行，不运行这些命令覆盖实时工程。
1. 已有控件：用 `page_builder.py inspect` 一次读取目标 ID 和本轮字段，取得真实 hash。已有资料未变时直接复用，不重复读整页/历史示例。
2. 同页同类修改合并进一次 `page_builder.py update`；新控件也批量创建，默认值由脚本补齐。模型不逐控件抄整段 JSON，不并发改同一文件。详见 [批量输入](../pages/page-builder.md)。
3. 有知识缺口时才查询，例如 `python scripts/authoring_context.py --tasks add-control --controls label button --properties text textStyle`，默认 compact。`--tasks` 必填；新增控件用 `add-control`，修改用 `modify-control`，不是填写控件类型或用途。已知要补完整默认时，复用结果的 `fullQueryBatch` 一次查询多个类型，不逐项重查。需要完整专题再用 `--detail full`；返回目录不是语义验证，不能据缺少某字段删掉合法数据。
4. 图片统一用随包静态 `hmi_picture_query.exe` 批量查询 **hmi_picture 数据库**，一次返回完整 typed preset、注册参数和状态组，不依赖 Python、不再重复查预设；已知短文件名直接精确查询。技能不附带图库缩略图或合页，必要时用同工具 `preview` 按需导出；案例效果图只用于学习布局。完整合并选中 preset，保留所有状态与注册类型，不扫描全库。见 [图库查询](../pages/picture-search-fast-path.md)。

已给出的脚本或专题路径直接相对技能根读取，不先 glob 确认。DSH 的 glob 将搜索命令运行在会话工作目录；技能根在工程外时，`scripts/*.py` 等带目录前缀模式可能未命中，不能据此判断文件未随包。确需定位只用已知文件名（如 `catalog.py` 或 `**/catalog.py`）一次，命中即读，不再列整个技能树。需同时取得多个控件默认值时，用一次 `python <技能根>/scripts/catalog.py controls show-many switch-gauge bit_lamp pipe`（类型换成本轮真实列表），默认 compact；复用完整 typed defaults 和语义路由，不逐项重复 show。已有完整结果不因换按钮或修改文案再查询默认值。

跨文件修改可直接编辑相关原生文件，并参考[任务助手](../project/lua-tasks.md)的可选摘要、标量差量和错误回执；自定义业务确需Lua且模板适用时才取按钮/读写/刷新模板，不为普通脚本编辑增加规划层。助手内部Lua不是工程必须新增的Lua，不需要启动设计器。已有同页page_builder快路径保留，小修改不额外做摘要；错误先看code和回执，只重算冲突部分，不重放已派发或结果未知的按钮/写入。

读取含中文的技能说明或工程文本优先用原生 read；Shell 返回乱码时不要据其猜语义或改源编码，按[文本编码边界](../pages/page-builder.md)处理输入与输出。

Lua 已知方法先用 `python <技能根>/scripts/lua_api.py --queries CSelectHelp.addFieldMult CSelectHelp.addStringLine5 CSelectHelp.valueString` 一次取所需签名（替换为真实方法）；需要某个例子时再用 `lua_api.py CSelectHelp.addStringLine5 --max-examples 1`。不要为几个方法读取整个 owner 示例JSON或grep整个技能树；单份owner文件可能数百KB，会挤入无关上下文并触发长时间整理。没有Shell时先grep精确apiId定位，再用read的offset/limit只读目标例子。

以上脚本以本轮确有 Shell/命令执行工具为前提。只有 read/edit/write 的会话不假设能执行 CLI，也不把命令交给用户当作已完成：按真实控件 ID 定位后，用 read 的 offset/limit 读包含目标完整块的最小范围，按唯一 ID 上下文做同轮精确 edit。DSH 编辑前先等待该文件的 read 成功，再发依赖它的 edit；旧轮对话里的代码不代替本轮读取，不并行派发 read 与依赖它的 edit。若返回 file has not been read，先读取目标再修改，不原样重试。不要为几个属性反复读整页或全库；无本轮能力的工具明确说明，不编造执行结果。

