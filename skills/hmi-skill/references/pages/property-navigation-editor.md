# 导航、工具条与代码编辑器

## tree：稳定 ID 与层级

静态 `.tui` 树数据放在 `props.nodes`，层级通过每项的 `children` 数组递归；不能把节点数组放在 `props.value`，也不能仅用平面 `parentId` 期待自动建层级。`isforder` 是历史拼写，不应“纠正”为 isFolder 后宣称等效；id 才是选择、脚本和数据关联的稳定身份，排序后的 row 不是身份。

```json
{"nodes":[{"id":"area_a","name":"A车间","isforder":true,"img":"","children":[{"id":"pump_a","name":"一号泵","isforder":false,"img":"","children":[]}]}],"autoExpand":true,"showBox":false,"showIcons":true,"showLines":true,"showSearchRow":true,"startSelect":false}
```

showBox 是节点勾选框，不是边框；showSearchRow 是搜索输入行；treeIcons.folder/child 分别是文件夹/子项图标来源；autoExpand 展开所有节点，startSelect 控制初始选择策略。showLines 与 showIcons 都关时运行器同时关闭展开装饰并将缩进设0，不能期待只隐藏线还维持相同树形布局。

**当前节点、勾选和可见结果是三件事。** 原生tree当前使用单行选择，未发布 `multiSelect` 配置；`showBox:true` 允许勾选节点，不会因此启用多行选择。`ui:get("实际treeID")` 返回当前节点稳定ID，不是全部勾选集合；不要按逗号或JSON拆它来伪造多选。要操作勾选集合，先查询实际发布的树接口及其语义，不能仅凭 `getSelected*` 名称推断它读的是选择还是勾选。

搜索按节点显示文本做不区分大小写的子串过滤，命中子节点时其父节点保留。过滤不等于删除或清除当前节点：实际无匹配、树视图为空时，ui:get仍可能返回先前选中的ID。执行“对当前可见结果操作”前需核对可见结果，不能拿非空ID当成搜索成功。原生展开/折叠按钮在搜索行内；`autoExpand:false` 的初始折叠与按钮展开是不同状态。`showIcons:true` 且未指定图片时可使用原生文件夹/文件图标回退，不代表已经配置图库状态图；自定义图标仍遵循真实资源引用。

Lua 增删节点后，原有搜索文字继续过滤实际可见节点。验收时同时核对 `treeSearchText`、`visibleNodeIds` 和 `treeNodeCount`。保持搜索文字本身不能证明过滤结果仍正确。

错误：给每层使用相同id，以 name 或 row 区分。名称可重复、可翻译，层级关联需唯一ID和真实 children 结构。

不要混淆 Lua `CLuaTreeUtil:setHelp` 的**五列容器** `name,id,parentId,isforder,img` 与上述静态 JSON。五列路径用 parentId 建树并可查询运行生成 row；静态节点加载的 `appendTreeNodes()` 只递归 `children`。两者都要求稳定 id，但输入结构不同。旧节点未知字段保留，不为了规范而删除用户数据。

静态 `props.nodes` 只需按稳定ID选择/恢复当前节点时，优先用 `ui:set("实际treeID", "真实节点ID")`，检查bool返回，再以 `ui:get("实际treeID")` 核对ID；该接口操作真实树当前项，不是改label，也不重填节点。不存在的ID/控件或设置失败须报告，不能仅凭set返回就宣告成功。程序化选中不等于真实鼠标选择或选择回调已触发。

静态树也支持 `ui:getTree(id)` 的 `getSelectedNode()` 和 `setCurrentNode(id)`。这两个接口与 `ui:get(id)` 使用同一个稳定节点 ID。切换前先读取当前 ID，切换后同时回读 `getSelectedNode()` 和 `ui:get(id)`，两者都应返回目标 ID。只切换静态节点时保留原 `props.nodes`，无需调用 `setHelp`。

需要用 `CSelectHelp` 初始化动态树或增删数据时，先取得当前页的真实树 `ui:getTree(id)`，再按下面的五列契约和接口操作。静态树的选择和 ID 读回可直接操作。

