# 控件与页面结构：直接编辑原生文件

外部 DSH 的控件增删、复制、移动、分组及页面增删复制改名，直接使用已有 read/edit/write 文件能力修改 `.tui/.lua/.tnp`。不为结构编辑新增 Lua、批量执行器或另一种工程格式；`hmi_tasks.py` 标量计划拒绝身份/数组编辑，不代表原生文件不能修改。沿用宿主已有先读后写、冲突和权限保护，不绕过已拒绝的操作。

仅新增控件、修改属性且现有 `page_builder.py` 已支持时可以复用它。需要一起修改控件和脚本、自动预览或整轮撤销时，参见[控件和回调一起改](#控件和回调一起改)。已有设计器原生操作可在本轮实际接口及权限允许时直接使用，不能把 GUI 菜单或内部 MCP kind 当成外部 DSH 已暴露的命令。

## 控件和回调一起改

只有文件读写时，按下节直接编辑原生文件。用[控件编号表](../../catalogs/controls/widget-id-prefixes.json)按实际 `widgetType` 找前缀，检查本页已有 ID 和配对脚本保留的编号，取更大的未用序号。临时名只供下述命令解析，直接写文件时须填真实 CID。

有 Python 时，可用[一轮保存与撤销](../project/external-file-mode.md#一轮保存与撤销)的 `hmi.py apply` 完成以下操作。先执行 `inspect`，使用本轮实际工程标识、相对路径、哈希和空闲区域。下面的计划适用于 `assets/starter` 副本。按钮点击只改变本页标签。

```json
{
  "projectId": "<projectId>",
  "projectKey": "<manifest.projectKey>",
  "files": [
    {"path":"pages/home.tui","expectedSha256":"<TUI 哈希>","changes":[
      {"op":"addWidget","tempRef":"ack","widget":{"type":"button","x":80,"y":280,"width":310,"height":64,"props":{"text":"确认"}}},
      {"op":"addWidget","tempRef":"status","widget":{"type":"label","x":80,"y":380,"width":310,"height":64,"props":{"text":"待确认"}}}
    ]},
    {"path":"pages/home.lua","expectedSha256":"<Lua 哈希>","changes":[
      {"op":"appendText","newText":"function onClick{{cid:ack}}()\n  ui:set(\"{{cid:status}}\", \"已确认\")\nend\n"}
    ]}
  ]
}
```

- `addWidget` 使用 `page_builder` 的控件类型和属性，通常省略 `widget.id`。从回执中本页的 `tempRefMap` 读回真实 CID，检查实际默认值、位置和遮挡。已有属性的 `replace` 以本轮原始数组下标为准，在增删复制前生效。
- 同页复制可用 `{"op":"copyWidgets","sources":{"title_label":"copyTitle","description_label":"copyNote"},"dx":0,"dy":420}`。键是源控件 ID，值是本页唯一的临时名。复制沿用已有绑定，重映射组号、组内原生交互、事件引用和管道连接。对外部引用、脚本及设备写入逐项检查。只复制部分管网时先明确如何重接。不同设备的重复界面优先用[共享模板](../project/shared-page-templates.md)按用途映射。
- 删除用 `{"op":"removeWidget","widgetId":"description_label"}`。先用 `refs --page home --widget description_label` 及实际文件检查引用。同页顶层指向该控件的绑定随之删除。查清其他页面、动态脚本和动作中的引用，先处理关联再删。脚本中的旧函数可在同一轮用 `replaceText` 精确删除。不会自动复制或删除用户函数。
- `{{cid:临时名}}` 仅在同页 Lua 的 `newText` 中解析，临时名使用 ASCII 字母、数字和下划线，首字符不能是数字。先按原文替换，再顺序追加。仅在配对脚本确实不存在且全部为 `appendText` 时填 `"expectedSha256":null`。已有空文件仍需实际哈希。保留计划、回执和私有 `.undo.json`，用同一计划和回执执行 `hmi.py undo`。普通文件工具另行写入的改动由该工具记录。

### 跨页复制或移动一个组合

在 `hmi.py apply` 计划里把 `copyWidgets` 放入**目标页**的 `changes`。该文件的 `expectedSha256` 仍是目标页原始摘要。另给出同一工程内源页的实际相对路径及本轮读取的源文件 SHA-256。省略 `sourcePath` 只会在目标页本身查找，重名时可能复制错对象。

```json
{
  "op":"copyWidgets",
  "sourcePath":"pages/unit_a.tui",
  "expectedSourceSha256":"<源页 TUI 哈希>",
  "sources":{"pressure_label":"caption","pressure_value":"reading"},
  "dx":626,
  "dy":612
}
```

- 对照两页和各自的 Lua，先核对 `refs`、空位和移动范围。源控件按本轮开始时的内容读取。选中同组至少两项时分配目标页空闲组号，只有一个成员时解除分组。目标页同名控件不被替换。读回 `files[].crossPageCopies[].widgetIdMap`、`tempRefMap`、实际绑定和组号。原设备读写地址随控件保留，换设备时另行映射并核对命令去向。
- 一起复制互相引用的控件。组内事件取得新 ID，内部调用和目标控件随之更新。遇到组外控件、外部事件、内嵌脚本或动态引用，按提示补齐关联或单独审查文件。容器的行模板和标签页仍引用原页面，不能让目标页直接或间接承载自己。
- Lua 不会自动搬运。需要回调时，显式给目标配对 Lua 添加 `appendText` 或 `replaceText`，用 `{{cid:reading}}` 等新编号。工具只能检查可识别的回调和静态引用，仍要核对函数体、运行时注册和读写效果。
- 保存后先看目标文件的 `files[].layoutReview.overlaps[]`。按 `newWidgetId`、`otherWidgetId` 定位相交的两个控件，`otherIsNew` 标明另一项是否同批新增。`area` 是相交矩形，不是控件的新位置。只移动需要避让的新增项，保留原有布局、组号和绑定。若 `truncated` 为真，回执只列前 20 对，需重新核对整页。提示仅覆盖部分可见控件，背景叠放和装饰等仍需自行审查。没有回执时也要用实际矩形和预览检查，贴边不算重叠。
- 逐项看回执的 `files[].crossPageCopies[].luaReview[]`。先按 `sourceCallback` 和 `sourceLine` 找源操作，再看目标页的 `targetCallback`、`line` 和 `method`。整页出现同一个目标，不代表该按钮实际调用了它。
  - `missingCallbackOperation` 表示在对应的命名回调里没找到源操作。核对是否委托给了辅助函数，别把未调用的函数当作已生效。
  - `conditionalCallbackOperation` 表示原先直接执行的操作改到分支里。用满足和不满足条件的输入分别验证。
  - `dynamicCallbackTarget` 表示目标在运行时决定。按当前输入读回实际受影响的控件，不要猜目标编号。
  - `differentCallbackTarget` 表示能定位到改接。例如原应写 `expectedControlId=la2`，实际却写了 `actualControlId=la3`。只有能确定目标时才会提供 `actualControlId`。
- 确认每个按钮只更新预期对象。若需求明确要求改接，按实际需求验收。否则按最新文件摘要修正回调再验证。没有提醒时也不能跳过读回，尤其涉及动态注册、多目标或委托调用时。
- **移动**时在同一计划另列源页及其原始摘要，对每个移走的 ID 使用 `removeWidget`，并处理源 Lua 和其他调用方。若只复制，不删源项。任一页过期或校验失败，先读回现状再重做计划。需要撤销时用原计划及回执整轮 `undo`，涉及同一属性或脚本的后续人工修改先核对冲突。移走整组后若原组号已被新组合占用，保留手工分组，重新核对成员再决定如何恢复。删除或撤销前也要核对 `ui:getListView("lv1")` 和 `rows:setWnd(ui:getDialogCode(), "ul1")` 这类调用，避免留下失效引用。

## 最短执行路径

1. 根据请求列出源页、目标页、涉及的真实 widgetId/ui_code；先区分改显示名和改身份。已知对象直接读对应块；同一批其它目标也一并读取，不逐个来回查询。
2. 只有新增、删除、复制或重排数组时才读取受影响的完整数组；其它小修改读精确字段。页面复制需完整源页和实际配对脚本，不能用截断摘要重建。输出过长按范围分段读到完整，不因减少上下文丢掉旧项。
3. 在本轮内确定所有新ID及引用映射，检查同页控件和全工程页面代码的大小写冲突。相关引用只查工程源码，不扫描技能库、运行数据、构建目录或公司网络。
4. 同文件的多处变化合并一次编辑；跨文件按同一修改清单连续完成，不并发写同一文件。使用唯一ID及上下文定位；宿主条件写入拒绝时重读受影响部分，不能重放旧快照。
5. 回读变化，逐项确认预期修改和未请求数据保持。中断时报告已改、未改和不确定文件；单文件写入成功不是跨文件事务。

## 控件结构

控件是 `.tui.widgets` 平面数组，原生字段为 `widgetId/widgetType/props`，不是 helper 输入的 `id/type`。

| 操作 | 直接编辑规则 |
|---|---|
| 新增 | 从准确控件默认或已确认同类实例取合法结构；分配本页唯一ASCII widgetId，保留原生类型。只生成pipe，禁用pipeh/pipev；标准开关优先switch-gauge。不为普通布局/静态文字新增业务Lua。 |
| 复制 | 深复制选定控件的完整有效记录，分配新widgetId；保留未知字段、图片完整preset、状态数组、权限和原绑定。按本轮要求重映射复制集合内部引用，指向集合外的引用逐项判断，不全局替换字符串。 |
| 批量移动/调整层次 | 修改目标记录的真实x/y/z/width/height，保持ID、属性和行为。z可重复，不因新增一项重排其它控件。大小变化不自动代表字体、边线和表格列宽已适配。 |
| 组合/解组 | 使用顶层group_id；同组为相同正整数，解组为0，不写children。复制出的组分配未占用组号；复制成员至少两个才保留组合，否则清为0。不要把可视group框或工业container当编辑组合。 |
| 删除 | 从widgets移除明确对象；同时处理指向它的页面bindings、动作、管道连接和实际Lua引用。不要留下悬空引用，也不为删一个控件删除整页、点位或业务记录。 |
| 改名 | displayName/props.text是文案，widgetId是身份。只有明确要求改身份才更改widgetId并处理使用方；正常文案/配色调整不换ID。 |

直接新建 `ui_list` 或 `list_view` 时，若控件和 `textStyle` 均未指定背景，在 `props` 中写入 `"backgroundColor": "#00000000"`，防止空列表或行间余白变黑。保留已有样式，按[行模板示例](property-page-containers.md#ui_list一行一个模板页面)检查空表和有数据时的运行画面。

`bindings[].controlId` 指向本页控件；复制需要新增对应绑定记录时，保留原variableId，controlId换为新控件。不能把绑定记录原样复制而仍指向旧控件。

管道 `props["pipe.connections"]` 中 `peer_id` 是同页对端控件ID。复制完整管段集合时重映射内部双方；删除时处理双方端点，保留仍存在的管道。集合外连接必须明确保留、断开还是重接，不能复制后占用同一端点。旧连接三键也要检查，规则见[管道](pipes.md)。

控件目标必须结合使用方判定。例如tab条目params中的controlId可能指向子页面控件，不因名字相同就改成本页新ID。字段中的点号保持字面键，不改成嵌套对象。

## 页面结构

目录从当前 `.tnp.paths.pages` 读取；页面代码在全工程大小写不重复。文件基本名与ui_code一致，页面脚本为相邻同名.lua；不假定固定pages目录，不引入.ui/.xui新格式。

| 操作 | 直接编辑规则 |
|---|---|
| 新建 | 需要整轮撤销时，用[建页与首页](../project/external-file-mode.md#建页与首页)的 `createPage` 和配套脚本。写合法 `.tui`，尺寸、背景和默认内容按请求；需要脚本才写配对 `.lua`。静态页缺少.lua本身不是错误。不因新页尺寸重选HMI型号。 |
| 复制 | 保留完整源页及已有配对.lua，写到未占用的新文件；更改新页ui_code及明确要求的名称。控件ID只需同页唯一，整页复制不必全改。默认保留原首页，是否把页内自跳转/宿主引用改指向副本要按业务判断，不全局替换原页代码。 |
| 整页换目录 | 文件命令按 [`movePage` 计划](../project/external-file-mode.md#整页换目录)移动原 `.tui` 和已有同名 `.lua`。保持文件名、字节、`ui_code`、控件 ID、绑定和页面引用。首页仍用原页面代码，已列入 `settings.pageOrder` 的路径随页更新。 |
| 页面代码改名 | `movePage` 不支持改名。仅用户明确要求改页面身份时，按下方使用方清单同步文件基本名、已有同名脚本、`ui_code` 及已有 `uiCode`。改标题只改 `displayName` 或 `windowTitleText`。 |
| 删除 | 删除明确的.tui及其实际配对.lua，保留无同名页面的公共Lua模块。处理首页和引用后再删除，不让首页或tab留下失效目标；不清空整个页面目录。 |

需要随页面身份同步检查的使用方：

- 首页 `homePageId` 使用页面代码，例如 `shift`。排序 `settings.pageOrder` 使用相对于 `paths.pages` 的文件名，保留子目录和 `.tui` 后缀，例如 `line/shift.tui`。移动页面时同步更新路径，保留其他设置和排序项。
- 外部文件改名不会调用设计器的setUiCode/变量仓库重命名。同步`.tnp.variables[].id`中准确的`local.<oldUiCode>.<suffix>`前缀及其`bindings[].variableId`、实际Lua/动作引用；保留suffix/name/scope/value，不用owner或显示名代替作用域迁移。删除页时同样处理该页本地变量的明确使用方，不删全局变量。
- `page.navigate.parameters.target`、真实窗口打开/关闭目标，以及Lua里实际页面调用；动态值不能靠全文替换证明正确。
- `tab.props.value[].id`、`ui_list/list_view.props.templateUiCode`及存在时的`titleTemplateUiCode`；保留标签name、params、图标、rows及所有其它条目，防止页面模板直接或间接承载自己。
- 其它实际页面ID字段、权限引用和项目脚本。字段名相似或文本内容相同不证明它是页面引用，先查使用上下文。

### 修改已有页面顺序

用 `hmi.py apply` 修改工程清单时，可以按索引替换单项，也可以在 `project.tnp` 的 `changes` 中替换已有的整个字符串数组。先读回实际顺序并将它完整填入 `oldValue`。例如，原来只列了首页，现在把子目录中的交接页排到它前面，仍保留原启动页。

```json
{"op":"replace","pathComponents":["settings","pageOrder"],"oldValue":["home.tui"],"newValue":["line/shift.tui","home.tui"]}
```

新顺序可引用同批 `createPage` 创建的页面。文件必须存在，路径不得重复。允许只排部分页面，未列出的页面会在其后按相对路径排列。仅修改排序不会切换首页。工程已有 `settings` 对象但没有 `pageOrder` 时，首次排序用 `{"op":"add","pathComponents":["settings","pageOrder"],"oldValue":{"$absent":true},"newValue":["line/shift.tui","home.tui"]}`。只有这个新增键可以在可撤销的文件批次里使用 `add`。已有键用 `replace`，不要把空数组、`null` 当作缺键。撤销首次排序会移除新增键，保留其它手工设置。旧顺序无效时，`check` 会给出警告，未修改排序的批次仍可保存。

## 行为与资源保持

结构编辑优先保留已有绑定、原生actions和交互配置，不把它们改写成Lua。只复制有Lua行为的控件时，核对实际显式事件、`onClick`+widgetId及按ID查找；确实需要新回调才增量修改原脚本，不能默认复制整个脚本或注册第二条动作链。复制结果若仍操作原控件，就不能称为交互等价。

图片继续使用C++图库工具返回的原短文件名、typed preset和完整状态组。复制已有合法图片配置不重复搜索图库；新增/替换资源才按用途查询。跨工程复制只使用本轮目标图库实际存在的资源，不能把源库存在推定为目标库存在。

保持UTF-8/BOM和现有脚本换行约定；未知有效字段、false/0/null、数组顺序及精确64位值不得被重新生成或数值转换丢失。不要使用会将JSON大整数转成浮点的编辑链路重写整个文件。

## 只验证新增和受影响部分

先核对：新增/删除数量、ID及映射、原控件/页面保持、引用去向、配对文件、首页与排序，以及是否越过授权范围。可复用 `python scripts/hmi.py check <project.tnp>` 检查结构和已知引用；检查失败先定位，不能删除业务数据来消除报告。

检查器仍有明确覆盖缺口：当前hmi.py不检查顶层variables与local前缀所指页面，也不验证tab输出params.controlId是否真实存在于目标子页。必须分别查目标页的widgets、变量ID的大小写唯一性与所有引用；不能从页面承载图检查通过推定这些项通过。字段关系详见[工程变量](../project/variables.md)和[页面承载](property-page-containers.md)。

涉及布局或资源效果且本轮要求看图时，仅用 `hmi_preview` 或已有设计器导图检查受影响页。用户要求真实按钮/导航行为时才按[DSH运行工具](../project/dsh-runtime.md)验收涉及的入口和目标页，不重跑旧案例。静态检查不证明Lua动态引用、实际字体绘制或按钮执行。

技能说明维护只做路由、示例和包一致性检查，不为文档创建演示工程、不启动模型或编译设计器。无外部MCP写权限时不擅自增加写桥，文件编辑本身就是本模式的正式路径。
