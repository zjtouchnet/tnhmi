# SVG 图表与 SmartArt 的统一表格数据

先按[图片和图表数据绑定规范](../pages/picture-data-binding.md)核实已登记 SVG 的可编辑能力，并选择 `value` 或 `json-value`。自绘动态图入库后，用 AI 导入回执的 `svgDataModes` 核实保留的声明。

在图片属性中打开图示数据窗口，直接编辑表格单元格。允许按图表规则增删数据行，双击系列表头可修改系列名。设计器保存和运行端 Lua 共用同一种数据结构。通过 SVG 的数据声明确定列的含义。修改同类图表时可以沿用同一段 Lua，只需换控件 ID 或表格内容。

```json
{
  "columns": ["label", "产量"],
  "rows": [["一月", 12], ["二月", 18]]
}
```

```lua
local json = [=[{"columns":["label","产量"],"rows":[["一月",12],["二月",18]]}]=]
assert(ui:setJsonValue("pic1", json))

local data = CSelectHelp()
data:addFieldMult("label,产量")
data:addStringLine2("一月", "12")
data:addStringLine2("二月", "18")
assert(ui:setHelpValue("pic1", data))
```

两种调用均返回布尔值。图表的数值列也能读取 `CSelectHelp` 中的数字字符串。无效数据、找不到的控件和不支持更新的图片返回 `false`，并保留当前显示。运行时调用只更新当前图片实例。要保存工程默认数据，在设计器的图示数据窗口编辑并保存。

需要 AI 从多个已登记点位填充分类/系列表时，可用 [`refresh-picture-table` 脚本模板](../project/lua-tasks.md#lua-任务模板生成代码不代替运行验收)。用 `hmi_lua_query` 的 `api` 模式按 `owner:"CUILuaUtil"` 查询确切方法 `setJsonValue` 或 `setHelpValue`。修改已有页面脚本时，用 `hmi_script_read` 后提交唯一匹配的 `oldText/newText` 编辑。运行后核对返回值和绘制结果。

| 图示 | 列 |
| --- | --- |
| 柱形、条形、折线、面积 | 第一列为分类标签，后续每一列为一个数字系列。列名用作系列名 |
| 饼图、环形图 | 固定列名 `label,value`，标签唯一非空，数值非负且总和大于零 |
| 玫瑰图、漏斗、矩形树图、嵌套圆、液位 | 第一列为标签，第二列为数值，遵从实际模板的进一步校验 |
| 词云 | 第一列 `text`，第二列 `weight`。最多 40 个不重复的词条，每个词条 1–16 字符，权重须大于零。字号随权重变化 |
| 散点 | 必填 `x` 和 `y`，可选 `group` 和 `size` |
| 仪表 | 一行，必填 `value`，可选 `min`、`max` 和 `unit` |
| 进度条、星级、图符条 | 第一列为标签，第二列为数值。占比输入 0–100，数量图每个图符代表 SVG 中声明的数量 |
| 人口金字塔 | 标签、左侧系列、右侧系列。两侧均填非负值 |
| 柱线组合 | 第一列为类别，后续为柱系列列及线系列列。柱系列数量、两侧单位和量程方式由 SVG 声明。空数值跳过柱子或断开线段 |
| 堆叠面积、百分比面积、流带 | 第一列为类别，后续每列为一个系列。任何一项缺失时，该类别留空。百分比模式按每个类别合计归一化 |
| 瀑布 | `label,kind,value`。可选首行 `initial` 为起始值，`delta` 为带正负的变动量，`subtotal` 的值留空 |
| 桑基 | `source,sourceLabel,sourceLayer,target,targetLabel,targetLayer,weight`。同一节点的 ID、标签和层必须一致，流量为正，只连相邻层，中间层入出流量守恒 |
| 同心进度、分层玫瑰 | 同心进度用 `label,value,max`，分层玫瑰用 `label,part1,part2,part3,max`。共同上限只需填一次，整列留空时按数据确定量程 |
| 多指针、分段及评级仪表 | `role,label,value`。用 `min`、`max`、`value` 指定量程与读数。用 `needle` 表示附加读数，`threshold` 表示按顺序排列的分段阈值，`unit` 和 `top` 行只填标签 |
| SmartArt | 必填 `id`，匹配 SVG 声明的节点 ID。可选 `text`、0–4 的整数 `state`，有副标题能力的节点可传 `subtitle`。允许只传要改的节点 |
| 文本框 | `role,text`。每个 `text` 行是一行正文，带编号的图另有一个 `badge` 行。编号按文本保留前导零 |
| 基础流程 | `text`，每行一个步骤。带判断的流程用 `role,text`，步骤的角色为 `step`，另填 `question`、`yes`、`no` 各一行 |
| 时间轴、甘特 | 时间轴用 `text,date`，日期为显示文字。甘特用 `text,start,end`，整数日满足 `0 ≤ start < end ≤ 366`，含起始日 |
| 组织架构、鱼骨图、思维导图 | `role,text,child1,…`。唯一的 `root` 行填写主题，`branch` 行填写分支，子项按列填写，空的子项可以省略。思维导图 3 个子项列，组织架构和鱼骨图 4 个 |

列名须唯一且非空，数据行的单元格数应与表头一致。最多 32 列、256 行，JSON 输入不超过 64 KiB。已有 SmartArt 节点对象和支持更新的图表原有 JSON 仍可读取。

## 图库 SVG 声明

图表根节点用 `data-tn-json-profile="touchnet.chart.v1"` 标明数据图表。根属性 `json-value` 存放转义后的默认表格。图表在 `tn-json-binding` 中声明绘图方式，例如柱形图可写为

```xml
<metadata id="tn-json-binding">{"schemaVersion":1,"tableFormat":"tn-svg-table.v1","renderer":"column","maxSeries":3}</metadata>
```

绘图方式可用 `column`、`bar`、`line`、`area`、`pie`、`donut`、`polar`、`funnel`、`treemap`、`nestedCircles`、`liquid`、`scatter`、`gauge`、`wordCloud`。绘制同类 SVG 时，可复制图库模板的坐标系、标题和分隔线。标题为根节点下的 `<text x="33" y="36">`，分隔线为标题后同级的 `<line x1="20" y1="49" x2="620" y2="49">`。图表保留原始默认画面，更新数据时按声明重画分隔线之后的图形。仅用于静态预览的图表不声明 `renderer`。

高级类型使用 `progress`、`pictogram`、`pyramid`、`combination`、`stackedArea`、`waterfall`、`sankey`、`radialProgress`、`stackedPolar`、`gaugeBands`。渲染方式及方向、系列分组、单位和样式配置随 SVG 的 `tn-json-binding` 声明。

文本框、流程图和思维导图分别由 `touchnet.textbox.v1`、`touchnet.flow.v1` 和 `touchnet.mindmap.v1` 标识。修改文字时优先在原图对应的位置更新，改变任务起止日或节点结构时按数据重新排布。
