# grid：列、行、编辑与绑定展示

## 原生配方记录表（不是静态行）

非空 `props.gridRecipeId` 使普通grid直接读取配方服务的真实记录；不是`dataSourceMode`。
浏览所有记录须明确 `gridRecipeSelectedOnly:false`，普通grid该字段缺省为true（仅当前记录）。
在设计器会话中，先用 `hmi_project_data_query` 的 `recipes` 查询取得实际 `recipeId`，再用普通 `grid` 的原生字段提交并读回。`gridRecipeId` 和 `gridRecipeSelectedOnly` 是可选属性，分别使用字符串和布尔值。传空字符串清除配方数据源。
通常用 `gridBindingMode:"singleRow"` 表示一条记录一行；`singleColumn/table`是参数描述-值布局，
不是另一种数据源。静态`value/rows`不能覆盖运行配方记录。

列由服务生成`recordName`和该配方所有参数；`columns`只按相同field覆盖其标题、宽度等，
不会增加业务自造列。记录增删/保存产生目标配方valueChanged后原生表自动重新读取；
不要写死两个预置名字，也不要通过普通grid的行操作或setValue伪装配方CRUD。

每行有真实`recordName`及内部`__recipeRecordIndex/__recipeRecordName`元数据。
recordName是配方内查找键，Selection和index是当前运行顺序，不是跨排序/刷新稳定ID。
普通grid选中行只改变候选行，**不自动写`RECIPE.<id>.sys.Selection`**；需要自建编辑页时，
先以稳定记录身份匹配实际运行顺序并确认Selection，再读写current镜像及显式保存。
普通单元格可编辑、当前行变了、表上出现新文字，都不是配方库已保存的证据。

多参数配方的小型选择表应只显示记录名和少数关键参数，按同field的`visible:false`隐藏其它列，
不要删除底层参数/记录，也不要把八列表头压进几百像素后宣称可读。完整参数可在相邻编辑区展示。
原生服务刷新与sys.Selection是两层：当前配对运行器对无外部绑定、非多选的singleRow记录表
按recordName恢复候选行，删除候选后保持空选，不自动选相邻记录；该受影响路径已做真实操作验证。
这不意味着表格自动切换配方，也不推广到其它绑定/多选布局。页面进入时先读合法真实Selection，
不要无条件写0，让返回页面悄悄改成第一条记录。

`recipe_view`是另一种带原生Modify/Switch按钮的包装控件：主字段`recipeId`，设计器也写同值
`gridRecipeId`；多记录候选浏览用`gridRecipeSelectedOnly:false`。它没有Add/Delete按钮。
Modify打开原生编辑对话框并在确认后保存项目库；Switch打开管理流程确认切换，**不是**单击
候选行就生效，也不保存字段或跨重启的is_selected。未发布模态交互工具时，不能把普通grid手势
推广为该流程已自动验收。新增/删除可使用准确的原生管理流程或[配方命令](../logic/recipes.md)，
不编造showAddButton等字段。源码依据：runtime `grid_control.cpp` 的recipeGridRows/currentRows/
canMutateStaticRows与`recipe_view_control.cpp`，设计器ControlPropertiesDialog的配方属性保存。

## 数据与列是两个层次

`columns` 是列定义数组；`value` 是行对象数组。列的 `field` 才是行对象取值键，`name` 是显示标题，可翻译。`name:"温度"` 不会自动读取行的 `temperature`。保持 field 稳定，即使重排、隐藏或翻译列名也不改它。

| `columns[]` 字段 | 含义 |
|---|---|
| `field/name` | 数据键 / 可读列名。 |
| `width` | 列逻辑宽度，运行时至少 1；不是占整个表百分比。 |
| `align` | 单元格水平对齐 `left/center/right`，与数据类型独立。 |
| `visible` | 是否显示列；隐藏不等于删除其数据。 |
| `editable` | 列是否允许编辑，与全表 editMode、专用代理及绑定模式共同决定能否修改。 |
| `type` | 编辑器类型；例如 text 和 select。应从当前列类型目录/面板选择，不可把 PLC `INT16` 当任意表格编辑器枚举。 |
| `options` | select 的候选项数组，项以 id/name 对应值和显示名；项的 defaultValue 是面板保存的字符串字段，不等于整列 defaultValue，也不能擅自改成布尔默认选中标记。 |
| `defaultValue` | 列缺省值，与 options 内部的默认项字段不是同一层。 |

