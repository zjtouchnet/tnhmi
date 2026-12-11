# 工程公共 Lua、公共函数和公共宏

## 历史查询与 CSV 共用模板

使用 `hmi_history_csv_install` 安装工程公共模块 `hmi_history_csv`。采样页、报警页、趋势页和报表页直接调用返回的全局函数。历史文件保留写入的文本字节。报表导出为 UTF-8，默认将原生页面 Lua 传入的 GBK 数据转换为 UTF-8。导出数据本身是 UTF-8 时，传 `hmiCsvExport(path, header, rows, "UTF-8")`。模块支持空字段、引号、逗号、换行和按日期前缀筛选。首次写入会创建 `history/`、`export/` 这类项目相对目录，目录段使用字母、数字、下划线，可在段内加入连字符或点。

追加时，`row` 按本次传入的 `header` 排列。已有文件的列名全部匹配时，模块按原表头顺序写入，保留原表头和 UTF-8 BOM。缺列、多列、重复或无法解析的表头会返回错误并保留文件。模块只读取文件头和末行以决定追加格式，最长识别 64 个物理行和 64 KiB 的表头。末行缺少换行时，先补分隔再写新记录。查询和趋势按实际列名定位，便可兼容已有文件的列顺序。

安装器就地更新已识别的原版模板，识别时兼容 UTF-8 BOM 和不同源代码换行格式。修改过的同名模块保留原稿。

```lua
local header = {"时间", "站点", "pH"}
local ok, err = hmiCsvAppend("history/samples.csv", header, {"2026-11-22 09:00:00", "下游", 7.3})
if not ok then ui:tip(err); return end
local date, dateError = hmiHistoryDate(ui:get(dateWidgetId))
if dateError then ui:tip(dateError); return end
local rows, actualHeader, queryError = hmiHistoryQuery("history/samples.csv", {
    where = {["站点"] = "下游"}, timeColumn = "时间",
    from = date, through = date
})
if not rows then ui:tip(queryError); return end
local exported, exportError = hmiCsvExport("export/downstream.csv", actualHeader, rows)
if not exported then ui:tip(exportError) end
```

实际页的时间字符串使用 `YYYY-MM-DD HH:mm:ss`。日期编辑框的 `props.dataFormat` 设为 `"string"`，这样原生输入可输入完整的 `YYYY-MM-DD`。查全部时省略 `from` 和 `through`，保留站点筛选。CSV 导出使用同一批筛选行。原生趋势新增 `widgetType:"chart"`，使用 `properties:{"bcg.commandKey":"historical-line-chart","chart.series":["采样值"],"value":[],"markerVisible":true}`。拿到保存回执中的实际控件 ID 后调用：

```lua
local stats, errorText = hmiHistoryPlot(chartId, "samples.csv", {
    where = {["站点"] = selectedStation, ["指标"] = selectedMetric},
    timeColumn = "时间", from = dateFrom, through = dateThrough
}, "数值")
```

趋势例使用时间、站点、指标、数值四个列名。第 4 个参数填写实际数值列名或从 1 起的列号。表头使用 `value` 时可省略这一参数。查询全部站点时省略站点筛选。返回的 `count`、`min`、`max`、`average` 统计全部匹配数值，`plotted` 是画入图表的最近样本数。页面查询按钮和实时定时器复用同一调用，暂停只跳过定时器更新，恢复后立即刷新。验收核对图表的数据点、历史记录和实际 CSV 文件中的筛选结果。[Lua 模板](../../assets/examples/script-workflows/history_csv.lua)

`hmiHistoryPlot` 每次重绘目标图的一条序列，图例取 `options.seriesName`。展示温度和压力时分别传两个实际图表 ID，以免第二次绘图替换第一条序列。采样时把原始寄存器换算到图表和 CSV 声明的工程单位，读失败留缺测。定时器在保存有效样本后刷新当前选定区间。验证采样后两张图各自出现数据，并用导出的行核对日期和数值。截图中横轴若实际显示样本序号，按样本序号标注，在记录或相邻标签显示真实采样时间。

## 选择入口

用户要求“工程共用函数、多个页面复用 Lua”时，使用工程 `.tnp.commonFunctions`，不是安装目录宏库，也不是复制同一段函数到各页。先查询 `hmi_project_data_query(section=commonFunctions)`；空工程的缺省数组是空集合，不表示不支持。通过 `project.set` 和正式准备/提交链写入模块，见下节。

公共函数动作 `function.call` 是设计器发布的 **95 个标量 cutil 函数**，完整逐函数签名、参数顺序、默认值、必填标志、说明和返回类型都在 [common_functions.json](../../catalogs/config/common_functions.json)。它不是任意 Lua 函数调用器。任意页面函数及公共宏使用页面 `.lua` 或 `script.execute`，见 [Lua 事件](lua-events.md)。`sourceType=function` 又是返回单个值的 Lua 值来源，不等于公共函数动作。

