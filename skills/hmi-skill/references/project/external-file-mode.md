# 外部文件模式：小上下文、单次差量

用户指定工程或空工作区并要求制作时，用现有文件工具直接完成。下列路径相对技能根。只有宿主明确限定目标时，遵守该目标和权限。无需为文件编辑建立 MCP 会话。

第三方客户端仍需具备自身要求的登录状态、模型访问能力和工作区文件权限。仅能读文件时应明确说明尚未写入，不能根据客户端已安装就宣称完成接入。

## 仅用文件读写完成一轮

1. 新建时复制 `assets/starter/` 的完整目录结构到空目标，按任务设定工程标识、名称、首页和相对输出路径。已有工程只读选定的 `.tnp` 与相关文件。先检查 `schemaVersion`、`homePageId`、`paths.pages`、`paths.devices`。目录存在多个入口且目标不明时集中确认。不要编辑技能包、构建目录或 `.xdp`。
2. 只读下面表中命中任务的字段。记录源文件版本或包含稳定 ID 的唯一原文。按本轮请求修改，保留对象类型、同级字段、原有单独定制和无关函数。不能从显示名、控件顺序或示例点号推断实际引用。

| 任务 | 源文件与定位 | 核对 |
| --- | --- | --- |
| 属性、首页、历史、报警、配方 | `.tnp` 的 `settings.site`、`homePageId`、`history.groups`、`events.events`、`recipes` | [属性](../logic/settings.md)、[报警](../logic/alarms.md)，保留事件对象中的其他列表，首页对应真实页面 |
| 设备和点位 | `paths.devices` 下的 JSON，按 `deviceId`、`points[].pointId` 定位 | 核对驱动、地址段、类型、读写方向、采样和上报，按[联动流程](../devices/device-point-binding-workflow.md)检查使用方 |
| 页面与控件 | `paths.pages` 下的 `.tui`，按 `ui_code`、`widgets[].widgetId` 定位，检查 `props`、`bindings` | [页面格式](../pages/page-format.md)，校验 ID 唯一、页面跳转、数据来源与资源短名 |
| 行为 | 同目录同名 `.lua`，沿原事件注册查到真实函数 | [动作速查](../logic/lua-action-quick-start.md)，保留中文、编码和换行，同一动作只执行一次 |

3. 例子取自起步工程。修改首页标题时，先确认 `homePageId` 与 `ui_code` 都是 `home`，在 `pages/home.tui` 只改 `widgetId="title_label"` 的 `props.text`。改本地点名时，核对 `device/local_hmi.json` 中设备 `"0"` 的点 `"1001"`，只改其 `displayName`，保持地址和引用不变。其它工程以实际 ID 为准。
4. 保存前重新核对原文或版本。若已变化，重读后只合并不冲突部分。同文件尽量一次保存，多文件先准备并验证关联，再依次保存、逐项读回。保留改前内容，记录已成功、未写和冲突项。中断后核对现状再继续，不能假定跨文件原子性。设计器正在编辑同一文件时保留双方版本，不能用整页回写覆盖草稿。
5. 重新打开目标源，逐项检查引用、类型、Lua 入口与本轮预期。没有现场参数时先完成静态部分，列明未绑定项，不补造真实地址。分别说明文件读回、静态预览、运行验证和现场反馈的实际结果。

## 只用文件做一个可点击的按钮

从起步工程新建纯界面时，先确认没有页面、脚本、报警等引用示例点 `1001`、`local_value` 或 `LW0`。无需采集即可保留 `device/local_hmi.json` 的本地设备和空的 `"points": []`。接手已有工程时保留原有点表。

保留起步页的状态标签 `description_label`，将其 `props.text` 设为“待交接”。按[控件编号表](../../catalogs/controls/widget-id-prefixes.json)取按钮前缀 `bt`，在同页现有编号和 Lua 仍引用的编号中取最大数字加一。没有占用时用 `bt1`，不补零、不加分隔符。把以下对象加入 `pages/home.tui` 的 `widgets`，按已有布局避开其他控件。

```json
{"widgetId":"bt1","widgetType":"button","displayName":"交班确认按钮",
 "x":48,"y":224,"z":2,"width":310,"height":72,
 "visible":true,"enabled":true,"locked":false,"readOnly":false,
 "props":{"text":"交班确认"}}
```