`fill` 能被列模型保存，但不能仅从名字推出“按比例填充剩余宽度”；当前主表重建明确逐列设置 width，`autoSize:false` 时关闭最后列强制拉伸。生成布局优先指定宽度并看渲染结果。

可复制的静态只读表（复制 authoritative/grid 的其余默认属性）：

```json
{
  "columns": [
    {"field":"device","name":"设备","width":160,"align":"left","visible":true,"editable":false,"type":"text"},
    {"field":"temperature","name":"温度 °C","width":100,"align":"right","visible":true,"editable":false,"type":"text"}
  ],
  "value": [{"device":"Pump A","temperature":36.5},{"device":"Pump B","temperature":41.2}],
  "editMode": "NoEditTriggers",
  "autoSize": false,
  "headerVisible": true,
  "headerHeight": 30,
  "rowHeight": 28
}
```

错误：columns.field 为 `temperature`，行数据却写 `{"温度 °C":36.5}`，结果标题正常而数据为空。不要用列名自动修正行数据，否则翻译时会破坏关联。

固定初始行应保存到原生 `props.value`，不是只在 Lua 顶层用 `setHelp` 生成。
设计器静态导图不执行 Lua；只用脚本填行会出现运行时有数据、设计时却是 `No Data` 的差异。
将同一固定初值移入 `value` 时，移除仅为它重复填行的初始化，保留后续真实交互和动态数据脚本；
不能把采集数据或运行时查询结果固化成样本。分别核对静态 PNG、运行初值及修改后的实际 getter/行数据。

列的 `type:"text"` 描述显示/编辑器，不要求把整行 JSON 转成字符串。隐藏列的数字、布尔及未显示的
`meta` 对象/数组仍保持原类型，例如 `{"secret":1.5,"meta":{"tags":["A",2]}}`，不能改成
`"secret":"1.5"` 或 `"tags":["A","2"]`。单元格 getter 返回字符串也不构成重建整行数据的依据；
修改可见字段时保留隐藏值、未知字段和其它行，不用显示快照覆盖完整行对象。

### 原生行回填

用 `grid.copyRowToControls` 把同页表格的数据回填到编辑框或选择控件。`fields[].field` 使用实际列定义的字段键，`type` 与该列类型一致，`targetControlId` 为目标控件实际 CID。`rowMode:"selected"` 使用当前选中数据行。`rowMode:"number"` 的 `rowNumber` 从 1 开始，原生仿真 `operate/cell` 的 `row` 从 0 开始。

选择控件按选项 ID 匹配。一个映射的 ID 不存在时，返回错误并保留同一步中其余目标的原值。验收时分别读回文本、选项 ID 和错误分支状态。编辑框可用已知测试文本的 UTF-8 哈希核对，含生僻字的内容也需完整保留。

## 表级呈现和选择

`headerHeight` 是表头**高度**，与每列 width 无关；`rowHeight` 是行高。静态预览与配对运行时有不同的有效最小尺寸，不能把一个渲染器的 clamp 推广到另一个。`headerVisible` 配合 `disableColumnHeader` 控制列头；`showRowNumber` 若遇到 `disableRowHeader:true` 仍然不显示行头。

### 静态看板的数据行与可见行

用户要在看板中同时展示 N 行时，先核算 `可用表体高度 ≥ N × 行高`；
控件高度还要容纳可见表头、边框，以及启用的状态区/滚动条。
例如高度90、表头30、行高28的表不能同时完整显示三行：仅表头和行就需要114。
`value` 数组有三项、离线检查通过，都不能证明第三行在图上可见。

