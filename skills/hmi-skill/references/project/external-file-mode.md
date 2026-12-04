# 外部文件模式：小上下文、单次差量

本模式仅适用于已明确授权直接编辑所选工程的任务，不要求普通设计器窗口运行；同一套 DSH 可提供此入口，不需另一套程序。当前工程文件是权威数据。只有本轮插件确实公布对应工具时才用 `hmi_project_context` 读会话工程/技能版本/`replyLanguage`、`hmi_preview` 看效果、`hmi_native_query` 查契约；这些是条件性的只读能力，不凭文档名称猜调用或参数。未发布时使用本轮确有的文件/CLI 工具，图库 CLI 见[文件模式选图](../pages/picture-search-file-mode.md)。编辑使用实际开放的 read/edit/write 能力，沿用先读后写和冲突保护；已有批量助手按需选用，不能绕过已拒绝的操作。以下 CLI 路径相对技能根。

只有请求实际运行验证时才使用独立的 [编译和运行工具](dsh-runtime.md)；不要直接执行旧 `--compile` 命令，它会按名称结束其它 tn_app。运行工具不开放普通 MCP 写入/部署权限。

从空工作目录创建时，`hmi_project_context` 的 `projectStatus:"empty"`、`manifest:null` 是正常入口，
仍以返回的本会话 root 为边界，用 `hmi.py init <root> --into-workspace` 创建，再重新取得上下文。
构建、预览和原生工程查询仍须已有唯一合法 TNP；不要让用户先手工建工程，也不绕过已有文件保护。

先核对本轮可用工具，不能只因技能提供脚本就假定会话有Shell。有Shell时按下述inspect/update快路径；只有read/edit/write时，按工具支持的offset/limit读取真实目标控件块，使用含稳定ID的唯一上下文做精确修改。不要读完整大页来改几个标量，也不要把无法执行的命令交给用户后声称已完成。文件/行范围变化后重新定位，不重放过期上下文或用全页replaceAll修改同名键。

## 按钮与脚本直接编辑

“原生功能”同样由AI直接编辑文件：已有跳转、绑定、写算法、配方/系统actions修改真实`.tui/.tnp`；需要自定义业务逻辑才编辑配对`.lua`。先按[按钮与脚本工作流](../logic/script-and-button-workflow.md)确认唯一事件入口，查本轮确需的方法，不为每个按钮加载整个Lua目录或生成脚本。沿用实际专用按钮、V2事件或原有回调，不重复执行同一副作用。

## 控件和页面结构直接编辑

控件增删复制/分组以及页面新增、复制、改名、删除，按[结构文件编辑](../pages/structural-file-editing.md)使用现有文件工具直接改 `.tui/.lua/.tnp`。任务入口为 `modify-control-structure` / `modify-page-structure`；已有新增和属性修改仍可用 `page_builder`，它未提供的结构操作不编造新命令、不改成运行Lua。同文件合并编辑，身份变化只同步真实使用方，保留其它数据；不把普通文件模式换成内部MCP写入。

## 设备与点位配置

涉及设备增删改、点位批量及绑定迁移，按[联动流程](../devices/device-point-binding-workflow.md)用 `hmi_tasks.py device-inspect` 取目标 ID、引用和快照，再用 `device-plan/device-apply` 一次规划与提交。Lua 处理结构和绑定，Python 只适配文件、JSON、hash；不逐点调用模型。删除与禁用分开；地址运算限 LOCAL/通用 Modbus TCP，动态 Lua 和有歧义引用需要明确处理，不能声称全引用自动重构。

新增 `device/*.json` 或修改设备/点位参数，不等于使用 Lua 协议客户端。
新增选 `authoring_context.py --tasks add-device-and-points`；已有设备/点位修改选
`--tasks modify-device-and-points`，绑定选 `--tasks bind-control`。这些分类统一读取联动流程，不逐个重复请求相同上下文；支持的结构修改最终使用同一 `device-plan/device-apply`。只有请求确实要写 Lua 通信代码时才查
`CTNLuaModbus` 等接口，不因设备采用 Modbus 就先查 Lua API。

已知驱动、型号及 metadata 接口时，`device-plan` 会取得对应 typed 默认草稿，无需预先重复查询。需要核对参数或处理 readiness 时才精确查询，例如：