在配对的 `pages/home.lua` 加入同一编号的回调。已有显式事件或动作时先检查原路径，避免重复执行。

```lua
function onClickbt1()
    ui:set("description_label", "二号已交接")
end
```

修改按钮文案只改 `bt1.props.text`，修改点击反馈只改回调里的目标文字。保留编号、内部名称和点击前的初始值。读回两个文件核对事件名和标签 ID。运行验收时点一次，确认状态从“待交接”变为“二号已交接”。

## 有命令行时的可选加速

- `python scripts/hmi.py inspect <工程> --limit 24` 返回入口、页和设备的相对路径、ID、数量及 SHA-256。按 `nextOffset` 传 `--offset` 续读。先定位再读取目标，摘要不能代替完整对象。保存后可运行 `python scripts/hmi.py check <工程>`。
- `inspect`、`check`、`verify` 始终指定同一份 `.tnp`。传目录时只查该层，必须恰有一个入口。多份并存时即使有 `project.tnp` 也要明确文件。从 `pages/` 执行时可传 `../project.tnp` 或绝对路径。同名副本可能连 `projectId` 和文件哈希都相同，换副本先重新 `inspect`，勿沿用旧计划或撤销回执。
- `python scripts/json_delta.py <目标文件> --expected-sha256 <该文件读时哈希> --changes-file <工程外的计划.json>` 用于单文件修改。JSON 用带旧值的标量改动。配对 Lua 可用 `{"changes":[{"op":"replaceText","oldText":"local limit = 30","newText":"local limit = 35"}]}`。原文必须唯一，多处修改基于同一份原文，重叠、哈希不符、混合换行时停止。该命令不执行脚本。
- 只有当前宿主已提供时才用 `hmi_project_context` 读会话目标和语言、`hmi_preview` 看效果、`hmi_native_query` 查原生契约。图库见[文件模式选图](../pages/picture-search-file-mode.md)。不能绕过已拒绝的操作。

## 接手威纶通导入工程

保留设计器导出的转换报告 JSON，独立于工程保存。只读运行 `python scripts/hmi.py inspect <工程> --import-report <转换报告.json> --limit 24`。没有报告时仍可查看现有工程，导入损失标为未知。

1. 先看 `importReport.association`。`manifestMatched` 表示目标工程 ID 和导入时的 `.tnp` 哈希都一致，可识别换目录的工程。`manifestChanged` 表示路径和 ID 相同但清单已改，`pathOnly` 仅匹配旧报告中的目标路径。后两种先确认归属。错配时查找正确报告，不修改工程来强行匹配。
2. 分别读 `counts` 的跳过、部分转换、未核实对象数。缺项为 `null`。`partialSourceCatalog=true` 时还可能有未读到的内容。按 `diagnostics` 的原窗口 `pageId`、从零计的 `sourceRecordIndex` 及 `code` 定位；起始页替换看 `sourcePageId` 和 `fallbackPageId`。未知代码、缺少位置的项集中待核实。诊断条数不能代替对象数。报告用 `importReport.nextOffset` 传 `--offset` 续读，核对 `importReport.sha256` 未变，工程文件另看顶层 `nextOffset`。
3. 保存接手时的文件清单和哈希，重开后分批比对页面、配对 Lua 和设备文件，定位后续人工修改。即使清单匹配或诊断为空，也不能据此认定导入无损或当前行为一致。逐项核对绑定、动作和运行反馈。

## 从一个控件看动作和反馈

接手已有页面时，先找控件所属页面，沿触发事件 → 原生动作或同名 Lua → 读写目标 → 反馈对象查证。只有文件工具也能按这个顺序读原文。有命令行时可只读追踪，命令不会加载运行器或执行工程脚本。

定位时始终同时使用页面 ID 和控件 ID。跨页跳转核对 `navigation.definition`、目标页的 `ui_code` 及 `sources` 记录的文件版本。有人同时修改时重新读取受影响的文件，保留无关的手工改动。出现 `deviceDisabled`、`deviceEnableConflict` 或 `checkPointAccess` 时先核对设备标志和点位权限，继续可以确定的修改，集中列出待确认项。静态追踪无法证明采集正在运行。

以随包的 `assets/examples/pump-station-business` 为例，其他工程使用实际页面和控件 ID。