上面的预检不能代替设计器静态预览的实际像素核算。设计器 `src/editor/WidgetRendererRegistry.cpp::paintGridLike`
使用 QPainter 绘制表格，不是运行时的 QTableWidget：静态预览有效表头高度至少 22 px、行高至少 20 px；
显示表头时 `rowsTop` 是表头矩形底边（表头矩形从控件顶边下移 1 px），`rowsBottom` 是控件底边
减去状态区高度和 2 px。静态预览可绘制槽数为 `max(1, int((rowsBottom - rowsTop) / rowHeight))`，
小数部分不计入槽数；该绘制器不画滚动条，列宽也不增加垂直槽数。例如控件高 90 px、表头 22 px、
状态区关闭时，表体为 65 px：行高 22 px 只能计算出 2 槽；行高 20 px 名义上可计算出 3 槽，
但仍须检查 PNG 中每行文字是否完整、可读。不要把这个静态绘制公式当作运行时布局或滚动验证。

### 配对运行时 QTableWidget：viewport、滚动条与偏好

`tn_ai_app/src/widget_factory/controls/grid_control.cpp::CTNGridCtrl::reload` 最终创建真实
`QTableWidget`；它的行槽取决于 table 的 viewport，而不是外层 widget 的全部高度。此路径最终的
`applyStylePreference` 将有效 `headerHeight` 与 `rowHeight` 各下限夹到 18 px；reload 前段的
`qMax(1, ...)` 不是最终可见尺寸。独立的 `CTNGridCtrl::setDefaultSectionSize` setter 使用 20 px
下限，不要把这个 setter clamp 当成 reload 的唯一 contract。

`hideScrollBars` 是可选布尔字段，缺省为 false：两种表格视图均使用 `AsNeeded` 滚动条；为 true
时均切到 `AlwaysOff`。它只隐藏滚动条，不会收窄列、不改变行数，也不会让超出 viewport 的内容可达；
只有全部目标行本来就能放进 viewport 时才可考虑使用，并须在真实 runtime PNG 中确认未裁切。
设计器 `paintGridLike` 是自绘 QPainter，不显示滚动条，所以这个字段不会改变设计器静态预览。

运行时 grid 还会在控件初始化时加载按用户/工程/页面/widget 区分的
`runtime_user_grid_preferences`：列偏好能覆盖宽度、顺序及显示状态，样式偏好能覆盖行高和表头高，
且它们在 `.tui` 属性后应用。该偏好存于运行时应用目录下的 `ini/user_info.db`；验证时应在隔离的
runtime 应用副本/偏好库中运行，避免现有用户偏好掩盖源属性，也避免写入用户配置。

viewport 可用高度由边框、可见表头、状态区和当前可见的横向滚动条共同决定；可用宽度还会被边框和
纵向滚动条缩减，两个 `280 px` 列即使合计等于外层 `560 px` 也可能触发横向条。举例：外层高90、
状态区关闭、表头22、行高20时，两条滚动条关闭后的垂直预算约为 `90 - 2 - 22 = 66 px`，三行共
60 px；若横向条出现，它会减少垂直 viewport，随后纵向条又会压缩列 viewport。滚动条尺寸受 Qt
style 影响，因此该预算只用于定位原因，最终仍需真实运行时截图逐行检查各列，不能只按纸面槽数判通过。

源码差异安全、保存成功、`hmi.py check` 通过或设计器预览成功，分别只证明各自检查层，不代表用户
要求的可见行目标或 runtime 目标达成。若 PNG 仍缺末行或右对齐文本被滚动条遮挡，应分别报告
源范围、静态预览与运行时截图；没有来源证据时，不要将未完成归因于 Qt 最小尺寸或滚动条，也不要
据此改动受约束的几何、列宽或数据。

用户固定了几何或列宽时，先调整未固定的表头/行高和字体；不能删除行、修改
样本值、覆盖其它控件或偷偷扩大表格。Qt字体和最小行高可能限制实际结果，
所以这只是布局预检，不是渲染保证。最终图片须逐行核对首行、末行与各列内容；
末行裁切或不可读就继续修复，约束无法兼顾时说明冲突。

大数据表或用户明确需要滚动视口时，不要求全部行一次可见；需分别验证数据完整、
滚动入口和末行可达。不得把 JSON 行数或未实际操作的滚动能力当成已验证。

`autoSize:true` 使用内容自适应列宽，长文本可能挤占布局；固定看板优先 false 加合理的每列 width。`gridLines` 开关网格线，`emptyText` 是没有行时的提示，`showStatusBar` 开关状态区，不是给表插入汇总行。

