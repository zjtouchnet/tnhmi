# 用小差量生成真实控件默认配置

本工具已有的控件新增/属性修改可以直接复用。控件删除、复制、组合或页面改名/删除等结构调整按[直接文件编辑](structural-file-editing.md)使用宿主 read/edit/write；不编造本工具的delete/clone/rename命令，也不为结构操作增加Lua。

## 修改前只取目标字段

不知道实际控件 ID 时，先做一次有界摘要查询，不能猜 `events_label`、把 helper 的 `id/type` 当原生 `widgetId/widgetType`，或为找几个标题读取整页完整 props：

```text
python scripts/page_builder.py list --page <工程>/pages/home.tui --types label --limit 40
python scripts/page_builder.py list --page <工程>/pages/home.tui --find-text 报警 --limit 10
```

`list` 只返回真实 ID、类型、几何、显示名和最多160字符的文本预览，以及整页 SHA256；默认40、最多100项，`truncated`/`textTruncated` 会明确指出摘要边界。不加载目录、图库或 Lua，不执行修改。已知 ID 时直接 inspect；需要完整 text/专属属性时只对返回的真实 ID 再 inspect，不因预览截断而猜原文字或覆盖整页。

```text
python scripts/page_builder.py inspect --page <工程>/pages/home.tui --ids title status --properties text textStyle formatConfig
```

`--ids`和`--properties`的多项用空格分隔，不用逗号：`--properties text functionKey interactions`，不是`text,functionKey,interactions`。逗号连接会被当成一个字面名字；工具对明确可识别的误传给出修正提示，但不自动拆分、不推断字段值。`exists:false`只针对返回的完整字面键，不代表其中几个属性都不存在；真实名称本来含逗号时仍按原名读取。

不加载默认目录、图库或配对 Lua；只输出目标类型/几何、指定属性的存在性和值、页面 hash。用该 hash 一次 update 多 ID；同 ID 多字段合并一条 change。--spec - 支持 UTF-8 stdin。整批解析通过才写入，失败不部分提交；对象未知键保留，数组仍按下述完整替换规则。

Windows PowerShell 5 的管道不一定发送 UTF-8：默认 US-ASCII 的 `echo '含中文的JSON' | python ...`
会在 Python 收到前把中文变成 `?`，即使 Python 使用 `-X utf8`、生成文件也是UTF-8，丢失也无法恢复。
含非ASCII文字的规格优先用原生文件编辑工具保存为 UTF-8 的 `--spec <文件>`；已有源文本也可用原生差量编辑。
只有确认上游实际发出UTF-8字节时才用 `--spec -`，不要为此修改全局环境。
写后回读目标文字及未请求条目；结构检查通过不会识别合法字符串中的问号是否意外替换了中文。

读取说明也有独立的输出编码边界：PowerShell `Select-String/Get-Content` 即使退出码为0，传给AI的中文仍可能已变成替换字符。优先原生 read 按 offset/limit 取UTF-8文本；必须用Shell时同时核对文件读取和子进程输出的实际编码，不能认为 `Get-Content -Encoding UTF8` 或 Python `-X utf8` 自动修复整条输出链。只调整本次子命令，不改变用户源编码或全局环境；已损坏的工具文本不是判断配置语义的依据。

手写几十份完整 props 会增加输出时间和漏字段风险。`scripts/page_builder.py` 直接读取本技能的真实默认快照，接受小的布局/属性差量，生成原生 `.tui`；不是新页面格式，也不依赖设计器、源码或 MCP。任何未封装功能仍可直接编辑原生文件，字段全集与语义目录保持可访问。

helper的对象属性递归合并：例如`textStyle:{"size":13,"color":"#1F2937"}`会保留默认或原有的其它字体键，
不必为每个label重抄完整textStyle。数组仍整项替换，图库完整preset仍按图库规则；这不等于运行时`ui:setProp`也做深合并。
长规格可从类型化对象一次标准JSON序列化；解析失败先按解析器的line/column/position看对应小段，
不要用全文件括号计数判断含引号/转义的JSON，也不要为定位一个语法字符另造多套追踪程序。

