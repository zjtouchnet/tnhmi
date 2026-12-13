# 真实操作与断言速查

用于DSH现有 `hmi_runtime_*` 工具；不是新增工具或任意控件驱动器。先确认本轮发布的schema、实际runId及状态，再按目标控件选择下列一行。程序版本缺少能力就记录未支持，不改成标签、直接Lua调用或属性赋值来造成功。

按需一次查询：`python <技能根>/scripts/authoring_context.py --tasks verify-runtime-interaction --controls tree edit --detail compact`，类型替换为本轮真实目标。该路由只返回相应操作/观察规则，不加载控件保存默认值；混合创建/修改任务另取所需属性。`props.value`等存储字段不能自动变成运行断言字段。

## 一次读取后提交受影响步骤

1. `hmi_project_context`确认当前工程；使用现有build/run工具并显式`interactive:true`。工程编译不是编译设计器程序；只改文档不运行。
2. `hmi_runtime_status`读取当前页/可见直接tab子页、真实widgetId、类型和值的JSON类型。目标不在观察中时先核对页面作用域，不从显示文字猜ID。
3. 从需求独立确定前置值、一次动作和后置预期。一个`hmi_runtime_verify`为1–8步，每步有实际action和expect；click/input/operate还必须有pageId/widgetId。步骤失败或不确定后停止，先读回执，再继续未派发部分。
4. 动作pageId是按钮所属页；跳转目标写`expect.pageId`。父页按钮切子页不能改写成从子页点击。pageToken只用刚观察的真实值，重建页面后旧token作废。

### 已绑定数值输入与原生软键盘

写绑定的普通数值 edit 可能使用原生整数或浮点键盘。基础 QLineEdit 可显示 readOnly=true。互动运行的状态若发布 `numericSoftKeyboard` 为 `integer` 或 `float`，用 `action:input`、`replace:true`、`commit:true` 和对应数字文本。以 `NumericSoftKeyboard` 路径、实际键盘按钮计数与独立的点位读回共同验证。可再输入超出范围的测试值，确认原值保持。

只有发布该入口的数值控件才使用此路径。保留原有控件、完整读写绑定和权限。设计器 Keyboard=None 仍可能由写绑定推导浮点键盘，以实际运行状态为准。

## 控件操作矩阵