`selectionMode` 支持 NoSelection/SingleSelection/ContiguousSelection/ExtendedSelection/MultiSelection；`allowMultiSelect:true` 优先将模式设为 MultiSelection，即使 selectionMode 写 SingleSelection。`selectionBehavior` 的 SelectItems/SelectColumns 分别选单元格/列，其它值采用整行 SelectRows。

`selectionBehavior` 是可选运行字段，不在精确默认快照中；其类型、枚举及回退值另见
`catalogs/controls/controls/grid.schema.json` 的 optionalPropertyDefs。查询返回的 `fields` 只表示默认快照，
不是允许写入属性的白名单；`runtimeContracts` 返回匹配的可选契约，两者不要混为一层。

当前源码合同还列出以下可选静态布局字段；它们不是新增控件的默认值，也不能据源码目录推定所用正式运行器已经支持或验收。只有本轮目标版本支持且需求涉及这些布局时才新增；已有工程中的字段保持原样。

| 字段 | 保存与检查边界 |
|---|---|
| `rowHeights` | 数据行像素高度整数数组，每项1..10000；项数不能超过实际数据行数，未指定行沿用`rowHeight`。 |
| `spans` | `{row,col,rowSpan,colSpan}`，0基数据逻辑坐标（含隐藏列），跨度至少1；最多4096项，须界内且互不重叠。 |
| `cellStyles` | 0基实际数据单元格坐标及文字/底纹样式，最多100000项；图案按当前schema枚举。原生解析也接受空图案，新写无底纹时省略或用`none`，不据schema缺少空串删除旧值。 |
| `wordWrap` | 布尔，缺省保留已有Qt换行行为，不用字符串`"false"`。 |
| `borderWidth` | 外框像素整数0..32，运行回退1；目前没有据此确认grid属性页提供编辑入口。 |

这些额外上下文限制来自`GridStaticLayout::parse/apply`和grid运行器，不能只验证单条JSON的类型/最小值就判整个表格布局合法。

`allowSwapColumnPosition` 允许用户移动列；`headerSortable` 允许表头排序交互；脚本应仍以数据字段和稳定业务 ID 处理数据，不把当前可见列位置或排序后行号当设备身份。

普通无绑定静态表的排序修复已在隔离运行器用真实表头点击确认：升降序会改变实例当前行顺序，
选中记录按身份保持，行号读写使用排序后的显示位置。它不写工程文件或 PLC。旧运行器曾只切换
箭头而不排序，不能仅看箭头判通过；该修复尚不能代表已发布的安装版。配方、绑定和虚拟表，
以及专用代理/数值比较/全部隐藏字段组合，仍须分别验证，不能由普通文本列结果外推。

隐藏列仍占用原生表格的逻辑列号；可见第2列不一定是逻辑列1。字段读写优先真实 `field`，
不要为绕过旧运行器错位而删隐藏列、改业务键或改用压缩后的可见列号。中间隐藏数字列、嵌套
未知元数据、排序后真实编辑与字段更新已在隔离修复运行器验证；同时修正了临时文字编辑器提交时
被误当成常驻编辑器、把完整行中的编辑值读成空串的问题。此处仍不是正式安装版已替换的声明。

普通静态表的顶层 `readOnly:true` 禁止用户编辑，但仍可选择和按允许的表头排序；它不意味着
工程写回或 PLC 访问已获授权。`headerSortable` 未保存时，当前原生回退为 true，不能按 false
解释。`rows` 配置的空白显示行与 `value` 数据行不同；空 `value` 或未配置 `columns` 的占位表
不得凭表头点击生成假行对象。已核对整表只读编辑被拒、缺省排序和占位显示/公开值不变；无列
占位内部未公开的完整元数据仍未据此认证。

## 为什么“editable:true”仍然不能编辑

普通文字单元格需要列 ItemIsEditable 和全表编辑触发同时成立。`editMode` 支持 CurrentChanged/DoubleClicked/SelectedClicked/EditKeyPressed/AnyKeyPressed/AllEditTriggers，默认 NoEditTriggers。运行时也接受 Qt 数值位掩码，但离线生成优先显式文本枚举。