```json
{"page":{"ui_code":"home","displayName":"泵站","pageWidth":800,"pageHeight":480,"backgroundColor":"#FFFFFF"},"widgets":[{"id":"title","type":"label","x":24,"y":24,"width":650,"height":48,"props":{"text":"泵站演示","textStyle":{"size":30,"bold":true}}},{"id":"pressure_caption","type":"label","x":24,"y":72,"width":240,"height":28,"props":{"text":"出口压力 · kPa","textStyle":{"size":14,"color":"#183047"}}},{"id":"pressure","type":"lcd","x":24,"y":100,"width":240,"height":90,"props":{"value":"315.6","displayStyle":"text","backgroundColor":"#FFFFFF","borderColor":"#FFFFFF","textStyle":{"size":32,"bold":true,"color":"#095A92","backgroundColor":"#FFFFFF"}},"readOnly":true},{"id":"status","type":"switch-gauge","x":330,"y":100,"width":180,"height":48,"readOnly":true,"props":{"style":"roundedRectangle"}},{"id":"pump","type":"picture","picture":"000_centrifugal_pump_0.svg","x":60,"y":220,"width":180,"height":180}]}
```

```text
python scripts/page_builder.py create --spec <工程>/.tn-ai/layout.json --page <工程>/pages/home.tui
```

`create` 拒绝覆盖已存在页面。模板已包含 home.tui 时，先读取页面及 SHA256，使用 `update`，不要删除旧页面绕过保护；新页面创建后需同步首页/导航引用。新控件每项必须有稳定 `id` 和 catalog 的精确 `type`；x/y/z/width/height 写输入顶层；visible/enabled/locked/readOnly 为真正布尔值。带点键（如 `pipe.type`）在 props 里保持字面键，不分拆对象。

新页的代码字段是 `page.ui_code`，且等于 `.tui` 文件基名；`page.uiCode` 不是别名。例如 `pages/progress_lab.tui` 对应 `"page":{"ui_code":"progress_lab"}`。字段写错时修正这个输入键后再创建，不复制默认home页或改文件名绕过错误。

`ui_code/displayName/pageWidth/pageHeight/backgroundColor` 都在规格的 `page` 对象内，不能与 `widgets` 平级。遇到 `Move page metadata under spec.page` 时只修规格层级；失败前没有写文件，不需要重建工程、查全部默认配置或绕过工具整页重写。Shell工具名为 `bash` 不代表实际解释器是Bash：若错误已经显示Windows PowerShell，就不要发送 `<<'EOF'` heredoc；使用该解释器支持的输入方式，中文仍须满足上面的UTF-8要求。

新页尺寸使用 `page.pageWidth/page.pageHeight`，例如 `{"page":{"ui_code":"gauge_status_lab","pageWidth":1280,"pageHeight":800}}`；`page.width/height` 不改变原生画布，会被create拒绝，控件的width/height仍合法。已有工程中同名未知元数据不自动删除，update未触及的字段照旧保留。命令的`--page`是完整`.tui`路径，没有`--project`参数；代码字段与路径基名保持一致。

新建时 `create` 会为缺失的同名 `.lua` 创建 UTF-8 空脚本（仅注释），既有 Lua 原样保留；`update` 不擅自新建或覆盖脚本。直接手写新页面时也要核对实际 `.tui/.lua` 文件都存在，不能只在回复中声称已生成。两文件创建不是跨文件事务；异常后核对实际文件，不用旧输出或口头说明代替交付。

上面picture辅助键保留旧版兼容，会由编辑脚本再次查图库。新版外部AI已通过静态hmi_picture_query.exe一次取得完整preset时，**省略picture辅助键，把整份preset放入目标控件props**，避免重复查询或依赖Python图片辅助；只用查询返回的recommendedWidgetType。不写PNG路径、不复制至工程assets；Material不用。液位container只接受component.container专用预设，不能做布局分组；内层pic_options注册字符串保持，外层phase/布尔项使用返回的正确类型。

增量修改输入：

`changes`每项的几何与新建时一样**直接写在该项顶层**，不是`geometry`对象：`{"changes":[{"id":"btn_half","x":60,"y":470,"width":210,"height":56},{"id":"btn_reset","x":290,"y":470,"width":210,"height":56}]}`。`inspect`输出中的`geometry`只是阅读摘要，不能原样复制为update输入。修改项只允许`id/props/x/y/z/width/height/group_id/visible/enabled/locked/readOnly/displayName`；不要附带`type/widgetType`或`geometry`。同一轮把所有旧按钮重排、相关属性修改放进一次`changes`，仅新增按钮放`widgets`，保留其它坐标和字段。遇到这类键错误只修输入规格，用原hash重试（先确认页面未变）；不要绕过批量工具整页重写，也不必为了已明确的输入格式遍查源码。