| 类型/目标 | 实际操作与必填项 | 可用观察（仅以当前状态确有字段为准） | 常见错误 |
|---|---|---|---|
| button、专用功能按钮 | `action:click`，pageId/widgetId | 目标页、结果控件的text/value、enabled/visible、真实业务结果 | click成功不是保存成功；不用直接执行函数冒充点击 |
| combo_button组合按钮 | 互动验收中，已发布 canActivate 的组合按钮使用 `action:click`、pageId 和 widgetId | 支持原生动作链。等待实际读回值满足断言，动作含延时也按业务完成结果验收 | 只读组合按钮和非互动运行不可触发；渲染、图片状态和点击回执不能代替对业务结果的断言 |
| 调色按钮 color_button | `action:operate`、`operation:color-palette-select`、`color:"#2168AA"` 点击原生色块。自定义调色盘须有 `colorPickerAvailable:true`，用 `color-picker`、`color:"#1769A4"` 和 `decision:"confirm"` 或 `"cancel"` | 用 `value` 核对实际颜色，存在回调时观察实际反馈控件。取消保留原值和反馈。只读色样核对 `readOnly:true`、`canGesture:false` 和原值 | 色板选色要用实际候选；自定义对话框可输入新的 RGB。`picker.proposedColor` 是对话框内的候选，提交结果看 `value` |
| checkbox/radiobutton/原生开关 | 单击一次，核对前后状态 | 选中态优先断言布尔字段 `checked`。命令结果另查读回点、数值及质量 | 普通开关的 `value` 在操作前后可能分别是数字和字符串。延迟反馈使用只读 `check` 加 `waitMs`，不要再次点击 |
| edit普通输入 | `action:input`，text；普通输入按需 replace/commit。已发布 numericSoftKeyboard 的数值输入使用 replace:true 和 commit:true | readOnly、echoMode、textLength；非敏感输入可核对合成值的 textSha256。数值绑定通过独立读回控件检查实际点位值 | 原生软键盘按绑定的整数或浮点规则提交；动作回执只证明操作，范围限制和写入结果要读回断言 |
| 多行输入 mult_edit | 原生状态 `canInput:true` 时使用 `hmi_runtime_input`。替换多行文本时在各行之间使用 LF。追加新行用 `editOperation:"appendLine"` 和正文。清空用 `editOperation:"clear"`，省略 `text`。用 `commit:true` 结束焦点 | 用 `lineCount`、`textLength` 和 UTF-8 `textSha256` 核对实际内容。用业务控件的实际反馈验证 `valueChanged` 和 `focusOut` | 使用 `editOperation` 时省略 `replace`。这些字段也适用于批量 input 步骤 |
| 代码编辑器 `sci_edit` | 原生状态 `canInput:true` 时用 `hmi_runtime_input`，按保存的类型识别多行。只读区可观察，不接收输入 | 用 `lineCount`、`textLength` 和 UTF-8 `textSha256` 比对实际文档，程序恢复后再次观察同样字段 | 输入遵循原生缩进选项，编辑器内容不会执行。折行不改变逻辑行数 |
| 密码输入 | input，纯测试数据 | 实际echoMode、字符长度、真实PNG | 不读明文，不向text断言密码，不把演示反馈当认证 |
| 单选combobox | `action:operate,operation:choose,index`，0基实际项索引 | currentIndex及value（稳定项ID/实际原生值） | 不用click替代choose；不把显示文字当ID，不填selectedCellText |
| 可编辑单选 combobox | `canInput:true` 时使用 `hmi_runtime_input`，提交 `replace:true`、`commit:true` 和合成文字 | 用 `text`、`currentIndex`、`value`、`optionCount` 核对有无命中、实际 ID 及选项数量 | suggest 对未知文字恢复上次选项，custom 可提交自由文字。两种都不向选项表增加新行 |
| 单选listbox | operate/choose，0基index | currentRow及value | currentRow是可见行位置，不是持久记录身份；不填selectedCellText |
| 多选 listbox | `operate/choose` 配合实际 0 基行索引切换一项 | 用 `expect.widgets[].selectedIds` 核对完整业务 ID 集合。`selectedRows` 和 `checkedRows` 按显示顺序返回行号，`currentRow` 独立 | `selectedIds:[]` 验证清空。列表最多 128 行时返回完整行号。只读列表可观察实际值 |
| 模板列表 ui_list、list_view | operate/list-next-page 或 list-previous-page | listPage.pageNumber、listPage.rowIndices | 操作控件自带箭头。页码从 1 开始，当页行索引从 0 开始。 |
| breadcrumb 路径选择 | operate/choose，nodeId 为已启用的祖先项 ID | 实际 value、currentNodeId、visibleNodeIds | 读取 breadcrumbItems 确认可点项。点击祖先后检查后代从可见路径消失，页面仍为原页。 |
| toolbar 原生工具条 | operate/toolbar-choose，widgetId 为父工具条 CID，nodeId 为 `toolbar.items` 中已启用条目的 ID | 每次点击断言 `toolbar.selectedItemId` 与独立 Lua 反馈。用 `items` 核对访客可见项与实际图标 | 受限、重名或禁用条目不会派发点击。操作条目使用 ID，父控件中心和文字索引不作为操作目标 |
| 多选 combobox | `operate/choose` 和实际 0 基行索引，单次点击切换该项 | 用 `expect.widgets[].selectedIds` 核对实际选择增减和清空 | 多选框的行编辑器用于显示。选择操作走原生弹出列表 |
| tree选中 | operate/choose，稳定nodeId | currentNodeId | 不用数组下标代nodeId；不填currentIndex/currentRow/textLength/value，保存字段不等于运行观察 |
| tree展开/折叠 | operate/expand或collapse，nodeId | 原生状态、可见节点及必要PNG | 只操作真实可见/启用节点，不强设展开属性 |
| tree搜索 | schema明确支持时operate/tree-search，显式text；空串清空 | treeSearchText、visibleNodeIds、treeNodeCount | 无匹配是visibleNodeIds:[]；不是currentRow:0，过滤不应删节点 |
| tree勾选 | schema明确支持时operate/toggle-check，nodeId | checkedNodeIds；完整集合需未截断 | 文件夹可在checkedNodeIds中；Lua叶集合是另一结果，不能混用 |
| grid选择 | operate/cell，显式0基逻辑row/column | currentRow/currentColumn/selectedCellText，实际rowCount/columnCount | 不能只给期望行；排序后可见位置不等于记录身份 |
| grid普通文字编辑 | operate/edit-cell，row/column及非空text | 实际单元格内容、模型数据与保存结果 | 只覆盖已开放的普通文字委托；不推广到配方专用代理/任意系统窗口 |
| 报警列表 event_view | 使用 `event-view-select` 和实际 `recordId`。`event-view-acknowledge` 需要同一已选记录和明确的 `decision`。单行列表用 `event-view-next`、`event-view-previous` 点击自带箭头 | 核对 `eventView.selectedRecordId` 和显示记录。取消保留事件，确认后再核对活动标志及真实确认记录 | 运行时记录 ID 来自 `eventView.records`。确认某条记录前核对选择，相同文本或行号不能替代 ID |
| 事件中心 | 从事件视图用 `event-center-open` 打开，切换当前或历史标签，按实际分类筛选和选中记录 | 用 `eventCenter` 断言标签、分类、行和详情。历史标签的确认按钮禁用，也可读到恢复和确认状态 | 给 `hmi_runtime_view` 传同一事件视图的 `eventCenterWidgetId` 拍摄真实事件中心窗口 |
| slider | `operate/drag`，控件内归一化 `toX`/`toY` | 原生 `value`、只读状态及独立绑定回显 | 从真实滑块出发。可写滑块在松开后核对目标点，锁定滑块的拖动应保持值和回显。配置 `step` 后拖动值仍可落在相邻整数 |
| knob | operate/drag，fromX/fromY和toX/toY | 原生value及合理范围 | 起点决定拖动，不从slider假设旋钮坐标；不是目标绝对值赋值 |
| spliter 分隔条 | operate/drag，控件中心到父页内的归一化终点，必须同时提交 `toX` 和 `toY` | 分隔条和已绑定两侧控件的 `x/y/width/height` | 拖动只作用于已配置轴。检查另一轴及无关控件的位置与大小，保存的源布局保持原值 |
| 页面导航 | 点击真实导航按钮 | expect.pageId为实际目标；返回也点击真实入口 | 不强制切页代替导航；replace后旧页对象不能再作结果来源 |