```text
python scripts/catalog.py devices show modbus_tcp --model "Modbus TCP" --interface Ethernet --draft-mode metadataPreset
```

只有型号/驱动未知才先 `devices search`；无 Shell 时按设备目录索引精确读取 profile，
不 grep 全技能库找例子来代替所选型号的配置资料。草稿仍须按其 readiness 补齐用户值，
不将默认片段当作完整设备或通信成功证据。

支持范围内的修改先用 `device-inspect` 取目标摘要与引用，Lua规划器读取实际完整源并保留未请求参数、点位、成员、未知字段和稳定 ID。只有摘要缺少本轮必需的当前字段时再读取该目标片段，不默认把整个设备 JSON 送入模型。
仅禁用整台 dev 不必重新生成默认草稿，也不改点采样：按
[设备启停契约](../devices/drivers-and-connections.md#整台设备禁用)同步两个状态字段，
保留现有设备/点位记录。类型、地址或型号变更时再查对应段和限值。

## 已有控件：只读目标，一次更新

跨文件改动另见 [Lua任务助手](lua-tasks.md)：`hmi_tasks.py summary/plan/apply` 把选定页面、设备和配对 Lua 合并处理，返回可追溯 hash；`template` 生成具名业务函数，`recovery` 保留原失败并区分已派发步骤。只改一个页面仍使用下面的 inspect/update，不额外读取工程摘要。

```text
python scripts/page_builder.py inspect --page <工程>/pages/home.tui --ids title confirm --properties text textStyle
```

返回目标 ID、类型、几何、指定 props 的实际值/exists 和整页字节 SHA-256。属性名是字面键，`bcg.commandKey` 不拆成对象；没返回的属性不是不存在，不据精简结果重建控件。

将所有目标放在一个小输入计划；同页修改并新增控件时，`changes`和`widgets`可以放在同一次update中：

```json
{"changes":[{"id":"title","props":{"text":"运行总览"}},{"id":"confirm","props":{"text":"确认"}}],"widgets":[{"id":"maintenance","type":"button","x":600,"y":90,"width":150,"height":36,"props":{"text":"维护"}}]}
```

```text
python scripts/page_builder.py update --page <工程>/pages/home.tui --expected-sha256 <inspect返回hash> --spec <工程>/.tn-ai/changes.json
```

也支持 `--spec -` 的 UTF-8 stdin；宿主不便安全传 stdin 时用文件，不反复拼接 PowerShell 引号。输入计划不是新页面格式。

helper输入中，修改项用`changes[].id/props`，新增项用`widgets[].id/type`和顶层几何；不要写`newWidgets`、`widgetId/widgetType`。后两者是输出TUI的原生字段，不是helper输入别名。完整输入根键仍为`page/widgets/changes/lifecycleScripts`；校验失败先按错误修正输入，不能把整份helper计划直接保存为TUI。

- 同 ID 多个字段放在一条 change 内，同页目标合并成一次 update，不逐控件调用模型 edit。
- 对象递归合并，ID、未知字段、原绑定、未请求属性和配对 Lua 保持。数组是完整替换，先读取原数组并保留未请求项，状态图不能截成单状态。
- hash 不符、目标缺失/重复或非法类型时检查实际差异，不关闭保护、不重放旧快照。成功只表示文件已写。
- 需要严格 oldValue 的标量修改仍可用 json_delta；普通对象属性用 page_builder，不另造转换脚本。

## 确有知识缺口才取上下文

```text
python scripts/authoring_context.py --tasks modify-control --controls edit --properties formatConfig decimalPlaces
```

默认 compact 返回路由和选定字段，不把全部 mustRead 正文和默认 props 灌入本轮。复杂专题或契约缺失时按返回路径读取；`--detail full` 可取完整资料，功能不删除。已读且版本未变的资料复用，不重复读取整个技能、例子、图库和历史。会话沿用 DSH 原生历史存储，工作摘要不替代当前文件 hash；不直接编辑、搬迁或清理宿主历史。

`--tasks` 是必填的任务路由：新增控件选 `add-control`，已有控件修改选 `modify-control`；`progress` 等控件用途不是任务ID。精简结果中的 `controls.data.fullQueryBatch` 合并了已解析类型，需要完整默认值时执行这一个命令；若直接用page_builder补默认且已有所需字段，不必再完整查询。单项 `fullQuery` 保留兼容，不要求每项各执行一次。

浮点只读格式例子：`props.formatConfig:{"type":"float","precision":2,"dataFormat":"real32","decimalPlaces":2}`。精度按用户需求，不改原地址、readDevice/type/length 或单位；顶层 decimalPlaces 不能单独保证所有显示路径。精确字段含义仍查对应契约。

Lua 要查实例、参数/返回值和作用域：`ui:getSysVar` 不能改写成 `CUILuaUtil.getSysVar`。子页 ui 查找只在当前 PageHost，不能假定能隐藏父容器；查宿主/生命周期契约，复用已有父页协作机制，不盲目新增定时器或导航停止业务。

仅当本轮文件模式插件确实发布 `hmi_native_query` 时，查询已发布 Lua 接口可使用
`hmi_native_query({"method":"hmi_lua_query","arguments":{"query":"recipe","limit":5}})`；
当前原生参数为`query/name/owner/limit`，不传`q`。仍以所装版本实际schema为准；宿主在精确参数
校验报错时会附回该方法的真实inputSchema，不自动重试，按它一次纠正请求即可。不要因参数错误
转去扫描整个Lua源码目录。`hmi_event_query`只属于设计器打开的有效事件草稿，不用于普通工程。

## 原生会话压缩与继续编辑

长会话沿用 DSH 实际提供的原生上下文整理机制；只在当前宿主声明了对应入口时操作，不猜测斜杠命令，也不是发送一条“请总结”消息。不假设文件工具能控制会话界面，不为普通小修改强制压缩；保留用户选择的模型，不擅自换付费模型。

原生摘要减少送给模型的上下文，不表示删除旧历史，也不把旧文件快照变成当前值。摘要完成后在同一工程/会话按前述 inspect/update 路径重新取得本次目标和 hash；不要重读全部历史或重建工程。手动整理成功与普通续作不等于自动阈值、取消、断线或重启恢复均通过；失败先观察当前会话状态，不因等待超时重复派发。

## hmi_picture 数据库优先

```powershell
$picTool = Join-Path (Split-Path $env:TN_HMI_DESIGNER_PATH) 'AI/resources/tools/hmi_picture_query.exe'
& $picTool search '离心泵' --limit 3
& $picTool show '000_centrifugal_pump_0.svg'
& $picTool batch --requests '<工程>/.tn-ai/pictures.json'
& $picTool preview '000_centrifugal_pump_0.svg' --output '<工程内已有目录的绝对路径>/pump.png'
```

原生工具在外部 AI 的 `resources/tools`，与本技能目录同级，不要求系统 Python。用 `TN_HMI_PICTURE_DATABASE`、设计器旁的 `ini/hmi_picture.db` 或 `--database <实际库>` 定位。搜索是只读参数化 SQL，完整预设只读取候选状态的有界登记JSON，不读/解压图像载荷、不加表/索引、不启动设计器。候选在 `results[].items[]`，已知原名走精确查询；整批复用状态头缓存。preview复用已有查看器，单张PNG输出后退出。参数边界与预览规则见 [图库查询](../pages/picture-search-fast-path.md)。

search/show/batch均一次返回完整 `items[].preset`、parameters、states和stateGroup；`presetComplete:true / presetReadRequired:false`，不再调用picture_lookup.py或逐候选再次show。复制整份preset到控件props并使用recommendedWidgetType，保留原ID/几何/绑定/动作；若已使用page_builder，不再填写会重复查图库的picture辅助键。stateGroup包含所有原名及每个状态自己的pic_options，不按编号猜PLC含义。缺失/损坏登记信息直接报错，不输出半组成功；普通未登记多态的图片按原生单图回退，不猜后缀组。技能不含图库快照；查询失败不得回退旧资源清单。

## 验证遵循当前请求

性能记录使用 DSH 原生日志/本轮实际工具时间，区分模型响应、工具、权限等待和界面刷新；不直接解析其它产品的数据库格式。缺少首 token、纯推理或服务排队字段时明确未测，不虚构耗时；取消/错误不能被后来成功覆盖。

资料充分→目标读取→一次批量写入→必要检查。格式/引用用 hmi.py check；布局、图片、表格显示需视觉验收时再导出目标页并读图。动作、Lua、持久化和安全变更增加受影响的运行验证。仅改技能/文档不生成案例、不构建产品；用户暂停测试时报告脚本/结构检查和未验证项。