| 想确认什么 | 读取步骤 |
| --- | --- |
| 点刷新后谁更新文字 | `python scripts/hmi.py trace assets/examples/pump-station-business --page home --widget refresh_status`。看 `callback`、`calls`、`point` 和 `controlUpdate`。按 `line` 核对条件和异常分支。 |
| 启动按钮写哪个点 | 同一命令将控件 ID 换成 `start_pump`。按 `pathComponents` 看动作参数和写入算法。`sameAddressReader` 表示同页读取相同地址的控件。要确认动作成功还需核对运行反馈及数据质量。 |
| 开关为什么没反应 | 换成 `pump_switch`。普通 `switch` 和 `toggle_switch` 拨动时派发 `click`，被动刷新不派发 `valueChanged`。核对 [Lua 回调](../logic/lua-events.md)、可写权限、共享读写地址与独立写地址。 |

查询用页面、配套脚本和按需读取的点表生成当前结果。控件和点位以 ID 为准，图表和表格按 `bindingId` 分系列。显式回调优先于同事件的自动命名。用 `nextOffset` 续读，检查 `sources` 的版本，变化时重新查询。`review` 汇总动态参数、同址多点、跨事件调用等需回源核对的地方。仅静态分析可识别的直接调用和简单函数传参，分支、公共库、内联代码及动态执行需另查。不得据此宣称运行已通过或删除未命中的代码。