正确：仅允许双击修改备注列，设备 ID 保持不可改。

```json
{
  "editMode": "DoubleClicked",
  "columns": [
    {"field":"device","name":"设备","width":160,"editable":false,"type":"text"},
    {"field":"remark","name":"备注","width":240,"editable":true,"type":"text"}
  ],
  "value": [{"device":"Pump A","remark":"待复查"}]
}
```

错误：仍保持 NoEditTriggers，只给普通文本列 editable=true 就承诺双击可编辑。反方向也错误：只用 NoEditTriggers 就宣称所有内嵌 checkbox/select/button 代理不能互动；专用代理还按列 editable 单独控制 enabled。只读场景同时关闭列编辑、编辑菜单和不必要动作，不能只看一个字段。

`allowEditMenu` 只是右键编辑菜单的开关，不自动定义 PLC 写回或数据库持久化。编辑完表内值也不等于已经保存工程/设备参数。

### 持久下拉编辑器与ID映射

`setColComboDelegate(column, help, idField, nameField, editable, arg5, arg6)`接收完整候选
`CSelectHelp`；`column`是0基逻辑列，`idField/nameField`是容器字段名，例如`id/name`，
不是`RUN/运行`等某行样本。显示名称与保存ID分开，同名不同ID不能合并。
精确API查询提供已复核示例，覆盖旧通用示例中误传样本值的问题。

这是单元格内持久`QComboBox`，不是双击才创建的普通文字编辑器；`editable:false`
禁止自由输入，但仍可选择预置项，列`enabled`才控制其是否能交互。两个尾部整数目前
没有底层效果，不从包装器参数名推断输入搜索或高度功能。

发布声明为void/nil，但当前生成Lua stub还回显两个字段名字串。不要把返回值当成功标志；
需同时核对下拉当前文字/ID、`grid:getValue(row,field)`及Grid的`value`行数据。
Getter也可能读实时编辑器，单独getter成功不等于backing已同步。自由输入、同名异ID
及Escape分别按实际事件/运行器核验，不用程序setter制造选择，或套用临时文本编辑器的回滚结论。

旧运行器曾出现getter/画面已变、`value`底层仍旧的两种情况：自由输入后按Enter，和同名不同ID切换。
隔离Windows运行器已修正并实测这两条同步链及弹窗取消，保留原始失败；修复不是工程脚本绕过。
自由文字不应继续映射上一个选项的ID；选择同名项也必须按实际ID同步。此处的`value`是运行实例行数据，
不等于已保存源工程、配方记录或写入PLC。正式安装版、绑定/配方模式和其它代理仍须独立验收。

普通静态表允许候选保留同ID、不同显示名的别名；选择别名后实际ID和行值仍相同，
不应仅因首次发布动态`value`而额外派发数据`cellChanged`。初始化前后的取值基线要一致，
不能用候选索引或显示文字代替保存ID。此处不推出配方、绑定或虚拟表的事件行为；
它们的实时行源与静态初值不同，仍须独立核验。

同一隔离案例改为`editable:false`后仍可真实选择，V2 `cellChanged → script.execute`的三次选择
计数为0→1→2→3；安装代理和读取按钮不增加计数。这仅覆盖该用户操作链，不代表程序调用
`SetGridValue`时的同步事件、回调中`setHelp`重建或销毁宿主已安全。脚本不能假定
`cellChanged`只来自用户，也不能在其中无界递归写回；这些生命周期组合另行验收。

## 绑定表与静态表

启用 gridBindings 后，`gridBindingMode` 决定绑定展示：singleRow 将多个绑定铺成一行；singleColumn 纵向展示描述和值；table 使用其表格布局；custom 保留自定义列和 value 行，再按 gridBindingCells 定位更新。不要为了“转置静态 JSON”随意改此模式，它首先是绑定布局选择。

这些绑定结构包含独立的 ID、来源和地址信息，应按绑定专题完整构造。不要把 `rows:10` 当 10 个已采集点，也不要把 `value` 样本数组标为实时数据。

`bodyTextStyle/headerTextStyle` 分开设置表体与表头字体、前景、背景和对齐；当前 grid 的字体族函数也显式使用应用字体族，`family` 不构成保证，字号及单位仍有效。

