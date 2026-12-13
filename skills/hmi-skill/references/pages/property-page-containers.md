# 页面容器：身份、实例与可见区域

先区分 `group`（可视框）、顶层 `group_id`（编辑器组合）、`tab`（子页面宿主）、`ui_list/list_view`（模板页面重复实例）。`container` 在此产品里另有工业液位容器含义，不要按 Web 通用容器把 children 塞进去。

## tab：标签项绑定页面身份

`props.value` 保存按顺序排列的标签配置。每项 `{id,name,image,visible,params}`。id 用目标页面实际 ui_code，name 写标签文字，image 写图标引用，visible 控制标签可见，params 保存类型化输入和输出数组。旧字段 `param` 是占位文字。

正确（工程已存在 overview 和 alarms 两对 .tui/.lua 文件）：

```json
{
  "showTabBar": true,
  "singleActivePage": false,
  "lazyLoadPages": true,
  "value": [
    {"id":"overview","name":"总览","image":"","visible":true,"params":[]},
    {"id":"alarms","name":"报警","image":"","visible":true,"params":[]}
  ]
}
```

错误：`{"value":["总览","报警"]}` 不是对象列表，无法表达页面身份；`id:"报警"` 也不能靠 name 显示匹配到 alarms 页面。

### 给已配置子页传字符串输入

在目标条目的 `params` 中写 `{"type":"input","name":"qa_token","value":"QA_CHILD_PARAM_17"}`，
不是在容器根写inputParam，也不是让父页提前改子页标签。现有运行路径在创建子页、执行buildPage前，
把每个input条目的name/value放入该子页host的dialog vars；这里的value按字符串传递，不能据此承诺任意typed对象。
子页按钮可以 `local token = ui:getDialogVar("qa_token")`，再 `ui:set("param_value", token)` 更新真实label；
getDialogVar返回string，缺值可能是空字符串，不要只判断nil。不要把预期token硬编码在子页Lua中。

