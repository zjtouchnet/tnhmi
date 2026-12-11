# 表格、列表、树、图表和业务视图

## 表格 grid

表格的 `props.columns` 是列对象数组，`props.value` 通常是行对象数组。列 field 对应每行中的业务键。最小静态数据片段：

```json
{
  "columns": [
    {"field": "device", "name": "设备", "width": 180, "align": "left", "visible": true, "editable": false, "type": "text", "options": [], "defaultValue": "", "fill": false},
    {"field": "pressure", "name": "压力 MPa", "width": 120, "align": "right", "visible": true, "editable": false, "type": "text", "options": [], "defaultValue": "", "fill": false}
  ],
  "value": [{"device": "一号泵", "pressure": "0.62"}],
  "headerVisible": true,
  "rowHeight": 28,
  "headerHeight": 30,
  "editMode": "NoEditTriggers"
}
```

选择列 `type: "select"` 的 options 是 `{id,name,defaultValue}` 对象数组；存储值与显示名称分别处理。列 `editable` 与全表 `editMode` 必须共同满足才有预期编辑行为。显示可编辑也不代表编辑会写设备或数据库，必须配置对应动作/绑定。

动态表格要区分 `gridBindingMode`、`gridBindings`、`gridBindingCells` 与静态行。默认 singleRow，不把所有列都绑定成一个未经定义的字符串。单行、多地址单元格和业务列表应根据绑定文档选择；保持行列索引约定，设计器表格内部的行号列不属于业务 columns。

样式常用 `bodyTextStyle/headerTextStyle`，不是仅改根 textStyle。相关功能包括 headerSortable、allowMultiSelect、showRowNumber、autoSize、allowSwapColumnPosition、contextMenu、allowRightExport，按需要启用。不会因为加一个导出菜单项自动得到完整文件操作逻辑。

## 模板列表 ui_list / list_view

`ui_list` 的 `templateUiCode` 指向单行模板页，`titleTemplateUiCode` 可指向标题模板页。常用 rows、pageSize、minRowHeight、titleHeight、showPager。`list_view` 的模板页用于卡片/项目，增加 layoutMode、columnCount、itemWidth、itemHeight 等。

模板必须是独立 `.tui` 页面；先创建模板，再创建宿主，再填 rows。不能把 HTML 字符串或 widgets 数组塞进 templateUiCode。模板引用应无循环，宿主页与模板页一起进行重载及渲染验证。运行器为每个行实例创建页面上下文，不能假设所有行共用同一个 widget 实例。

每条 `rows` 记录是一个对象。直接显示的字段键用模板页保存后的真实 CID。运行端把对应值写入该控件的 `value`。额外业务字段仍保留在每行的 Lua 上下文中。若模板中已读回两个标签 CID 为 `la1` 和 `la2`，可提交 `"rows":[{"la1":"一号泵","la2":"运行"},{"la1":"二号泵","la2":"待机"}]`。先确认两个模板控件支持该值，再保存宿主数据并读回。卡片列数由 `layoutMode:"fixed"` 和 `columnCount` 配置，`pageSize` 是每页项目数。

Lua 更新时可分别绑定 `CLuaUIListUtil` 和 `CLuaListViewUtil` 的 `setWnd`，用 `CSelectHelp` 的列名放入相同的模板 CID，调用 `setHelp` 后检查返回值、实际行数和窗口内容。验证分页时查看第二页的实际记录。设计器预览只画一份模板样例。

## 树、组合框与导航

tree 的配置节点使用稳定 `id`，显示字段为 `name`；直接写 `props.nodes` 时，父子关系由递归
`children` 数组表达。运行端 `appendTreeNodes` 不会把平铺节点的 `parentId` 自动组树；不要将
旧Lua/表格式数据的平铺关系原样当成嵌套配置。需要转换时保留原ID和未知字段，只构造相应children，
不改显示名当主键。`isforder` 保留协议拼写，`img`按实际图库字段保留。例：

```json
{"nodes":[{"id":"water","name":"供水系统","isforder":true,"children":[
  {"id":"pump_a","name":"一号泵"},{"id":"pump_b","name":"二号泵"}
]}]}
```

运行生成的 `row` 是当前行索引，不作为持久主键。选择一个扁平节点只证明选择可用，不能当成
父节点折叠/展开或子节点可达的验收。上面的层级读取由配对运行端源码确认，实际工程仍须看图并
操作父节点；不要把静态预览缩进或所有节点同时显示当作运行层级已通过。

combobox/listbox 的业务选项和当前选中值也按 ID 处理。breadcrumb、toolbar、dock 有自己项目数组；保留项目 ID、name、目标及图片信息，查具体目录资料。