分隔条的精确几何断言按运行端父页的逻辑像素计算。水平拖动的起点为 `x + floor((width - 1) / 2)`，终点为 `round(toX * (父页宽度 - 1))`，终点减起点得到有符号距离 `delta`。垂直拖动用 `y`、`height`、`toY` 和父页高度计算。

- 左右分隔按 `左窗格.width += delta`、`右窗格.x += delta`、`右窗格.width -= delta` 核对。例如分隔条 `x=400、width=12`，父页宽 `1920`，`toX=0.242314` 对应 `465`，起点为 `405`，右移 `60`。左右窗格原宽都是 `280`，拖动后分别为 `340` 和 `220`。
- 上下分隔按 `上窗格.height += delta`、`下窗格.y += delta`、`下窗格.height -= delta` 核对。例如向下拖 `45`，上下窗格原高度都是 `125`，拖动后分别为 `170` 和 `80`。下窗格原 `y=637`，拖动后为 `682`，远端下边沿仍为 `762`。在同一个 `expect.widgets` 里断言下窗格的 `y` 和 `height`，避免沿用原高度。

拖到边界时，按所有目标允许的尺寸区间计算共同实际位移。未另设最小尺寸时，控件在拖动轴上的尺寸至少为 1 逻辑像素。任何目标到达尺寸限制时，分隔条及配对控件一起停住，窗格的外边界保持。再反向拖回起点并对照原始尺寸，核对边缘没有累计偏移。