tab的props.value必须是条目数组；`{"value":[条目...],"Count":2}` 不是该控件的原生包装。
设计器保存QVariantList，运行端tabEntriesFromVariant只接受List；把PowerShell集合展示包装当原生值会使子页未创建。
遇到这种已确认的错误结构应明确修为数组，保留全部原条目/参数/文字，而不是要求运行端兼容错误格式；
有效结构内的未知字段仍保留，不能推广为任意对象都自动解包。
核对的是原始.tui的实际JSON类型；PowerShell Select-Object等投影的集合展示可能出现value/Count，
不能把该展示当作源文件内容再要求恢复。保留规则与修正要求都以原始文件或可匹配其hash的读取证据为准。
字符串输入和下节普通edit的control字符串输出新增/修改已有隔离运行器证据；其它参数类型、热更新和完整关闭组合仍需另验。关闭脚本字段、拒绝返回值与子页page.back语义见[生命周期](lifecycle.md#拒绝关闭不是隐藏页面)，不能从参数读回推定关闭行为。

### 把子页控件的值输出给父页

输出不是`type:"input"`的反向写入。在该子页的tab条目`params`中，用`type:"control"`指定真实子页控件，
`name`是父页读取的输出别名，`controlId`是子页的直接控件ID，例如：

```json
{"id":"output_child","name":"输入页","image":"","visible":true,"params":[{"type":"control","name":"exported_text","controlId":"source_edit"}]}
```

子页实际存在普通`edit`控件`source_edit`时，运行端监听其真实`textChanged`并把当前字符串发布给父页。
父页按钮用`local value = ui:getIt("exported_text")`读取，再`ui:set("output_status", value)`更新实际标签；
不是`getDialogVar`，也不需要子页用`setIt`写出一个假输出。输入参数与控件输出别名是不同的宿主数据层。

源控件初始化/值变化的发布依赖当前运行器链路；验收应真实输入至少两个不同值后分别读取父页，不能只看
`params`存在或把预期文字写死。不要用子页`ui:set`更新源控件来代替真实输入事件：通用setter会屏蔽信号，
不能据此假定与用户输入具有相同发布时序。

- 输出当前表格行的业务字段时，在参数中写 `widgetType:"grid"` 及逻辑列 `field`。例如用户点了数量单元格，`field:"record_code"` 仍取同一行的编码。省略 field 时输出从 1 开始的行号。
- 输出树的当前选择时，写 `widgetType:"tree"`。父页得到节点显示文字。业务需要稳定节点 ID 时，在子页用实际树控件的 Lua getter 读 ID。

缺控件、空别名、关闭后的输出及生命周期组合分别验收。

源码：`container_controls.cpp::watchTabOutputControls`、`runtime_page_host.cpp::publishTabOutputsToOwner`、
`runtime_lua_util.cpp::CUILuaUtil::getIt`；公开查询为`python scripts/lua_api.py ui:getIt`。

`showTabBar` 只控制标签栏外观；`singleActivePage` 控制配置子页实例的保留策略。false 可保留多个子页；true 在切换时释放非当前配置页，按需重新创建目标子页。这会影响子页 Lua VM、局部变量、定时器和初始化逻辑，不只是省一条标签栏。

切到其它子页再返回时，保留模式的 Lua 局部计数可继续，单活动模式则随新VM重新初始化；不能用父页缓存或全局变量假装“子页实例未释放”。运行 `pageInstanceId` 是宿主/页面/槽位身份，可在重建后复用，不是唯一创建代次；要核对释放，应检查真实旧对象销毁、活动子页及重新初始化行为，不能只比较ID。

父页自定义导航按钮用 `ui:set("page_host", "overview")` 选择 tab 中已配置的页面；`page_host` 必须是当前页的 tab 控件 ID。它不替换父页，可与 `showTabBar:false` 配合避免重复导航栏。`lazyLoadPages:true,singleActivePage:false` 表示首次访问才创建、之后保留，并非每次返回都重建；`singleActivePage:true` 则按单活动页策略释放非当前页。

原生 `page.tabSwitch` 的 `tabControlId` 使用 tab 控件的真实永久 CID，`targetTabId` 使用子页的实际 `ui_code`。需要先创建 tab 时，先保存并从回执取得永久 CID，再保存引用它的动作。`dependsOn` 填批次内的变更 `changeId`，用于确定执行顺序。

`lazyLoadPages` 是原生布尔属性，默认 `true`。需要预载全部可访问的配置页时，设置 `props.lazyLoadPages:false` 和 `props.singleActivePage:false`。通过 `hmi_capability_query` 查询 `tab` 的这两个字段，并从保存后的控件属性读回实际布尔值。

配置页使用目标页面的 `rightLevel`。权限不足时隐藏该标签，并保持其余标签的配置顺序。降权会关闭受限子页，保留预载或延迟加载模式中其他已加载的可访问实例。重新授权会恢复标签，子页按当前加载策略重新创建。验收时在同一父页完成低权限登录、尝试打开、授权后操作、退出和重新授权，并实际验证子页可见性及动作回执。

### 真正关闭后重新打开

子页的 `page.back` 通过关闭生命周期后，会从owner和tab中移除并销毁该页。此时仅 `ui:set(tabId, childId)` 选择旧标签不能保证重建；父页按钮应调用已有的tab打开动作，准确指定本页真实tab控件：

```lua
local ok = ui:executeAction("page.navigate", {
  target = "editor_child", -- 工程中真实子页ui_code
  navigationMode = "tab",
  tabTargetScope = "sibling",
  tabControlId = "editor_tabs" -- 此按钮所在父页中的真实tab控件ID
})
```

这里的`sibling`是目录发布的字面枚举，不是可随意替换的`current`；从子页调用到上一级容器是另一目标范围，不能照搬父页按钮的身份假设。动作返回true仍需核对真正加载的子页、可见性和按钮。该父页打开路径及一次重开后再次关闭已在隔离运行器验证，未认证所有弹窗/嵌套组合或普通桌面。

真正关闭会丢失只存在该页Lua局部变量和控件中的草稿，重开应自然重新初始化；需要保留业务数据应显式设计持久层，不能用额外复位脚本伪装对象重建。运行pageInstanceId可能复用，不能单靠编号变化断言销毁；应核对旧对象失效、owner中不再存在，以及新页实际初值和Lua状态。

`ui:set` 切换配置页后，用真实活动子页、页面可见性及按钮动作验证结果。返回值和请求 ID 回显只表明设置调用已处理。配对运行端已在隔离工程验证延迟加载子页的首次导航、切换和权限恢复。业务确实需要预加载时，再显式使用 `lazyLoadPages:false,singleActivePage:false`。

新建多个子页时显式填写各页根 `displayName`，同时保持唯一稳定 `ui_code`。`page_builder` 未给显示名时可回退“首页”，不能只在需求里写“名称不同”却让产物仍同名；名称也不能代替 tab 条目的 id。

隐藏标签栏还有键盘语义：当前 `CBoundTabWidget::keyPressEvent/focusNextPrevChild` 将普通 Tab/Backtab 用作切页，而不只是让表单移动焦点。需要在子页中用键盘连续编辑时，优先保留原生标签栏；不能仅因画面更简洁而隐藏后声称输入焦点行为不变。预先加载子页时，其初始化可能早于父页脚本写入初值；初始草稿、真实生效值和“数据尚未就绪”应分开，定时重读不得覆盖用户正在编辑的草稿。

需要跨页继续的采样/演示流程由持久父页或已有工程级机制统一推进，子页只发命令和刷新；不要在每个子页复制推进器，也不要把唯一推进器放在会被导航替换的子页。唯一业务推进器不等于禁止子页刷新定时器：需要实时读数或连续曲线时，子页可用自己的生命周期userTimer读取共享状态并刷新/追加，不能只在init或点击中刷新却宣称自动更新，也不能重复推进父页的业务阶段。预加载保留模式下，隐藏子页的userTimer仍会运行；单活动页切走销毁后，返回会重新初始化，详见[隐藏子页与周期回调](lifecycle.md#隐藏子页与周期回调)。页面Lua局部变量仍不是父子页共享或持久状态，不将这一已测分支外推全部惰性/嵌套组合。

正确：大页面很多、状态已由工程变量/数据模型托管，可选择 singleActivePage=true 并让子页初始化可重复执行。错误：把编辑中的关键数据只放 Lua 局部变量，再切换单活动页并期待下次进入还在。旧工程未保存 singleActivePage 时可能结合 showTabBar 走兼容推断；新工程显式保存，不依赖旧推断。

子页尺寸和父容器区域需要同时设计。当前 tab 的托管 `CScaledPageWidget` 会启用 `setScaleControlsToFit(true)`，按可用视口适配子页的既有绝对布局；这不是 Web 响应式重排，也不能据此承诺字始终可读或 list_view/ui_list 同样缩放。`hmi.py check` 深检查拒绝可见 tab/列表模板的无效引用及承载环；普通 page.navigate 的往返不属于承载。运行端 `hostedPageWouldReenter()` 会拒绝自引用/递归创建并可能留下空白嵌入页，这不是功能成功证据，不应依赖该回退掩盖配置错误。

导入固定尺寸的 WinCC 子画面窗口时，若读回 `props.clipHostedPage:true`，子页按原设计尺寸从左上角绘制，超出窗口边界的部分裁切。该属性本身不会提供滚动条或滚动交互。保留该布尔属性和 `showTabBar:false` 可保持无边框的导入效果。核对时分别读取父窗口和子页的尺寸及初始可见性。

## ui_list：一行一个模板页面

新建 `ui_list` 或 `list_view` 时，若 `props.backgroundColor` 和 `props.textStyle.backgroundColor` 均未指定，在 `.tui` 的 `props` 中显式写入 `"backgroundColor": "#00000000"`。保留指定的底色和文字样式。复制、同步或修改已有控件时不批量补色。

运行预览分别检查空列表和只有一行的列表。透明区域应露出父页背景，尤其留意行模板右侧和底部。只看到设计器里的模板名时，还需要看运行端的行内容和余白。

运行时操作先区分包装类：`ui_list` 用 `local rows = CLuaUIListUtil(); rows:setWnd(ui:getDialogCode(), "实际ui_list控件ID")`；`list_view` 用 `ui:getListView("实际list_view控件ID")` 或 `CLuaListViewUtil()+setWnd`。`getListView`不会接受ui_list，类型不匹配返回nil；两类setWnd都返回void。`getDialogName()`是显示名，重复“首页”等名称会产生绑定歧义；构造包装时优先当前稳定页面代码。父页与行模板使用明确显示名，但不能用显示名代替身份。对象每页取得一次复用，不在循环中反复创建。

`setHelp/addHelp`填入的列名须匹配真实模板控件ID；附加稳定ASCII `row_id`等业务键可以只存数据，不要求模板中出现同名控件。判重和定位更新用`get(row,"row_id")`读取各列表实际数据，不以中文显示名、行号或两列表共享的布尔标记判断身份；一个列表失败时也不能阻止另一个缺失项的正常补齐。`getProp(row,"模板控件ID","text")`用于核对真实实例，不是业务主键。逐字段检查名称/状态非空，再组合反馈；空字段拼成`"/"`不等于成功读回。需要同时检查setHelp/addHelp的bool、真实size和实际PNG，不只查看输入数组。Windows旧Lua字符串边界见[值与错误](../logic/lua-values-and-errors.md#windows-旧-lua-字符串边界)。

| 字段 | 含义 |
|---|---|
| `templateUiCode` | 每行使用的已存在模板页面，不是文件绝对路径。 |
| `rows` | 每项为行数据对象；每行创建子页面实例。空 rows 保持空内容，不自动生成样例行。 |
| `titleTemplateUiCode` | 可选标题区模板；与普通 title 文字不是同一用途。 |
| `pageSize` | 每页最多显示的条目数，至少 1；不是像素高度或总数据条数。 |
| `minRowHeight` | 行最小逻辑高度；实际行高还至少满足模板页高度。 |
| `titleHeight` | 标题宿主的固定逻辑高度；减掉此区域后才安排正文，模板不会自动缩放以适应此高度。 |
| `separatorWidth` | 分隔占用量，当前路径限制 0..32，影响行总高度。 |
| `showPager` | ui_list 请求分页按钮；只有超过一页才显示，不保证空表也显示禁用箭头。 |

使用标题模板时，先读取其 `pageHeight` 和实际控件范围，再配置 `titleHeight`。运行器分别固定标题宿主为
`titleHeight`、标题子页为自己的页面尺寸；标题模板高48而宿主仍取默认26，会裁掉模板下部，文件检查通过
也不代表文字完整。通常将 `titleHeight` 与标题模板页高对齐，并检查标签的 `y + height`、字体单位和可读范围；
不要只减字号、叠加另一个标题标签，或声称容器会自动缩放。更高标题会减少正文空间，要同时检查受影响的首行和分页区域。

正确（row_card 页面另行生成）：

```json
{
  "templateUiCode": "row_card",
  "backgroundColor": "#00000000",
  "rows": [{"id":"pump_a","title":"一号泵"},{"id":"pump_b","title":"二号泵"}],
  "pageSize": 4,
  "minRowHeight": 56,
  "showPager": true
}
```

rows 传给模板实例，同时 `createRowPage()` 会对每个行字段按**精确控件 ID**查找模板控件，并将该字段值设置到控件的运行属性 `value`。例如模板真实 `widgetId:"title"` 的普通 label 可随 `rows.title` 更新显示；名称相似但 ID 不相同不会匹配。未知行字段仍作为页面/行数据，不会自动创建控件。是否显示及格式取决于目标控件如何消费 value，绑定刷新也可能覆盖它；不要把该映射当作任意 props/文本插值或 PLC 写入。需要额外计算时再用本产品的行数据/页面参数接口，不必为已有的 ID→value 路径重复编写 Lua。

模板初始化和关闭脚本用 `ui:getLocal("rowIndex")` 读取当前实例在整份列表中的零基行号，返回字符串。标题模板实例的值为 `"-1"`。`ui:getDialogVar` 读取窗口参数。用 `local row = CSelectHelp()` 建表，再调用 `ui:getLocalHelp("row", row)`。检查 `row:rows() == 1` 后从第 0 行读取实际字段，例如 `row:valueString(0, "row_id", true)`。当前可见的任意一行拒绝关闭时，列表保留原页码和行实例。用实际 `listPage.pageNumber` 和 `rowIndices` 核对是否换页。

整表恢复/替换优先一次构造CSelectHelp再 `setHelp`，不要先逐行删除再逐行追加，造成多次模板重建。CSelectHelp是行列表，不是CIntent式字典；没有 `help:set("field",value)` 这一公开方法。字段与行按真实签名建立：

```lua
local data = CSelectHelp()
data:addFieldMult("row_id,title,state")
data:addStringLine3("r1", "Pump A", "Run")
data:addStringLine3("r2", "Pump B", "Stop")
local ok = list:setHelp(data) -- list为前文已取得的真实ui_list/list_view包装
if not ok then
    ui:set("actual_status", "列表替换失败")
    return
end
ui:set("actual_status", tostring(list:size()))
```

清空时仍建立相同字段、不给数据行，再调用一次setHelp；检查真实返回值和size，不硬写“恢复了5条”。size/get访问完整数据集，不代表当前页可见多少行；翻页要另看原生箭头状态与实际模板文字，不能用脚本计数或伪造currentPage属性替代。

错误：模板页高 120 却设置 minRowHeight=40，就承诺行会变成40高。运行时取较大值，模板实际尺寸仍决定占用。另一个错误：只设置 pageSize=10 不给 rows，以为自动出现10条真实设备。

## list_view：卡片网格不是自动缩放模板

`list_view` 也使用 templateUiCode 和 rows；`layoutMode:"fixed"` 时 columnCount 限制为 1..32；其它路径按可用宽度/itemWidth 计算列数，至少1列。`itemWidth` 是目标卡片宽度，`itemHeight` 是最小内容高度；模板更高时行仍取模板高度。模板自身几何并非随列数自动重排。

配对运行器的共享列表实现也会读取已存在的 `titleTemplateUiCode`。它不属于 `list_view` 默认/schema或当前属性页字段，不作为新建默认；直接文件编辑遇到此字段时保留并作为页面代码引用校验，目标页改名时同步更新。不要将运行端的兼容读取等同于当前设计器属性页可配置。

```json
{
  "templateUiCode": "device_card",
  "backgroundColor": "#00000000",
  "layoutMode": "fixed",
  "columnCount": 3,
  "itemWidth": 180,
  "itemHeight": 96,
  "pageSize": 6,
  "rows": [{"id":"dev_a"},{"id":"dev_b"},{"id":"dev_c"}]
}
```

正确：给约 540 以上可用正文宽度并按 180 宽设计模板后做实际布局验证。错误：父容器 300 宽还坚持固定3列180宽，期待自动变成3个100宽模板。需要改列策略或模板尺寸。

当前 list_view 在数据多于一页时有分页显示分支，不能笼统承诺其 showPager=false 与 ui_list 完全相同：代码使用 `(m_isListView || showPager) && pageCount > 1`。

## 溯源与验收

可直接参考技能内 [静态树与模板列表工程](../../assets/examples/tree-list-static/README.md)：完整相对路径源码、小模板及实际静态运行端图均随包，四行标题/状态值已按精确控件ID映射显示。不要把该静态用例扩展成所有交互、Lua或PLC组合已通过。

- designer `src/workspace/ControlPropertiesDialog.cpp`：`collectTabValueEntries`、tab/ui_list/list_view 的 `applyToItem` 分支。
- runtime `src/widget_factory/controls/container_controls.cpp`：`tabEntriesFromVariant`、`usesSingleHostedPage`、`createHostedSubPage`、单活动页切换、`createRowPage`、`visibleColumnCount`、列表行布局。
- runtime `src/runtime/runtime_lua_util.cpp::CUILuaUtil::set/get`：QTabWidget 的真实页面 ID 选择、currentTabId 回显与未匹配分支。

以上未验证每种模板的 Lua 参数读取/关闭拦截/嵌套动作组合；生命周期脚本和页面参数应继续阅读对应专题。完整模板例子需连同目标 .tui/.lua，而不能只提交这里的容器 props。