| 操作 | 接口与实际核对 |
|---|---|
| 重填 | `setHelp(CSelectHelp,false)`返回void；五列输入后用`getNodeSize()`核对（数量包含文件夹） |
| 选中 | `setCurrentNode("稳定节点ID")`，再用`getSelectedNode()`回读；未选中返回字符串`"-1"` |
| 读取勾选集合 | `getSelectedNodes(CSelectHelp)`：`showBox:true`时返回已勾选叶节点数，不含文件夹；关闭勾选模式时改读当前节点。不能把该方法名理解为多行选择 |
| 增加 | `addNodes(name,id,parentId,isForder,img)` 返回 void。新 ID 必须非空且唯一，父 ID 为空时添加根节点，非空时必须存在。无效输入保留原树及选择。新增后按原生 ID 和父 ID 回读；中文边界见[值与错误](../logic/lua-values-and-errors.md#windows-旧-lua-字符串边界) |
| 删除 | `deleteNodes(id)`后回读节点集合/数量；不要顺带改变其它列表的去重状态 |
| 改名 | `setValue(id,name,img)`返回bool，保留ID/父ID；`getValueByName(id,"name")`回读UTF-8名称，直接显示，不拼本地编码前缀或再次a2u |
| 展开 | `expandAllNodes()`；不是`expandAll`或`expandNode`。仅展开一个节点用已发布`setNodeExpand(id,bool)` |

在需要让新增节点立即可见的界面，重填/追加后显式展开所需节点；不能把静态autoExpand当成每条Lua更新都会自动沿用的保证。若重填会重建选择，先保存选中ID、更新后检查该ID仍存在再恢复，不以旧row恢复身份。

读取勾选集合时空建 `local selected = CSelectHelp()`，再 `local count = tree:getSelectedNodes(selected)`；方法会先清空输出。`showBox:true`且没有勾选叶节点时返回0、`selected:rows()`为0；有结果时逐行用 `selected:valueString(i,"id")`读取稳定ID，索引从0开始。输出固定列为 `name,id,parentId,isforder,img,row`，其中row只是运行时序号。`showBox:false`读当前节点，无当前项返回-1；`getSelected/getSelectedHelp`是同一实现的别名，不是独立checked API。不要把列表包装器的`get(row,field)`套给CSelectHelp；此容器没有发布`get`，应使用`valueString`，行数可用`rows()/size()`。不要在读取按钮里重新填树或把预期ID直接写进结果。

`getLine` 的输出参数必须是原生 `table_line`，传 Lua 的 `{}` 会在运行时被拒绝。读取树节点 ID 时直接使用 `valueString(i,"id")`，并核对 `getSelectedNodes` 返回的数量与 `rows()` 一致。

**运行器版本边界**：静态showBox与旧Lua getter读取的动态值、原生与旧接口的节点ID角色曾不一致；旧setValue按缓存重建时也会丢掉用户刚勾选的状态。配对运行端源码已同步这些身份/模式，并在改名前按稳定ID保留实时勾选；预加载五列初始化、真实勾选叶/文件夹排除、集合回读、改名保留和取消全勾选已有隔离原生证据。

`showBox:false` 的空当前项返回-1，文件夹或叶节点选中后都返回1行，不能沿用勾选模式“排除文件夹”的规则。旧投影曾在清除勾选后重新画出复选框，且原生点选后执行`unCheckAllBox/setValue`会丢当前行；配对源码现在明确关闭勾选能力，并在这两种非选择操作重建前按实际当前项的稳定ID恢复选择。空项、文件夹/叶读取、清除和改名保留已有隔离原生证据，禁止勾选的负例另行核对；不让AI靠重选、重填或改showBox绕过旧运行器问题。其它树修改API仍需按各自语义核对，不能将上述两种操作外推为所有重填都自动保留选择。

聚焦树后的键盘导航使用当前可见层级：Right先展开折叠父节点，再从已展开父节点进入首个子节点；Left从子节点回父节点，再折叠父节点；Home/End到可见的首/末节点，而非始终到根或整个数据集的首/末叶。Ctrl+Down可以只移动当前节点，已勾选集合不因此改变；勾选树的Space/Ctrl+Space切换当前项的勾选，不等于当前节点再次变化。普通树导航、勾选树的这组按键及节点改名/重排已有隔离原生证据，不能外推Shift范围多选、绑定失败或全部平台。

这不表示正式安装版已替换，也不是全部树模式验收；自定义图标、其它修改节点方法、其它修饰键和绑定等分支仍需各自验证。遇到旧运行器差异应报告，不换成标签假列表掩盖。

本轮Windows旧树包装的修改路径读取控件的运行`nodes`属性；静态props.nodes能画出树，不等于该兼容数据已经初始化。新建且需要这些旧树操作的交互页，应在明确的页面init入口按同一初始数据建立一次五列setHelp，再允许按钮修改；使用[page_builder生命周期入口](page-builder.md)，不手写Base64。不能在每次读取/按钮回调里重填，也不默认清空已有工程的动态节点；先核对既有初始化和数据来源，避免两份初始数据不一致。

五列初始化只需以下真实方法，不为查参数读取整份CSelectHelp owner示例。以下是形状示例，节点改用当前工程的同一数据集，不能直接覆盖已有动态树：

```lua
function on_page_init()
    local tree = ui:getTree("实际树ID")
    if tree == nil then return end -- 实际工程应明确显示初始化失败
    local rows = CSelectHelp()
    rows:addFieldMult("name,id,parentId,isforder,img")
    rows:addStringLine5("供液设备", "group-a", "", "1", "")
    rows:addStringLine5("一号泵", "pump-1", "group-a", "0", "")
    tree:setHelp(rows, false)
    tree:expandAllNodes()
    -- 再用getNodeSize/getSelectedNodes等真实读回核对，不只写成功文字
end
```

调用入口须由page_builder的 `lifecycleScripts.init:"on_page_init()"` 和 `page.lifecycle.enable_init_script:true` 一起保存；仅定义全局函数不代表执行。五列字符串isforder用"1"/"0"，与addNodes参数的bool分开。setHelp名称按旧本地编码路径处理；addNodes/setValue名称才按已说明的UTF-8边界转换。

`getValueByName(id,"name")`返回UTF-8时，与已知本地Lua中文常量比较应仅将常量 `cutil:a2u(...)` 一次；拼接显示也只转换本地前/后缀，返回名称不再转换。负返回值或数量不一致是读取失败，不能归为“空勾选”；只有实际0行才显示空集合。

已发现旧运行器在setHelp/增删改刷新时只读取动态showSearchRow，而原生构造未镜像该配置，导致已启用的搜索输入框隐藏、按钮却仍显示。配对源码已补配置镜像；仅隔离候选验证，不代表正式运行器已替换。遇到该现象不能靠反复换pageToken、关闭保护或Lua强制改可见性绕过；先核对实际画面与版本。

动态增删改验收还必须保留真实勾选与当前节点：旧addNodes/deleteNodes按缓存重建曾把用户刚勾选的状态清空，虽然节点数和成功文字正确。配对源码现与改名路径一样，先按稳定ID保留实时勾选，再按实际当前ID恢复；隔离候选已验证新增、重复新增拒绝、改名、删除后原两叶勾选与当前节点保持，新增节点父ID正确。不能让AI在操作后偷偷重新勾选、改成无勾选预期或仅凭提示验收。这不认证其它未测修改API、静态树旧接口互通或正式运行器已替换。

`onSelChange`不是“仅鼠标点击”：键盘改变当前项会触发，初始化`setHelp`清除/恢复当前项也可能触发。仅在需求明确统计用户操作或避免初始化业务副作用时，增加局部初始化标志：初始化开始置false，填树并选初值后将真实计数变量清零、更新显示，再置true；回调只在标志为true时累加。仅把label写成0不会清除Lua计数。不要全局屏蔽选择事件或把预期次数硬编码进结果。自动事件函数名按完整控件ID拼接，例如`tree_plain`对应`onSelChangetree_plain`，下划线不能漏写；已有显式注册时不再重复注册。

## toolbar：按钮清单不等于内置命令

优先使用 buttons 对象列表，id/name/image/rightLevel 分别是身份/标题/图标/访问等级；items 字符串列表是兼容简化表示。名为 Save 的按钮不自动绑定保存动作。

orientation=vertical 为纵向；imagePosition=top 表示图标上文字下，其它并排；showText=false 时没有图标会留下无文字按钮，不回退显示name。iconWidth/iconHeight 为图标逻辑尺寸，非正值回退合理缺省；showBoundaryLine 按横/纵向画下/右边线，不是四周框。

```json
{"buttons":[{"id":"open_overview","name":"总览","image":"","rightLevel":0}],"orientation":"horizontal","showText":true,"imagePosition":"left","iconWidth":16,"iconHeight":16,"showBoundaryLine":true}
```

产生页面动作时，用 `buttons[].id` 拼接页面 Lua 的全局回调 `onClick<条目ID>`。运行端把 `click` 派发给工具条的子按钮，回调没有参数。为每个条目定义一个短回调，把它的稳定 ID 交给同一个处理函数。ID 使用字母或下划线开头，后续可用字母、数字和下划线，并在页面的控件和工具条条目之间保持唯一。点击回调执行时，工具条父控件的 `currentButtonId` 可能仍是上一项。

```lua
local function selectItem(itemId)
    ui:set("selection_feedback", "已选：" .. itemId)
end

function onClickopen_overview()
    selectItem("open_overview")
end
```

示例中的 `selection_feedback` 换成读回的标签 CID。用户提供了反馈文本时，按原文保留标点和空格。验收时点击两个不同条目，再点回第一项，每次读取标签确认 ID 对应本次点击。对限制权限的项，先以低权限确认该项不可见，再以有权限的账号点击并核对回写。按钮标题仅作显示，`rightLevel` 控制条目访问过滤。

原生互动仿真先用 `hmi_runtime_status` 读工具条的 `toolbar.items`，确认条目真实可见、`enabled:true`，需要图库图标时同时核对 `hasIcon:true`。用 `hmi_runtime_verify` 的 `action:"operate"`、`operation:"toolbar-choose"`，将父工具条 CID 放在 `widgetId`，实际条目 ID 放在 `nodeId`。在同一步断言父工具条的 `toolbar.selectedItemId` 和独立反馈控件。原生运行端会拒绝缺失、重复或禁用的条目。权限测试单独核对受限项未出现且拒绝点击后反馈保持原值。

验收权限切换时，在同一个运行页面实例内登录本地测试账号、点击已授权的工具条项，再退出。用独立控件读取 `session.user.level` 和 `toolbar.items`，对比登录前后实际可用条目。工具条按当前会话级别重新过滤，仍可访问的选中项按 ID 保留。原项无权访问时，选中第一项可用按钮，列表为空时清空选中项。权限刷新自身不会执行条目回调。首次点击新开放的条目时，除选中项外还要核对该条目的实际 Lua 结果。

## dock：图标布局与悬停标题

当前 dock 使用 buttons，同样过滤 rightLevel；dockIconSize 控制图标大小1..512，dockIconScale 是悬停比例（至少1），dockHoverScaleEnabled 决定悬停缩放，dockIconSpacing 为非负间距。dockJumpIntervalMs 是跳跃动画 tick 毫秒（至少1），dockJumpCount 为非负循环次数。dockMargins.left/top/right/bottom 控制布局预留，不是父页面边距。

```json
{"buttons":[{"id":"overview","name":"总览","image":"","rightLevel":0},{"id":"alarms","name":"报警","image":"","rightLevel":0}],"dockIconSize":40,"dockIconScale":1.4,"dockHoverScaleEnabled":true,"dockIconSpacing":8,"dockJumpCount":0,"showText":true,"dockMargins":{"left":16,"top":12,"right":16,"bottom":12}}
```

正确：以保守尺寸和0跳跃次数生成静态导航。错误：把dockJumpIntervalMs=15理解成整个动画15毫秒完成。

不要把 toolbar 的兼容 `items` 字符串清单用于 dock，dock 只消费 `buttons`；`dockMargins:8` 不是四边8像素，会回退运行器默认留白。`hmi.py check` 对这两个字段及树节点 `isfolder/isFolder` 给出定向 warning，不自动删字段或猜用户意图；修正新生成的错误字段后再验证。无图标按钮只用于文字结构示例，若请求图标必须从真实图库查询并填写已核对的图标来源；名称本身不会自动生成图标或动作。

Dock 采用水平图标布局。`showText:true` 让指针移到图标时显示标题，`dockHoverScaleEnabled:false` 只关闭图标放大。`dockMargins` 的四个边分别填写整数像素。交互仿真先读 `dock.items` 取得当前有权限且可见的项，用 `dock-hover` 或 `dock-choose`，把实际项 ID 放在 `nodeId`。分别核对 `dock.captionItemId` 和 `dock.selectedItemId`。

原生 Dock 的点击回调属于 Dock 控件本身。从事件上下文取得 `onClick<实际Dock CID>`，在回调内用 `ui:getProp(实际Dock CID,"currentButtonId")` 读取本次点击后的条目 ID，再按 ID 执行业务。悬停只更新标题和图标状态，核对选中项和回调反馈都保持原值。系统图库图标先按“首页”“趋势”“报警”等词查实际文件，保存到对应条目的 `image`。运行时从 `dock.items[].hasIcon` 核对图片已加载。

用户只要求悬停时，显式使用 `dock-hover` 和该项实际 `nodeId`，批量验收只放这一次悬停和必要的只读断言。项目有多个 Dock 时先辨认目标控件，避免按重复的项 ID 猜测作用域。

修改已有 Dock 的只读状态用 `widget.setMetadata.metadata.readOnly`。条目权限用 `widget.setProperties.properties.buttons` 提交完整的现有清单，只修改需要调整的 `rightLevel`，保留其余条目的 ID、显示名和图片。访客权限下从 `dock.items` 核对可见清单。只读 Dock 的运行状态发布 `readOnly:true`，仍可悬停显示标题。`dock-choose` 返回只读拒绝，选中项与点击回调保持原值。

## breadcrumb：选择路径，不自动跳页面

items 对象列表保存 id/name/image/target，value 是当前项ID；控件只显示到该项为止，separator 缺省 `/`。当前项和之后的项不会成为可点击祖先。点击祖先会尝试按绑定写入其 id，失败回滚值；本控件创建路径未消费 items.target 来自动打开页面。因此 target 看起来像地址也不证明会导航，页面跳转另需动作/脚本。

```json
{"items":[{"id":"plant","name":"工厂","image":"","target":""},{"id":"line_a","name":"A线","image":"","target":""}],"value":"line_a","separator":" / "}
```

错误：value填“A线”而不是line_a，或给target填ui_code后假定自动建立导航。

普通按钮可调用`ui:set("process_path", "line_a")`，检查返回后从`ui:get("process_path")`取真实ID；实际路径应只显示到line_a。配置改名保留ID，追加后代项保留原列表成员与image/target等字段；既有items非空时优先消费items，不能只改兼容nodes就期待节点改名。两种清单都已保存时同步其名称，但不要用nodes覆盖完整typed items。

value必须来自当前items。仅看到路径文字或get返回非空并不能证明任意未知ID有效；选中后代要检查实际路径长度和名称，选祖先要检查后续项确实隐藏。改分隔符、节点或初值时一次inspect取目标字段/hash，再一次update合并，恢复按钮保持新清单/分隔符而只恢复选择状态。

验证边界：由普通按钮驱动的set/get和截断路径PNG，不等于直接点击内部祖先按钮、绑定写入/失败回滚或页面跳转已经通过；这些是不同操作链路，不能混算。

用交互仿真直接验证祖先选择时，先读 `breadcrumbItems`，按其中已启用的稳定 ID 调用 `hmi_runtime_operate`，目标填写 breadcrumb 控件 CID，操作为 `choose` 并传入 `nodeId`。例如选择 `line_a` 后，可断言 `value:"line_a"` 与 `visibleNodeIds:["plant","line_a"]`。当前项和已经隐藏的后代无法被点击。没有发布这条运行能力时，按当前工具实际能执行的范围描述结果。

点位绑定时，写入的是节点 ID。字符串 ID 可绑定足够长度的本地 String 点，独立读端应绑定同一设备、段、地址、类型和长度。在只测写入的场景中，可关闭面包屑自身的读绑定并保留其初始路径，使用一个独立标签读取点位。String 点的长度以字节计，不使用数值 `simulationRange`。即使没有配置仿真范围，运行端也可为当前页面的订阅自动创建模拟存储。

写入失败时同时核对路径和独立读端。面包屑回执在发生写入尝试后可读 `writeFailed`。失败时读取 `writeErrorCode`，并核对旧路径和点值仍保持。用有效节点再次写入后核对失败标志清除。仿真中的本地数值写入也按实际目标类型校验，例如 UINT16 拒绝不能转为无符号整数的节点 ID。只看控件选中值无法证明数据已写入点位。

## sci_edit：代码样式不是执行器

value是编辑文本，language选择词法高亮器；不是传入一段Lua就自动执行。readOnly禁止编辑但允许程序更新文本；placeholder是空白提示。autoCompletion 使用**当前文档词汇**（AcsDocument），不是云端AI、语言服务器或完整工程符号补全。autoCompletionThreshold为1..16字符；indentWidth为1..16列，useTabs决定Tab字符还是空格，autoIndent只是自动缩进。

wordWrap=true是按单词换行，不会修改文件内容加换行符。showLineNumbers是边栏行号，foldingEnabled是折叠边栏，braceMatching是括号配对提示，highlightCurrentLine是光标行底色；这些都不改变脚本语义。

syntaxTheme=light/dark选择内置样式；custom时syntaxBaseTheme决定基础明暗，再应用syntaxStyles。只有custom才读取自定义语法样式数组，不能改syntaxStyles却维持light并承诺生效。style条目的结构/词法器ID来自SciLexerFactory，不能用“keyword”自然语言任意做键。共享字体入口仍使用应用字体族，不保证默认 Courier New 会被独立采用。

```json
{"language":"lua","value":"local pressure = 0.35\nreturn pressure\n","readOnly":true,"showLineNumbers":true,"wordWrap":false,"indentWidth":4,"useTabs":false,"syntaxTheme":"dark","autoCompletion":false}
```

正确：只读Lua查看器。错误：将这个value当页面生命周期Lua，或者用autoCompletion=true承诺函数签名智能提示。mult_edit是另一控件类型，不应因名字相近直接写QScintilla专有参数。

按钮更新已有代码区时，直接用真实ID调用主值接口：
```lua
ui:set("code_view", "local speed = 60\nreturn speed\n")
local displayedCode = ui:get("code_view")
```
`ui:get`读取QScintilla实际文本；不要用`ui:getProp(id,"value")`的初始/镜像属性代替当前文档。现有`ui:set`通过阻断信号的原生setText更新，动态value镜像不保证同步，读数或保存必须取实际文本。只读不妨碍这个程序更新路径。

只读需核对实际编辑器状态，而非说明文字：构造器读取规范化后的`props.readOnly`，文档装载层还会合并通用只读标记；不要在根部和props写相互矛盾的含义，再仅凭JSON某一处判断能否编辑。新建只读查看器明确保存只读布尔值，动态锁定/解锁按真实字符串签名使用`ui:setProp(id,"readOnly","true")`或`"false"`，不要传Lua bool。隔离原生键盘已确认只读时文字不变，`ui:set`仍可程序刷新；这不等于全部绑定/权限组合已验收。

代码文档的缩进、空格和末尾换行是内容，不是要清理的显示留白。配对运行端的sci_edit初始字符串value路径已改为逐字保留，避免通用显示值助手trim后初次显示与ui:set复位内容不同；同一冻结工程已验证初始化和复位保留末尾换行。此修复仅完成源码和隔离运行器验收，不表示正式随包运行器已替换；旧版本遇到差异应明确报告，不让AI通过删换行、改Lua或改文档内容掩盖。

补全须看真实输入结果：文档内已有`pumpPressure`时再输入`pumpP`，原生候选可用Enter确认或Esc取消；关闭autoCompletion后不应期待候选。它只检索当前文档词汇，不执行代码、不提供完整Lua签名。原生键盘证据与脚本直接setText/预先写完整单词不同，不得混算。

主题、行号和折行分别验收：dark主题看真实背景/字色，关闭showLineNumbers后看边栏；wordWrap用超过视口宽度的单行文本看视觉折行，同时ui:get仍应保留原逻辑行，不预插换行制造假折行。QsciScintilla有些选项不是QObject动态属性，getProp或QA属性快照的null不证明默认不存在，也不证明设置生效；结合真实文本、画面和实际实现判断。

在交互仿真中，先查 `hmi_runtime_status` 的 `canInput`。对可编辑区执行 `hmi_runtime_input`，用 UTF-8 `textSha256`、`textLength`、`lineCount` 核对文档内容。只读区单独核对 `readOnly` 和原文哈希，按真实恢复按钮后再次核对两区。多行输入走编辑器自己的键盘与自动缩进行为，末尾 LF 要计入哈希和逻辑行数。

## 溯源

静态 children 层级与列表行映射的完整随包例子见 [tree-list-static](../../assets/examples/tree-list-static/README.md)，预览来自实际隔离运行端，不是 Lua 五列 setHelp 的执行证据。

- runtime `src/widget_factory/controls/container_controls.cpp`：树节点解析及树reload。
- runtime `src/widget_factory/controls/toolbar_control.cpp`：`toolbarButtonStyle/toolbarIconSize/toolbarButtonWidget`。
- runtime `src/widget_factory/controls/dock_control.cpp::reload`；`breadcrumb_control.cpp` 的重建及点击回滚。
- runtime `src/widget_factory/controls/sci_edit_control.cpp::applyEditorOptions/setLanguage/applyPresentation` 与共用 `SciLexerFactory::applyEditorStyle`。

本页未验证所有菜单事件、权限角色组合、虚拟树和所有词法器样式ID；不会将专用默认字段存在视为全部行为已实现。