## 工程公共 Lua 模块

原生保存位置是 `.tnp.commonFunctions[]`，构建后进入 XDP 的 `tn_common_function`，最低运行 schema 为 11。模块对象必须包含 `moduleCode`、`luaSource`、`functions`：模块代码是合法 Lua 标识符且不区分大小写唯一；`functions` 是非空的实际全局函数名数组，整个工程内名称唯一且区分大小写。`local function` 可以作为模块内部 helper，但不是公开导出。元数据字段及完整 schema 取 [tnp-project-data.schema.json](../../catalogs/project-schemas/tnp-project-data.schema.json)。不要生成额外页面格式或开发机绝对路径。

`luaSource` 是完整的模块 Lua 源码，必须真正定义列出的全局函数。单模块不超过 2 MiB，合计不超过 16 MiB，最多 1000 模块、20000 导出。可省略 `checksum`；若提供，必须是源码 UTF-8 字节的实际 SHA256，不能猜。普通函数可以返回普通 Lua 值；安装库中 `tn_` 宏的 CIntent 约定不适用于所有工程自定义函数。

查询实际模块后，用 `project.set(section="commonFunctions",path=[])` 提交完整 typed 数组，或以实际整数下标更新模块/字段；末尾下标等于当前长度可追加模块。不覆盖无关模块，不丢未知原生元数据。修改源码时一并维护真实导出及可选 checksum；旧函数被引用时同步修改实际调用页，跨页范围不明则先询问。整数组不能 unset，要删除模块使用实际下标或保留其它模块后的完整数组。

运行器按公开函数名在当前 Lua VM 中惰性加载对应模块，每个 VM 每模块只加载一次。页面可直接调用已发布全局函数，或先 `ui:use("实际导出函数名")` 确认加载；这里传函数名，不是文件路径或 moduleCode。每页/线程的 VM 缓存独立，模块全局变量不能当跨页共享/重启持久化状态。需要共享或持久化数据时使用工程真实变量/存储。循环加载、源码错误、导出名与实际定义不符必须显式报错并修复，不吞掉错误冒充成功。

离线检查与构建不能证明模块已执行。最终以正常可见运行实例中真实控件事件、状态读回、页面切换及重启验证为准。不能修改运行器 `ini/hmi_common.lua` 或将模块内联到每个页面来声称已经实现工程共用。

| catalog group | 数量 | 用途 |
|---|---:|---|
| text | 12 | 去空白、替换、分隔、大小写、字符/名称检查 |
| numeric | 18 | 进制、位、浮点和布尔转换、数值格式 |
| time | 31 | 当前时间、日期拆解、差值、范围和格式 |
| path | 15 | 路径、文件名及有限的只读文件查询 |
| encoding | 12 | URL、字符编码、Base64、摘要与校验 |
| random | 7 | 随机数、字符串、日期和标识 |

使用某函数时必须读取 catalog 中对应完整 `functions[]` 项，不能从函数名猜参数或把 Lua 的其他 cutil 方法自动开放为此动作。

## catalog 全字段

根对象为 `version:1`、说明 `description`、分类 `groups` 和定义 `functions`。`groups[]` 的 `id/name` 是分类标识/显示名。

每个函数定义包含 `id`（以 `cutil.` 开头的动作函数 ID）、`method`（实际调用 `cutil:method(...)`）、`group`、`name`、`description`、有序 `parameters`、`result`。每个参数包含 `name`、`label`、`type`、可选 `description`、`required`、`default`；返回声明为 `result.name/result.type`。名称与 `string/number/boolean` 类型必须逐字匹配 catalog。默认值是编辑器初始化值，不表示运行器可以省略该参数。数字/布尔默认值在编辑器常量中转成字符串；空白默认值不得 trim，例如 `trim` 的 `t` 是空格和制表符 `" \t"`。

## function.call 完整持久化

下例是一个动作步骤，不是页面根节点。目标 `label_result` 须存在于当前页面，且支持 `text` 属性。

```json
{
  "id":"trim_name",
  "actionType":"function.call",
  "parameters":{
    "functionId":"cutil.trim",
    "inputs":[
      {"name":"s","dataType":"string","value":{"sourceType":"constant","constant":{"value":"  Batch A  "}}},
      {"name":"t","dataType":"string","value":{"sourceType":"constant","constant":{"value":" \t"}}}
    ],
    "outputs":[
      {"name":"result","dataType":"string","target":{"targetType":"controlProperty","controlId":"label_result","property":"text"}}
    ]
  },
  "execution":{"onError":"stopEvent","retryCount":0,"retryDelayMs":0}
}
```