tab 可以承载真实页面；页面项目是对象，包含 `id/name/image/visible/params`，id 指向真实页面代码，params 是页面参数数组。参照具体 tab 资料确认外层属性，不把 tabs 字符串标题数组与实际页面引用数组混用。`singleActivePage: true` 表示切换时释放上一子页及其 Lua VM；若业务需要保留状态，应明确选用合适策略。

## 图表与仪表

默认配置中保留旧 `props.chart` 的 preset、series、legendVisible、axisVisible、gridVisible。当前运行图表系列标题读取原样带点键 `props["chart.series"]`，可见标题为 `props["chart.title"]`，启用图例使用 `legend.enabled`；新生成优先按 authoritative 目录的 BCG 默认属性和这些当前字段设置，不仅修改旧嵌套 chart.series。仅给系列名称是外观定义，不能证明存在实时数据。曲线数据、值字段、X轴/分类字段、设备采样与 history 来源须按具体 chart 类型和绑定配置补全。

BCG 命令型图表和仪表使用各自 widgetType 与结构；从包内真实目录选型。不要把普通 chart 的配置原样交给所有命令类型。运行器图表建立会读取系列定义、行中的值字段及 chartBindings；字段名称必须对应数据。

仪表的 minimum/maximum/value、刻度、单位、报警色属于画面显示层；真正的项目报警/history 功能另行配置。量程用工艺值，不从控件宽度或 Modbus 寄存器类型推断。

## 业务视图

| 类型 | 需要关联的数据/配置 |
|---|---|
| `recipe_view` | recipeId、配方定义/参数/记录及 PLC 映射；默认 singleRow，recipeButtonPosition 可为 bottom |
| `event_view` | 工程事件定义和运行记录；控制确认、是否显示对象和最大行数 |
| `state_timeline` / `event_timeline` | 对应状态/事件源、时间范围、显示规则 |
| `mileston` | 里程碑数据和时间/节点定义，保留类型拼写 |
| `gant` | 任务 value 数组和 links，任务 id/task/start/end/progress/color/parent_id/type |

不能用几条静态示例行声称已接入报警历史或配方。数据定义和页面呈现需同时存在，详见相应业务分类文档。

`event_view` 显示真实运行事件，不通过给 `value` 填演示行接入报警。常用字面键是 `eventViewAllowAcknowledge`、`eventViewConfirmBeforeAcknowledge`、`eventViewDoubleClickAcknowledge`、`eventViewShowCommandBar`、`eventViewShowObject`。允许确认仍须先选中有效事件行；无选中行时内置确认按钮禁用是正常状态。关闭对象列只隐藏显示，不改变事件 source、设备引用或后台记录；确认也不等于触发源恢复。用真实输入变化、未确认计数、确认状态及运行记录区分“触发→确认→恢复”，不能只看按钮回调成功。禁用确认/二次确认开关属于真实产品语义，不为方便验收修改用户原设置；隔离案例可显式选择无模态确认路径。

### 甘特图

用 `hmi_capability_query` 查询原生 `gant` 的 `value` 和 `links`，在新增控件或修改属性时保存这两组数组。每个数组都是全量替换。任务 ID 或依赖端点变化时，在一次提交中提供最终的两个数组。调整某一行进度时可以只提交完整 `value`，现有 `links` 会保留并校验。样式变更可以省略两组数组。

- `value` 的必填键为 `id`、`task` 和 `start`。任务和汇总还需 `end`，里程碑以 `start` 为节点时间。`type` 可选 `task`、`summary`、`milestone`，默认 `task`。`progress` 为 0 至 100 的整数，`parent_id` 为空或引用同一图内的任务。保存会校验唯一 ID、日期顺序和无环父子关系。
- `links` 的必填键为 `id`、`source` 和 `target`。端点引用 `value[].id`，依赖必须无环。常用 `type=finish_to_start`，其他类型查字段定义。`lag` 是保留的数值，图上的依赖线按任务边界绘制。
- 运行中用 `ui:getGant(cid)` 与 `getHelp`、`setHelp` 读取和更新任务。保持原任务 ID 即可保留现有依赖。用 `hmi_runtime_status` 核对实际的 `gant.taskCount`、`gant.linkCount` 与 `gant.tasks[].progress`，并用 `hmi_runtime_view` 检查任务条、里程碑和依赖线。Lua 返回类型见 [对象与表格流程](../logic/lua-objects-and-tables.md)。

## 时间线 value 行