Lua刷新后也要核对同一份列呈现。`setHelp(CSelectHelp)`会重建列，恢复名称/宽度后不代表对齐也恢复；固定3行等场景只更新已有值，按 [对象与表格](../logic/lua-objects-and-tables.md) 用setValue和getValue回读，避免重建。不要通过四舍五入原数据或改列名来掩盖格式问题。

必须换行集合时，清空和恢复都经过同一个列配置 helper：在每次 `setHelp` 后重设所需标题、宽度及
编辑状态。不能只在恢复按钮中重设，让空表短暂显示 field 名/默认列宽。清空后用真实行数确认零行，
原先 `rows` 不是零时还须区分占位行与数据；不要只改状态标签。

## 高级表格设置与批量粘贴

先读当前 grid 的 columns、value、advancedGrid 和绑定。查询安装版本的可写属性，确认发布了 advancedGrid 或 gridPaste 再使用。用 widget.setProperties 把同表的修改放在一次变更里。预演用 hmi_change_prepare，用户确认修改后按连接模式使用 hmi_change_apply，读回并核对，撤销走 hmi_change_undo。控件属性弹窗若有未提交的草稿，先说明读取的是已确认版本。发生版本冲突时重读，不重复追加。

advancedGrid 是完整的可选对象。保留不相关规则，字段优先取列的 gridKey，否则用 field。重名字段先给各列指定唯一 gridKey。示例假设字段 out、good 相邻，另有独立的计算列 rate。若不存在 rate，把原列和绑定原样保留并在 columns 末尾补一列。已存在则复用。

```json
{
  "advancedGrid": {
    "groups": [{"title":"生产指标","fields":["out","good"]}],
    "formulas": [{"field":"rate","expression":"=IF([@out]>0,[@good]/[@out],\"\")","format":"percent"}],
    "footer": true,
    "totals": [{"field":"out","kind":"SUM"},{"field":"rate","kind":"ratio","numerator":"good","denominator":"out"}]
  }
}
```

- 只合并表头时只更新 groups，保持原叶列名。跨表复制时按目标标识重映射组、格式、公式和统计，勿复制设备地址、配方、事件或数据绑定。
- 行公式支持四则运算、比较、IF、ROUND、SUM、AVERAGE、COUNT、MIN、MAX。尾行自定义公式用 kind 为 formula 和 expression，如 `=SUM([good])/SUM([out])`。整体合格率用 ratio，只计分子分母均有效且分母大于零的行。仅问原因时解释参与行数、排除原因和算式，不写入。例中 90/100 和 10/10 的整体为 100/110 即 90.91%，不能对两行百分比取平均。查询分页使用 scope 为 page。确认得到完整筛选结果才用 filtered。
- 静态区域粘贴示例 `{"gridPaste":{"startRow":2,"fields":["good","out"],"rows":[[45,50]],"append":false,"skipEmpty":false}}`。行号从零开始，按字段映射，空字段跳过。预演列明覆盖范围、原值和新值。追加用 append 为 true。禁止同时提交 value。准备时转换为单次 value 更新，gridPaste 不写入页面。遇到只读、绑定、类型冲突或部分合并格时先修正再整批提交。没有已授权的剪贴板内容时不能推测其值。

## 溯源

- designer `src/workspace/GridColumnDefinition.cpp`、`GridColumnEditorWidget.cpp`、`GridColumnOptionsDialog.cpp`：列模型及选项；`src/workspace/ControlPropertiesDialogGrid.inc`：grid boolean 属性面板。
- designer `src/workspace/ControlPropertiesDialog.cpp::applyToItem` 的 grid 分支。
- runtime `src/widget_factory/controls/grid_control.cpp`：`CTNGridCtrl::reload`、`projectGridStyle`、`applyStylePreference`、`loadGridPreference`、`selectionModeFromText`、`editTriggersFromText`、`fontFromTextStyleMap`、`CTNGridCtrl::boundColumns/boundRows`、表体重建及专用列代理创建。

此页核实普通 grid 主路径；虚拟大数据表、所有专用代理及导入旧列别名仍需对应字段证据，未宣称全部代理行为相同。