当前树不发布currentRow/currentColumn/currentIndex/rowCount/columnCount/selectedCellText。页面容器、仪表或其它控件没有统一value类型：按实际观察保留字符串/数字/数组类型，不把`"35"`强行断言为35。字段未出现不能当false/0/空集合。

`visible:true`表示控件自身可见状态，不证明它未被同页另一控件遮挡；完整text也不证明像素中未裁切。新增入口先比较本轮矩形与已有操作控件，再看实际页面，不能只凭定向点击/可见断言验收布局。

绑定验收还要排除默认文本巧合：源值和控件初始文字相同时，显示相同值不足以证明消费了绑定。只在已授权的测试源内选不同值，并保持控件默认值及其它实现不变；实际读回须跟随源值，不能把预期再写进标签来过关。

## 请求结构例子

以下只展示一个单选下拉的操作结构。必须先确认当前页为home，mode确为普通单选combobox，第2个真实选项的ID为auto；已有成功操作不为了套例子重发。

```json
{
  "runId":"由本次运行返回的真实ID",
  "steps":[{
    "action":"operate","pageId":"home","widgetId":"mode",
    "operation":"choose","index":1,
    "expect":{"widgets":[{"widgetId":"mode","currentIndex":1,"value":"auto"}]}
  }]
}
```

若value实际发布为其它类型或选项使用其它ID，先按真实配置确定业务预期；不要从失败观察抄答案，也不带其它控件字段。请求里的expect描述操作后状态，不补足缺失的动作目标。

## 三维仿真布局

- 项目控件的 `scene3d.runtimeEditMode` 为 `layout` 时，在隔离交互仿真使用 `hmi_runtime_operate`。传入原生控件 ID 及 `operation:"scene3d-layout"`，依次使用 `layoutAction:"open"`、`"add"`、`"save"`。新增时提供设备编号 `deviceNumber` 和原模型目录中的 `modelReference`。
- 编辑已有设备时，可用 `scene3d-click-instance` 点选实际可见的设备标签。用 `scene3d.layoutSelection` 核对选中的 `instanceId`、模型和位置。`layoutAction:"move"` 对该实例提交绝对 `placement:{x,z,yaw}`，其中 `yaw` 是 Y 轴旋转角度。`"replace"` 对同一实例传入真实目录 `modelReference`。`"undo"` 和 `"redo"` 通过布局历史回退或恢复一步，每步读回位置与模型。
- 通过 `hmi_runtime_status` 核对 `scene3d.layoutEditing`、`layoutDirty`、`frameReady`、`loadedInstanceCount`。保存后正常退出，检查检查点可用，再用 `stateMode:"resume"` 核对新增模型。用 `stateMode:"fresh"` 启动时核对工程原有模型数量。布局保存在仿真数据中，工程 `.tui` 与 GLB 保留原内容。

## 前后证据与失败处理

- 输入、选择、计数、联锁都从需求规定前置状态；对照动作beforeSnapshot及之后真实状态。启动0、动作前6、动作后7不能归因为本次点击执行7遍。
- 保存/导出/设备写入按真实数据或文件核对；文字“成功”只证明显示变化。非幂等动作不自动重试，不重复导出来补一个断言。
- `ok:true`只说明工具返回，验收还要核对verification.outcome、每步outcome、pageError/runtimeException。预期异常必须为本轮明确的负例，不能接受新错误来放行。
- 参数预检明确“No step was executed”时才修正请求继续；已派发、超时或后置检查失败时先读当前状态和原回执。纯check失败不等于前面的点击没发生。
- 运行范围、可见性、版本或原生操作缺失时记录实际原因，不扩大scope、修改控制文件、增加权限或更换控件规避。正式包与QA候选按实际SHA区分。
- 控件内原生press/release的业务可配置，但本轮工具只有click/上述gesture时，不把一次click记为按住、移出、丢焦和释放全流程验收。

详细界限与运行收据见[DSH运行说明](../project/dsh-runtime.md)。本表依据DSH插件`runtimeExpectationSchema/runtimeStepSchema`、`validateGesture/rejectSelectionExpectation`与配对运行器原生观察；类型表不是所有平台/实例都支持的证明。