`event_timeline`、`state_timeline`、`mileston` 的静态数据保存在 `props.value` 对象数组，不是字符串或另一种页面格式。外部 AI 从随包控件目录查询所选类型的 value/itemSchema，再用 `page_builder create/update` 一次提交同页多行；不需要设计器内置 MCP 或运行中的设计器。修改现有数组是完整替换，先读取并保留未请求行，不能只提交新增行而丢掉旧数据。它们不会仅因类型名含event/state就自动查询报警或历史数据库，动态数据必须通过实际绑定或已发布的时间线Lua接口送入。

| 控件 | 编辑器主要行字段 | 显示含义 |
| --- | --- | --- |
| event_timeline | title、start、end、content、color | 事件标题/时间与内容；省略 end 可表示事件点。 |
| state_timeline | lane、start、end、state、color | lane 表示泳道/设备，start/end 表示状态区间；state 是显示的状态文字。 |
| mileston | title、content、color | 里程碑标题/说明/节点颜色；是否显示时间由 showTime 决定，不能从标题猜时间。 |

这些不是全列必填清单：原生读取有回退。既有数据也可包含 name（lane 回退）、description（content 回退）、time（start 回退）；title 缺失时可回退到 state。规范新数据优先使用左列字段，保留真实旧别名，不机械把它们重命名或删除。文字/颜色字段是字符串，不能传对象或布尔值；未发布的行字段仍拒绝。

start/end/time 接受原生可解析的 ISO 日期时间、`yyyy-MM-dd HH:mm:ss` 字符串，或 signed 64-bit **epoch 毫秒**整数（不是秒，不是浮点时长）。空值/缺失字段保留原生回退行为；生成正式事件/状态区间应填明确时间，因为设计器静态预览与运行端的缺时间回退基准不同。原生属性页/内部通道的校验不等于外部文件编辑也经过同样保护；离线check通过不能替代真实时间解析与画面核对。不要为了取得旧内部校验而调用MCP，直接使用随包字段契约、合法 typed 数据和获准的原生验收。

```json
{
  "value": [
    {"lane": "一号泵", "start": "2026-10-06 08:00:00", "end": "2026-10-06 09:00:00", "state": "运行", "color": "#12B76A"},
    {"lane": "一号泵", "start": "2026-10-06 09:00:00", "end": "2026-10-06 09:15:00", "state": "报警", "color": "#F04438"}
  ],
  "mergeAdjacent": true
}
```

`mergeAdjacent` 按泳道合并同状态、同颜色且区间接续的条目。其它泳道的条目可以插在两段之间，同一泳道中间换了状态或颜色则保留为独立区间。原生会按开始时间稳定排序；倒置 start/end 会交换，两者缺失会使用回退值。仿真用 `hmi_runtime_status` 核对 `timeline.sourceCount`（当前实际输入行数）、`entryCount`（合并后条数）、`visibleItemCount` 和按实际时间解析的 `entries`，再用 `hmi_runtime_view` 检查区间和卡片。汇报时间时直接使用 `entries[].startLocal/endLocal` 的本地 ISO 时间，数值断言用 `startMs/endMs`。验证历史来源时，还需实际执行对应的数据查询或绑定。

水平事件时间线需要给边缘卡片和内容留空间：`rangeMode=auto` 会把最早事件放到轴边缘；若卡片被裁切，按实际事件时间设置有前后余量的 `fixed` 范围，并为启用的时间/标题/持续时间/内容增加 `itemHeight`。不要删内容或隐藏字段掩盖布局问题。标题只描述控件职责，动态条数由实际 Lua 读回，不把初始条数写死。范围与高度调整后只复核受影响的初始/更新画面，保留原 value、links 和脚本。

## 源码依据

- `src/workspace/GridColumnDefinition.h/.cpp`：`GridColumnDefinition::toVariantMap/fromVariantMap`、`GridColumnOption`、`gridDataDefinitionIndexForTableColumn`。
- `assets/config/widget_default_props.json`：grid/ui_list/list_view/tree/chart/gant 等默认结构。
- `src/editor/WidgetDefaults.cpp`：`makeWidgetSchemaState` 的 recipe_view/event_view/timeline 分支。
- `src/editor/TimelineRenderer.cpp`：`defaultProps`。
- `src/workspace/TimelinePropertiesWidget.cpp`：`dataRow`、`dateTimeValueValid`、`validate`。
- `tn_ai_app/src/widget_factory/controls/timeline_control.cpp`：`parseTime`、`parseEntries`。
- `tn_ai_app/src/widget_factory/controls/container_controls.cpp`：模板行页创建、tab 页面加载。
- `tn_ai_app/src/widget_factory/controls/chart_control.cpp`：系列与行字段对应、chartBindings 读取。
- `tn_ai_app/src/database/project_db.cpp`：`loadGridBindingsFromWidgets`、`loadChartBindingsFromWidgets`。