`inputs` 必须包含 catalog 的全部参数且顺序一致。每项 `name/dataType` 对应定义的 `name/type`，`value` 是完整 [ValueSource](../devices/bindings-and-value-sources.md) 对象。零参数函数也写 `inputs:[]`。`outputs` 必须恰好一项，`name/dataType` 与 `result` 声明一致；不能省略、不支持自行添加多个返回值。输出 `target` 只有三种：

```json
{"targetType":"none"}
```

```json
{"targetType":"controlProperty","controlId":"numeric_result","property":"value"}
```

```json
{"targetType":"deviceVariable","deviceVariable":{"deviceId":"0","segment":"LW","address":"20","type":"UINT16","length":1,"bitStart":-1}}
```

`none` 丢弃结果；控件写入需要有效 ID/属性；设备写入需要有效可写地址及与结果兼容的数据类型。不要把 result 直接写成 JSON 标量或 `variableId`。`method/required/default` 属于 catalog 定义，不复制到动作参数根。

同一按钮要把上一步结果传给下一步时，可以先写到可读写的控件属性，再将该属性作为下一步的 `controlProperty` 值来源。例如按顺序把 `cutil.trim` 的结果写入标签 `text`，再让 `cutil.toBase64_v2` 读取该属性并输出到另一个标签。保存被引用的控件后使用其实际 CID 配置事件，按 [控件事件配置](../mcp/typed-changes.md#控件事件配置) 更新已有按钮。输入、输出和步骤都使用实际 JSON 数组。

运行器检查函数发布状态、输入数量/顺序/名称/类型、输出数量/名称/类型/目标，然后解析值来源并执行。字符串输入限 1 MiB，返回内容限 1 MiB；`fileLines/fileLineCont/fileHead/fileTail/isUTF8File` 涉及文件内容时文件上限 8 MiB，按行读取数量上限 1000。这些是运行期边界，不是离线生成需要运行程序的前置条件。工程生成完成与真实文件/设备读取成功分开验证。

## 公共宏目录：hmi_common.lua

本版本 [hmi_common.lua](../../catalogs/config/hmi_common.lua) 只发布 `tn_stable_write`（稳定写入），不是 95 项 cutil 目录的另一种存储形式。宏发现依赖紧邻声明的两行 `-- 名称：...`、`-- 功能：...` 和全局 `function tn_名称(...)`；内部 local helper 不列入公共宏。宏会先于页面 Lua 从运行器 `ini/hmi_common.lua` 加载。离线生成不需要该运行器，但交付运行环境必须具有兼容宏库；若要让页面脚本自包含，可以将所需宏及其 local helper 原样放入页面 `.lua`，不要写开发机绝对路径 `dofile`。

### tn_stable_write 全参数与返回

调用签名：`tn_stable_write(device_id, segment, address, value, data_type, length, retry_count, retry_interval_ms, tolerance)`。

| 参数 | 含义及实际默认/边界 |
|---|---|
| device_id | 内部设备 ID；不能为 nil/空字符串 |
| segment | 实际地址段；不能为 nil/空字符串 |
| address | 段内地址；不能为 nil/空字符串 |
| value | 目标值；不能为 nil；传给 ui:write 时 tostring |
| data_type | nil 时 `UINT16`；须使用设备实际支持类型 |
| length | 默认 1，最小 1；填整数 |
| retry_count | 总尝试次数，不是额外重试数；默认 3，限 1–10；填整数 |
| retry_interval_ms | 两次尝试间隔，默认 100 ms，限 0–1000 ms |
| tolerance | 数值比较绝对误差，默认 0，最小 0；非数值按 tostring 相等比较 |

返回 **CIntent 对象**，不是 Lua table/boolean。`code/error` 始终存在并为字符串；参数不足 `code="-1"`，写入并回读匹配 `code="0"`（另有 `attempts/value`），尝试耗尽 `code="-2"`（另有 `attempts`）。字段读取方法按 [CIntent 示例](../../catalogs/lua/api_examples_v2_src/CIntent.json)；必须检查 code，不能把返回对象真值当作写入成功。宏执行实际 `ui:write` 然后 `ui:read`，尝试间会 `cutil:sleep`；它是有限同步重试，不是后台采集线程，也不是设备的事务/安全互锁保证。

源码依据：设计器 `src/workspace/CommonFunctionCatalog.cpp::CommonFunctionCatalog::loadFromJsonFile/loadCommonMacrosFromLuaFile`、`CommonFunctionEditorWidget.cpp::value/inputValue/outputValue`、`ControlPropertiesDialog.cpp::populateFunctionKeyScriptOptions`；运行端 `../tn_ai_app/src/runtime/runtime_action_executor.cpp::executeCommonFunctionAction/commonFunctionLimitError`、`runtime_page_host.cpp::executePageScript`；宏实现 `assets/config/hmi_common.lua::tn_stable_write`。