```json
{"changes":[{"id":"title","props":{"text":"泵站运行监控"}},{"id":"status","props":{"style":"circle"}}],"widgets":[{"id":"maintenance","type":"label","x":600,"y":90,"width":150,"height":32,"props":{"text":"维护设置"}}]}
```

```text
python scripts/page_builder.py update --spec <工程>/.tn-ai/changes.json --page <工程>/pages/home.tui --expected-sha256 <读取时的SHA256>
```

只改变指定键，其余 props、未知扩展字段、控件ID、绑定与交互保留；数组差量表示完整替换该数组，修改状态图数组前要读现有数组并保留未请求的条目。无法找到目标ID、发现重复ID、hash已改变或使用pipeh/pipev时拒绝写入。此工具不提供删除/改ID/换类型的隐式操作；确有需求时用原生编辑并核对引用。

例如只改 `header_band` 背景：`{"changes":[{"id":"header_band","props":{"backgroundColor":"#0F766E"}}]}`。同色的borderColor/textStyle.color不会随之改变。若用户明确换成另一图库资源，应完整采用目标资源的合法preset，不能拿旧状态数量要求覆盖新预设；只改旧资源的一个状态则保持其它旧状态不动。

新建小数输入框时必须覆盖默认 `edit` 的整数格式：在该控件 **props 顶层**明确 `dataFormat:"real32"`（或实际需要的 real64）与 `decimalPlaces`。`contentType:"text"`、`value:"0.72"`、占位提示和 Lua `tonumber` 都不会把默认 uint16 验证器改成小数；只写嵌套 formatConfig 也不能覆盖已合并的顶层格式。生成后一次 inspect 本轮所有输入框的 dataFormat/decimalPlaces/value，避免反复读每个完整块；不能把“已有 REAL32 点位”误当成未绑定编辑框也采用了该格式。参见[输入格式](property-input.md)。

保存完成后执行 `hmi.py check`，再导出目标页面并实际读取PNG。check 的 success 只表示没有结构错误，仍要处置与本次需求相关的 warnings；新增的“小数初值与整数输入格式冲突”警告不会自动替你改类型。默认快照和自动合并只能避免机械错误，不会代替地址、动作、权限、图片状态语义或视觉验收。中文 label 文字不可只凭坐标推定不会裁切。

生命周期优先使用纯文本输入，由脚本生成 UTF-8 Base64，不手写编码字符串：

```json
{"page":{"lifecycle":{"enable_init_script":true,"enable_user_timer":true,"user_timer_interval_ms":1000}},"lifecycleScripts":{"init":"on_page_init()","userTimer":"update_status_tick()"}}
```

`lifecycleScripts` 仅为 helper 输入，键只允许 `init/close/userTimer`，输出仍是原生 lifecycle 的三个 Base64 字段；不会保存额外页面格式，也不会自动开启入口。只修改提供的脚本，其余脚本、开关和未知字段保留。同一脚本不能同时提供纯文本与 `page.lifecycle` 编码字段。调用的全局函数必须在配对 Lua 中确实定义（或有真实已加载公共函数依据）；编码工具不证明函数存在或运行正确。

深检查会对“有非空生命周期代码，但对应enable开关未为true”给出提醒，仍允许保存刻意禁用的脚本，
不自动启用或改源。若本任务需要初始化/周期刷新/离页处理，必须明确配置相应开关；消除提醒也不代表回调已真实执行。

把上述小规格交给`page_builder.py update --spec ... --page ... --expected-sha256 ...`，不能将它直接json.dump进.tui。实际文件应有`lifecycle.enable_init_script:true`及`lifecycle.initScriptBase64`，而不是根部`lifecycleScripts`或根部的初始化开关；`hmi.py check`深检查会拒绝误存的helper键。只删除本轮误生成的这些键，不为修正它们清除其它未知扩展字段。

输入根键只允许 page/widgets/changes/lifecycleScripts；新控件键只允许文档中的 id/type/几何/状态/props/picture，额外支持非负整数 group_id。其它键会报错，不会把误写的 controls、geometry、fontSize 静默忽略。props 仍保存完整原生属性，不是属性白名单；group_id 表示设计分组编号，不代替 group/tab 等控件的各自层级契约。