发现 `supersededRead` 时先看 `supersededBy` 指向的绑定。即使同一个开关，最终显示值和写入操作也可能来自不同地址。改前核对[运行时绑定优先级](../devices/bindings-and-value-sources.md#判断运行时实际读取哪个来源)。

Lua 中还要检查 `pcall(function() … end)` 内的实际调用、表格 `setWnd` 指向的控件和 `ui:executeAction` 的参数表。对 `page.navigate` 核对目标页面是否存在，对 `variable.write` 核对 `target` 的设备、段、地址、类型、长度和写入算法。用 `refs` 反查字面量目标，遇到动态动作或拼接参数按行号回源核对。跨设备套用模板时，脚本直接写点或动作名未能确定的实例会列入 `pending`，先核实各实例实际指向再继续。

`unregisteredPoint` 只表示在当前点表中没有找到唯一对应的定义。工程可以直接读写本地地址，例如 `localAddress` 为 `LW60` 时，先核对本地地址用途和读写双方，避免自动建点或换址。同址多个定义另标为 `ambiguousPoint`。动作参数错误或无法静态解析时核对 `checkActionParameters`，不要把它当成已经执行成功的写入。

## 查找使用位置

直接读所选工程，不启动设计器。以下示例 ID 来自技能包的教学工程，实际修改使用目标工程返回的 ID。

| 要确认的内容 | 命令 |
| --- | --- |
| 某个点的历史、报警、控件和脚本引用 | `python scripts/hmi.py refs <工程> --point 1001`，也可指定唯一的精确点名 |
| 设备使用处 | `python scripts/hmi.py refs <工程> --device 0` |
| 页面中的控件、首页和其他页面指向它的导航 | `python scripts/hmi.py refs <工程> --page home` |
| 指定页面的按钮、绑定、常见 Lua 回调 | `python scripts/hmi.py refs <工程> --page home --widget ack_button` |

按 `matches[].path`、`pathComponents` 或脚本 `line` 读取局部。结果默认返回 24 项，按 `nextOffset` 传 `--offset` 继续。绑定可能仅保存设备、地址段和地址。核对 `enabled`、类型、长度、位偏移、同址点和方向。在改变点位地址前，先按原地址查一次。将 `needsReview` 标记的同址歧义、动态变量、脚本调用或编码问题集中核对。静态扫描不能穷尽跨寄存器重叠、表达式、封装函数和动态生成的引用，零命中不能作为安全删除依据。

## 一轮保存与撤销

支持 JSON 标量替换、[创建页面与切换首页](#建页与首页)、[在已有页面增删或复制控件](../pages/structural-file-editing.md#控件和回调一起改)、配对 UTF-8 Lua 的替换和追加。命令只用 Python 标准库，已安装的 Lua 和设计器提供额外检查。先用 `inspect` 取得 `projectId`、`manifest.projectKey`、每个目标文件的 SHA-256。项目位置变动后重新定位。计划、回执和回执旁的 `.undo.json` 放在工程与技能包之外的私有工作目录。计划和私有撤销文件可能包含源文件全文，避免在对话、日志或发布包中公开。

下面的结构示例针对 `assets/examples/validated-lua-click` 的工程副本。用本轮真实返回值替换尖括号占位。数组下标从 0 开始，先核对对应的控件 ID。同一个文件的操作合并为一项，最多 32 个文件。`files` 是一层数组，每个文件对象都直接放在里面。`changes` 只放当前文件的操作，每项有 `op`。如果提示 `files[i].changes[j] is a nested file entry`，把误放在这个下标的完整文件对象移到外层 `files`，检查后续项，保留原操作及版本摘要。拒绝后先对照报错和历史，避免重复提交相同参数。

```json
{
  "projectId": "<projectId>",
  "projectKey": "<manifest.projectKey>",
  "files": [
    {"path":"pages/home.tui","expectedSha256":"<TUI 哈希>","changes":[
      {"op":"replace","pathComponents":["widgets",0,"props","text"],"oldValue":"Acknowledge","newValue":"确认状态"}
    ]},
    {"path":"pages/home.lua","expectedSha256":"<Lua 哈希>","changes":[
      {"op":"replaceText","oldText":"ui:set(\"ack_status\", \"ACKNOWLEDGED_V2\")","newText":"ui:set(\"ack_status\", \"确认完成\")"}
    ]}
  ]
}
```

- 保存用 `python scripts/hmi.py apply <工程> --changes-file <计划.json> --receipt <本轮回执.json>`。JSON 旧值须类型一致。Lua 旧片段须唯一且不重叠，普通替换的新片段也要能唯一定位。删除整段时将 `newText` 设为空字符串。本地有配套 Lua 时先做语法检查，未提供时回执标记 `luaSyntax: unavailable`。提交前检查拟保存的工程，写入后逐文件读回。遇到冲突重读受影响部分，不能重放旧计划。
- 跨页复制后读回 `files[].layoutReview` 及 `files[].crossPageCopies[].luaReview[]`。先按交叠区域核对新增控件，避免遮住手工控件。有提醒时按[源回调、目标回调和实际写入的控件](../pages/structural-file-editing.md#控件和回调一起改)复核，尤其要逐个试验来自不同页的同名按钮。回执中的提醒表示已保存的内容需要复核，不要重放原计划。
- 只改脚本时，回执的 `files[].pairedPageSha256` 记录配套页面的摘要。预览会在导图前后核对页面和脚本。`preview.pages[].scope` 为 `receiptStaticPage` 表示核对了本轮页面，`currentStaticPage` 仅表示当前页面。两者都不能证明脚本已执行。若预览为 `incomplete`，先核对回执及文件，已保存的修改不要重复执行。
- 需要撤销时，将命令中的 `apply` 换为 `undo`，使用同一份未改动的计划和回执。成功后在回执旁生成 `.undone.json` 记录。无关 JSON 属性继续保留。同字段有后续修改、目标身份无法核对或同一 Lua 又改过，停止整轮并列明冲突。若异常回执标为 `partial_commit`，先比较保留项和已恢复项，不能宣称已全部撤销。
- 两个命令均可传 `--designer <设计器路径>`，也可使用已配置的 `TN_HMI_DESIGNER_PATH`。保存成功后按涉及的页面去重导图，读取 `preview.pages` 中成功项的图片。预览失败或页面已变更时说明实际情况，不能重发已成功的写入。外部设备操作、发布和独立工具写入不在本轮记录中。

只有请求实际运行验证时才使用独立的 [编译和运行工具](dsh-runtime.md)；不要直接执行旧 `--compile` 命令，它会按名称结束其它 tn_app。运行工具不开放普通 MCP 写入/部署权限。

从空工作目录创建时，`hmi_project_context` 的 `projectStatus:"empty"`、`manifest:null` 是正常入口，
仍以返回的本会话 root 为边界，用 `hmi.py init <root> --into-workspace` 创建，再重新取得上下文。
构建、预览和原生工程查询仍须已有唯一合法 TNP；不要让用户先手工建工程，也不绕过已有文件保护。

先核对本轮可用工具，不能只因技能提供脚本就假定会话有Shell。有Shell时按下述inspect/update快路径；只有read/edit/write时，按工具支持的offset/limit读取真实目标控件块，使用含稳定ID的唯一上下文做精确修改。不要读完整大页来改几个标量，也不要把无法执行的命令交给用户后声称已完成。文件/行范围变化后重新定位，不重放过期上下文或用全页replaceAll修改同名键。

### 建页与首页

先读 `inspect` 返回的工程入口、`homePageId` 和源文件清单。只切换已有页面时只传下面的工程文件项。只新增页时省去工程文件项，保留原首页。需要分几次完善时，从第一批起就使用[同一个请求目录](#跨批记录与整条需求撤销)，这样可以整轮撤销。

需要同时建页、添加点击脚本、指定首页和页面顺序时，可以一次保存。将新 TUI、配对 Lua、已有工程清单写成 `files` 中并列的三项。首页和页序放在同一清单项的 `changes` 中。用实际工程文件名、页面目录、当前首页、尺寸和清单 SHA-256 替换示例值。将目标页面的完整原生 TUI 对象放到 `page`，本例只展示空白页和一行脚本注释。

```json
[
  {"path":"pages/shift.tui","expectedSha256":null,"changes":[
    {"op":"createPage","page":{"ui_code":"shift","displayName":"交接班","pageWidth":1280,"pageHeight":720,"widgets":[],"bindings":[]}}
  ]},
  {"path":"pages/shift.lua","expectedSha256":null,"changes":[
    {"op":"appendText","newText":"-- 交接班页面\n"}
  ]},
  {"path":"project.tnp","expectedSha256":"<当前清单摘要>","changes":[
    {"op":"replace","pathComponents":["homePageId"],"oldValue":"home","newValue":"shift"}
  ]}
]
```

1. 在已有页面目录下使用未占用的文件名。新页 `ui_code` 和文件名主干逐字一致，整个工程内唯一。每个新 TUI 只放一项 `createPage`。若由现有页面复制，逐一检查导航、脚本、绑定及权限。要组合自动分配的控件 ID 时，下一批再加入控件及对应回调。
2. 静态页可以省略 Lua 项。需要脚本时，同批创建同名小写 `.lua`，用 `appendText` 写入实际代码。发现已有同名脚本时保留它，单独的 Lua 可能是公共模块。新建文件才用 `null`，不能借此替换已有文件。
3. 首页值写页面 ID，区分大小写，不含目录和扩展名。保存后读回 `homePageId`、`homePagePaths` 和 `homePageSha256`，用 `inspect` 再核对。提供设计器时会导出目标首页的静态图。实际运行时还要确认启动页面和按钮反馈。
4. 撤销新页需要确认页面和配套脚本未被另行改动，且保留文件没有依赖该页。遇到冲突时保留现场，先核对菜单、跳转、权限、页面排序、模板与 Lua。动态拼接的引用需要人工或运行核对。直接在命令外创建的文件不会自动计入本轮撤销。

### 整页换目录

用目录列表核对目标文件夹的实际大小写。文件命令 `inspect` 的 `pageFolders` 按工程根目录给出已有子目录，包含空目录。目录还有下一页时用 `--offset <nextFolderOffset>` 续查，文件清单另看 `nextOffset`。页面根目录直接看 `paths.pages`。目标文件尚不存在是正常情况，不用反复试读或猜文件名。先核对目标 TUI 和同名 Lua 均未占用，提交时工具还会复查。

用户要求把页面移入已有文件夹或移回页面根目录时，用 `hmi.py apply` 的 `movePage`。移动时 `files` 长度必须是 1，唯一的 `path` 是原位置的 `.tui`，它的 `changes` 也只有一个 `movePage`。工具自动处理同名 Lua、清单里的页面顺序和首页。不要另列 `.tnp`、`.lua` 或目标路径。移动成功后读回新位置，再另开一批改内容。若因混批被拒，检查历史确认未写入，拆开计划再提交。要改页面代码或复制页面，另按[页面结构](../pages/structural-file-editing.md#页面结构)处理。

先用 `python scripts/hmi.py inspect <工程>` 定位目标页，按 `nextOffset` 续读。核对 `paths.pages`、`sources[].path` 和 `pageId`。源与目标都用相对于工程根的路径，文件名连同大小写保持一致。目标目录必须已存在，目标 TUI 和同名 Lua 都必须空闲，即便源页没有脚本。示例把 `home` 移到已有的 `line` 目录，尖括号替换为本轮实际值。

```json
{
  "projectId": "<projectId>",
  "projectKey": "<manifest.projectKey>",
  "files": [{
    "path": "pages/home.tui",
    "expectedSha256": "<该页的 sha256>",
    "changes": [{
      "op": "movePage",
      "targetPath": "pages/line/home.tui",
      "expectedLuaSha256": "<该页的 lua.sha256>",
      "expectedManifestSha256": "<manifest.sha256>"
    }]
  }]
}
```

1. 三个版本字段都必填。`lua` 为 `null` 时写 `"expectedLuaSha256": null`，不补空脚本。已有空脚本仍用其真实摘要。清单没有排序项时也要传清单摘要。
2. 先查[本次需求的历史](#跨批记录与整条需求撤销)，按 `nextPlan` 保存计划。首批用 `python scripts/hmi.py apply <工程> --changes-file <目录>/0001.plan.json --request-dir <目录>`。预检后若原处有手改、配对状态变化或目标被占用，停下重读两处与清单，保留新内容，不强行覆盖。
3. 成功后检查原目录，确认原 TUI 和配对脚本已移走。用 `inspect` 核对新位置的页面代码、TUI 和已有 Lua 字节摘要与移动前一致。已列入 `settings.pageOrder` 的 `home.tui` 在原序号更新为 `line/home.tui`，路径相对于页面根。未列入时不补项，保留 `homePageId`。再用 `python scripts/hmi.py check <工程>` 核对。
4. 改文案、绑定或脚本另开一批，沿用同一个 `--request-dir`，按当前路径和摘要生成新计划。用 `history --details` 核对各批回执。整轮撤销用 `python scripts/hmi.py undo <工程> --request-dir <目录>`。若新位置有后续手改或原位置被占用，保留两处文件并核对冲突。其他工具直接移动的文件不计入这份历史。

## 保存或撤销中断

先等正在写入的进程结束。发现 `.hmi-task.lock` 或 `state=writePending` 时，磁盘可能只有半批结果。不能依据单个文件、空历史或旧回执判断整轮已保存，不能删锁、继续编号、覆盖文件或直接重试。

使用便携命令保存或撤销时，回执和临时恢复记录位于工程与技能包之外的私有目录。先只读检查 `python scripts/hmi.py recover <工程> --receipt <这次操作的输出回执路径>`。即使回执尚未生成也按下表传入原路径，不要传入 `.recovery.json`、`.undo.json` 或计划。记录可能包含源文件全文，不能上传、贴到对话或放入示例工程。

| 中断操作 | 要传给 `recover` 的路径 |
| --- | --- |
| 单批保存、模板同步、设备或 Lua 任务提交 | 原命令指定的 `--receipt` 路径 |
| 单批撤销 | 原保存回执的完整文件名再加 `.undone.json` |
| `--request-dir` 分组保存或同步 | 该目录中的 `0001.receipt.json` 等实际批次名 |
| 整条需求撤销 | 该目录中的 `request.undone.json` |

分组操作可先用 `history` 查看 `candidateReceipts`，这只是候选文件名，须核对原操作和工程。已确认写入进程退出、工程及原回执匹配且 `repairable=true` 时，在有权恢复该轮的前提下，给同一条检查命令加 `--repair`。只读咨询不要执行修复。

- `pendingRollback` 表示未发布完整回执。修复回到**本次操作开始前**，返回 `rolledBack`。撤销中断时会回到尚未撤销的版本。
- `committed` 表示回执和保存后的版本已核对。修复只收尾，返回 `finalized`，不再次写入变更。
- `blocked` 表示活跃写入、旧锁、证据缺失或版本冲突等。保留文件、锁和外部记录，集中说明冲突，不强制覆盖。修复本身中断时仍先查同一条记录。

完成后重新查历史、读回受影响的源文件、运行 `check` 并核对预览。若为 `designerWritePending`，等待原生设计器完成保存，异常退出后用设计器重新打开原工程处理事务。外部工具自行写入的文件使用其自身的版本记录。上述恢复只覆盖本工具写前记录完整的批次，不承诺断电原子性。

## 按钮与脚本直接编辑

“原生功能”同样由AI直接编辑文件：已有跳转、绑定、写算法、配方/系统actions修改真实`.tui/.tnp`；需要自定义业务逻辑才编辑配对`.lua`。先按[按钮与脚本工作流](../logic/script-and-button-workflow.md)确认唯一事件入口，查本轮确需的方法，不为每个按钮加载整个Lua目录或生成脚本。沿用实际专用按钮、V2事件或原有回调，不重复执行同一副作用。

## 跨批记录与整条需求撤销

同一条自然语言需求涉及多页、多批、模板同步或后续补齐时，在工程与技能包外建一个私有空目录。一次需求共用一个目录，后续独立需求另开。不要把用户原话或凭据用作文件名。以下操作使用同一份源工程和同一目录，每批仍按实际需要合并文件。

| 时机 | 操作 |
| --- | --- |
| 首次或重新接手 | `python scripts/hmi.py history <工程> --request-dir <目录>`。`empty` 只表示该请求目录没有已登记的批次，即使它已有计划文件。用原请求目录查询。未使用分组目录的手工编辑要查实际文件和原工具历史。已有批次时检查 `state`、`nextPlan` 和实际文件，避免重复写入。加 `--details` 可查看文件版本、变动数量和控件 ID。 |
| 修改文件 | 用本轮新读到的版本准备上节计划，保存为目录中 `nextPlan` 指定的文件。首批示例为 `python scripts/hmi.py apply <工程> --changes-file <目录>/0001.plan.json --request-dir <目录>`。不要同时指定单批回执。 |
| 同步模板 | `python scripts/hmi.py sync <工程> --template <已登记模板ID> --request-dir <目录>`。首次登记改用模板计划的 `--changes-file`。只有实际保存的同步占一批。 |
| 确认结果 | 保存可加 `--designer <设计器路径>`。读回已改动内容，检查新预览和仍需确认的项目。失败、中断或超时后先查历史和源文件。已保存的计划和回执保持不动。明确被拒且确认没有写入时，保留失败计划副本，按 `nextPlan` 给出的编号修正，编号可能与被拒计划相同。 |
| 交给内置 AI 继续（可选） | `python scripts/hmi.py handoff <工程> --request-dir <目录>`。只在需要交接时执行。工程内的 `.tn-ai/source-handoff.json` 只保留最近一次主动导出的需求编号、状态、文件相对路径和修订信息。继续保存或撤销后需再次导出才能更新。内置 AI 按[接手流程](designer-connected.md)核对，第三方工具可继续独立编辑。 |
| 用户要求整条撤销 | `python scripts/hmi.py undo <工程> --request-dir <目录>`。按逆序合并各批的撤销结果，通过校验后统一保存。不得拆开回退已编组的单批。成功后历史状态为 `undone`，原目录不再接受新修改。 |

`changedBetweenBatches` 和 `changedSinceLastSave` 只表示记录之外的版本差异，不能推断作者。先读涉及的属性。能分离的改动保留，同一属性、脚本或新依赖冲突时检查冲突批次及文件。出现 `missingOrChangedEvidence`、记录缺失、`partial_commit` 或不明中断时先核对实际文件和原回执，禁止自动重放。全目录私下保留，计划、私有撤销数据可能含源文件正文。手动文件操作、服务调用、设备写入和发布不属于这条文件历史，不能声明已随工程撤销。

## 控件和页面结构直接编辑

控件增删复制/分组以及页面新增、复制、改名、删除，按[结构文件编辑](../pages/structural-file-editing.md)使用现有文件工具直接改 `.tui/.lua/.tnp`。任务入口为 `modify-control-structure` / `modify-page-structure`；已有新增和属性修改仍可用 `page_builder`，它未提供的结构操作不编造新命令、不改成运行Lua。同文件合并编辑，身份变化只同步真实使用方，保留其它数据；不把普通文件模式换成内部MCP写入。

## 设备与点位配置

普通修改按上表直接改设备 JSON。涉及批量点位和绑定迁移，具备 Python 和 Lua 时可用 `hmi_tasks.py device-inspect` 取目标 ID、引用和快照，再用 `device-plan/device-apply` 一次规划与提交。无命令行时逐项核对同样的来源和引用。删除与禁用分开。地址运算限 LOCAL/通用 Modbus TCP，动态 Lua 和有歧义引用需要明确处理，不能声称全引用自动重构。

新增 `device/*.json` 或修改设备/点位参数，不等于使用 Lua 协议客户端。
新增选 `authoring_context.py --tasks add-device-and-points`；已有设备/点位修改选
`--tasks modify-device-and-points`，绑定选 `--tasks bind-control`。这些分类统一读取联动流程，不逐个重复请求相同上下文。只有请求确实要写 Lua 通信代码时才查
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
