# 时间控件与文档查看控件

## date、calendar 与时钟

`date.type` 是 `date/time/datetime` 三种输入模式；未知值按 date。对应缺省 `displayFormat` 为 `yyyy-MM-dd`、`HH:mm:ss`、`yyyy-MM-dd HH:mm:ss`（Qt 时间格式，不是 strftime `%Y`）。`selectedDate/currentText/value` 是初始化或运行值；保存的有效日期优先于 `defaultOpenValue`。若希望每次打开取当天，不要留下一个固定 selectedDate 覆盖动态缺省。

`defaultOpenValue` 的 todayStart/todayEnd 是本地当天 00:00:00/23:59:59，currentTime 是当前本地时间；yesterdayStart/yesterdayEnd、twoDaysAgoStart/twoDaysAgoEnd 等是相对日界。它不是 PLC 时钟同步命令。`showWeekNumbers` 控制日期选择器周数列，不改变星期开始日或日期编码。

```json
{"type":"datetime","displayFormat":"yyyy-MM-dd HH:mm:ss","selectedDate":"2026-09-12 08:30:00","currentText":"2026-09-12 08:30:00","showWeekNumbers":false}
```

固定演示日期使用完整的 `selectedDate`。`date.type` 可用 `date`、`time` 或 `datetime`。`calendar` 是独立月历控件。`calendar.currentMonth` 采用 `yyyy-MM`，决定展示哪个月。`selectedDate` 采用 `yyyy-MM-dd`，决定哪天被选中。

查询 `date` 的字段契约后，把 Qt 格式直接保存到日期输入控件的 `displayFormat`。例如保留真实选中值 `selectedDate:"2026-12-08"`，只更新 `displayFormat:"yyyy/MM/dd"`。保存并读回该属性，再核对仿真里的 `text:"2026/12/08"` 和 `selectedDate:"2026-12-08"`。保存 `displayFormat:""` 可按控件模式恢复默认格式。时间模式可用 `HH:mm`，日期时间模式可用 `dd/MM/yyyy HH:mm`。在属性对话框只改显示格式也保留已保存日期。主动修改日期模式或默认打开预设时，将用新的模式与预设计算初始值。

时间和日期时间控件仍使用 `widgetType:"date"`。在同一次保存里显式设置 `properties.type`。只写 `displayFormat` 会沿用原模式，新增控件的原模式为 `date`。例如时间输入使用 `{"type":"time","selectedDate":"13:05:42","displayFormat":"HH:mm"}`，日期时间输入使用 `{"type":"datetime","selectedDate":"2026-12-08 16:21:12","displayFormat":"dd/MM/yyyy HH:mm"}`。

在本地交互仿真中，`hmi_runtime_status` 的 `date` 控件以 `text` 返回实际显示字符串，`selectedDate` 返回 ISO 日期。`calendar` 同时返回 `selectedDate`、`shownMonth`、`showWeekNumbers` 和 `readOnly`。在 `calendar` 的 `canGesture` 为 `true` 时，用 `hmi_runtime_operate` 的 `calendar-select-date` 点击已显示月份的真实日期。日期写在动作的 `date` 参数，预期结果写在 `expect.widgets`。

```json
{"operation":"calendar-select-date","pageId":"home","widgetId":"ca1","date":"2026-12-17","expect":{"widgets":[{"widgetId":"ca1","selectedDate":"2026-12-17","shownMonth":"2026-12"}]}}
```

实际请求还传入本次仿真的 `runId`。在 `hmi_runtime_verify` 的每一步填写 `action:"operate"`，并保留动作自身的 `date`。用 `calendar-next-month` 或 `calendar-previous-month` 点击月历箭头。先核对 `shownMonth`，原选中日期应保留，再选择目标月的日期。只读月历和未显示月份的日期无法点击。

`date` 输入框的原生弹窗使用 `hmi_runtime_operate` 的 `date-picker`。目标为输入框的 CID。只改日期传 ISO `date`，只改时间传 `HH:mm:ss` 的 `time`。同时改两个值时，传一个 `dateTime`，例如 `2027-01-02T09:10:32`，使用本地年月日和时分秒。`decision` 填 `cancel` 或 `confirm`。一次操作实际打开弹窗、选择并点击相应按钮。`picker.proposedDate` 和 `picker.proposedTime` 是弹窗里已选的值，`expect.widgets` 使用输入框关闭弹窗后实际保留的 `selectedDate`、`selectedTime` 或 `text`。时间显示省略秒时，仍用 `selectedTime` 核对秒数。

```json
{"operation":"date-picker","pageId":"home","widgetId":"dt1","date":"2026-12-17","decision":"cancel","expect":{"widgets":[{"widgetId":"dt1","selectedDate":"2026-12-08","text":"2026/12/08"}]}}
```

```json
{"operation":"date-picker","pageId":"home","widgetId":"dt3","dateTime":"2027-01-02T09:10:32","decision":"confirm","expect":{"widgets":[{"widgetId":"dt3","selectedDate":"2027-01-02","selectedTime":"09:10:32"}]}}
```

批量验收时，每一步在动作上填写对应的 `date`、`time` 或 `dateTime`，并明确 `decision`。跨月、跨年时，弹窗会切换显示月份后点选实际日期格。先验证取消保留原值，再测试确认确实更新。有点位绑定时，还要用独立读端核对写入结果。写入被拒时，检查输入框回滚和 `writeFailed`。若输入框只读、目标超出可选范围或模式不匹配，先读回真实状态后再修正请求。

### 日期按钮与显示格式

`ui:set(id, "2027-01-01")` 可更新 date 输入和 calendar 的真实选中日期，不只是镜像 `value`。date 输入先尝试配置的 `displayFormat`，再回退解析 ISO 日期；显示格式改变后仍可用完整 ISO 日期设置同一天。不要只改反馈文字，或把固定检修日期替换为系统当前时间。

**回读格式不同不等于日期不同**：date 的 `ui:get` 返回真实输入器按 `displayFormat` 格式化的文字；calendar 的 `ui:get` 返回真实选中日期的 ISO `yyyy-MM-dd`。例如前者 `yyyy/MM/dd` 时，两者可分别返回 `2027/01/01` 和 `2027-01-01`。比较日期应先统一解析；展示回读可保留各自格式，不能为了让字符串相同而强行重置显示配置。

```lua
ui:set("inspection_date", "2027-01-01")
ui:set("inspection_calendar", "2027-01-01")
local inputDate = ui:get("inspection_date")
local calendarDate = ui:get("inspection_calendar")
ui:set("date_status", "日期输入: " .. inputDate .. "\n月历: " .. calendarDate)
```

calendar 的 `showWeekNumbers=true` 显示 ISO 周数列；跨年首几天可能仍属于上一年的第52/53周，这是周编号规则，不是选中日期错误。给周数列留足宽度，但不改变周起始日。恢复按钮只恢复业务日期，除非需求明确要求，不重置新增的显示格式、周数配置或其它属性。控件截图应核对真实月份、选中日、周数列及反馈；按钮写入/回读成功不代表日期弹窗里的手工选择也已经验收。

analog-clock 的 `showSecondHand/showDate` 控制秒针/日期；`smoothSecondHand` 是秒针运动表现，不是采样精度。analog-clock、digital-clock 的 `timeOffsetSeconds` 单位是秒，默认 28800，传到时钟库的时间偏移 API；不是小时数字，也不是通用 IANA 时区。应在目标设备核实时钟基准和偏移，不能仅凭默认 28800 就证明夏令时/本地时区处理正确。

### 实时时钟：改偏移和外观，不写固定value

这两个控件按原生时钟取当前时间，不消费numeric-datetime-indicator的固定OLE `value`来校时。`ui:set(id, "某个数")`即使返回成功，也不能据此声称时针已设置或系统时钟已修改。当前Qt兼容层`COleDateTime::GetCurrentTime()`取UTC，两种时钟再加偏移；本机该路径0秒对应UTC，28800秒对应UTC+8的固定偏移。其它目标/旧库仍核对实际实现与运行图，不把固定偏移当IANA时区、夏令时或OS校时。

按钮通过已有`ui:setProp`更新`timeOffsetSeconds`、`showSecondHand/showDate`或digital的`timeParts`等真实属性，检查整数返回值是否为1；-1和0在Lua中也是真值，不能用`if not result`当失败判定。随后`ui:getProp`只证明配置回读，**不是当前钟面时刻**。多控件更新不是事务，任一失败须明确反馈，不能硬编码“同步成功”。例如设为3600是固定加一小时的偏移，不是每点一次累加一小时：

```lua
local result = ui:setProp("digital_clock", "timeOffsetSeconds", "3600", true)
if result ~= 1 then
    ui:set("clock_status", "数字时钟偏移设置失败")
    return
end
ui:set("clock_status", "配置偏移秒数: " .. ui:getProp("digital_clock", "timeOffsetSeconds"))
```

初始化配置反馈时，既要保存脚本，也要明确启用入口；`lifecycleScripts.init`只编码脚本，不会自动开启`page.lifecycle.enable_init_script`。原生时钟会自行走时，不能因钟面在动就误判初始化回调也执行了。需要初始化的helper输入同时提供两项：

```json
{"page":{"lifecycle":{"enable_init_script":true}},"lifecycleScripts":{"init":"initClock()"}}
```

`initClock`须在配对Lua中确实定义；已保存但有意禁用的用户脚本不得自动开启。新增/修改时用实际初始反馈和原生回调证据核对，不以离线0错误替代执行。具体输入键见[批量编辑](page-builder.md)。

两钟由运行器自带刷新请求驱动：digital约1000ms，analog普通约1000ms、平滑秒针约100ms；这不是保证FPS，也不需要额外Lua定时器。验证时对照实际PNG时刻和偏移，观察秒/针位前进、显隐/时分秒及恢复；截图会触发绘制，短时截图不等同长期无抓图自动刷新或平滑性能验收。恢复值/模式不应顺带清除新主题、颜色或日期时间顺序。

digital-clock 的 `dateTimeStyle` 选择日期/时间展示，`dateParts/timeParts` 选择显示组成，`dateFormat/timeFormat` 的 system 跟随系统格式；`digitType` 决定数码表现，`drawInvisibleSegments` 决定未点亮段是否画出，`invisibleSegmentsOpacity` 是未亮段透明度。它们不负责系统校时。numeric-datetime-indicator 则是数值日期指示器，默认 value 为 OLE 日期数值，**不是 Unix 秒**；不要把当前时间戳直接塞入而不转换。

### numeric-datetime-indicator：数值与展示分开

`value`的整数部分表示从1899-12-30起的天数，小数部分表示一天中的时间；对本例的正日期，可用整天差加当天秒数/86400换算，不把秒数直接作为value，也不套用date输入控件的ISO字符串。例如2026-10-18 08:30:00为`46313.354166666664`，2027-01-01 00:00:00为`46388`。它不是自动走时的digital-clock；本例不读取或更改系统时钟。

显示要求明确时不要留`system`靠当前机器碰巧显示正确：`timeFormat`使用字符串`"24"/"12"/"system"`，`yearDigits`使用`"4"/"2"/"system"`。`dateTimeStyle`的`date/time/datetime/timedate`分别为仅日期、仅时间、日期在前、时间在前；`dateFormat`的`yearMonthDay/monthDayYear/dayMonthYear`指定日期顺序，不是Qt日期格式串。分隔符用`slash/minus/colon/dot/space/none`等原生枚举，而不是直接写`"/"`或`"-"`。

用户给出的显示样式包含分隔符时，保存指定的原生值。`2026/12/08` 用 `dateSeparator:"slash"`，`2026-12-08` 用 `"minus"`，`2026.12.08` 用 `"dot"`。日期和时间的分隔符分别查 `dateSeparator` 和 `timeSeparator`。数值日期指示器的七段外观支持斜杠。预览后保留已要求的分隔符、字段顺序和固定值。若全页截图看不清，放大局部或回读相同 CID 的精确属性后再判断。

```json
{"value":46313.354166666664,"dateTimeStyle":"datetime","dateFormat":"yearMonthDay","dateParts":"yearMonthDay","yearDigits":"4","dateSeparator":"slash","timeFormat":"24","timeParts":"hoursMinutesSeconds","timeSeparator":"colon","hourLeadingZeros":"enable","markerPosition":"none"}
```

上例显示完整年月日与24小时时分秒；改成`timedate`只改变先后顺序，不改变OLE值。`dateParts/timeParts`决定显示组成，布局要留足完整内容；无显式cells时运行器按组成估算，已有cells不能因默认快照未带此项就删除。对年份/午夜/下午分别核对实际数字和分隔符，不能只看原始数值或标签。

按钮用`ui:set`传数值字符串更新，`ui:get`回读原始值字符串，**不是格式化后的日期时间**。numeric-indicator同样回读原始压力值；`decimals=3`可以画出`0.420`，但回读仍可为`0.42`。显示精度、单位和原始值分开验证，恢复只恢复业务值，不重置新增的格式/精度。小数点与负号还需分别启用已有`drawDecimalPoint/drawSign`并看实际PNG，成功回读不证明已画出来。

## time-gauge 是区间条，不是定时任务

设计器连接模式用 `hmi_capability_query(widgetType="time-gauge",fieldPaths=["startTime","durationHours","minimum","maximum","majorStep","minorStep","scaleLabels","intervals"])` 获取确切字段。用原生 `widget.add` 或 `widget.setProperties` 保存，按实际 CID 回读轴和各段。主刻度显示对应位置的 `scaleLabels`，小刻度只画刻线。预览时检查区间之间的空档和首尾位置。

`minimum/maximum` 是横轴范围，`majorStep/minorStep` 是数值刻度间距（运行时整数且至少1）；`frameWidth` 是边框宽度。`scaleLabels` 按小刻度遍历的索引取文字，不是仅按主刻度序号排列。

`intervals` 是 `{start,duration,color}` 数组；未指定 start 时接上一区间结束位置，首个由 startPosition 决定。时间模式使用 `yyyy-MM-dd hh:mm:ss` 的startTime起点，interval.startTime换算成起点后的小时；duration和durationHours都以小时计。非时间模式duration与minimum/maximum同单位。区间画出部分会裁剪到条区域。

时间模式使用真实起点和正的 `durationHours`，并按时长比例画区间。省略刻度上下限时，从 0 画到 `durationHours`。只提供 `minimum` 时，缺省上限为 `minimum + durationHours`。显式刻度范围可用于特定业务显示，完整显示 8 小时班次时使刻度范围和 `durationHours` 都覆盖 8 小时。数值模式省略 `startTime`，空字符串也会进入时间模式。`scaleLabels` 若显示钟点，按 `minorStep` 索引排列。例如 `minorStep=1` 时，08 至 16 需要 9 个条目。

```json
{"minimum":0,"maximum":24,"majorStep":6,"minorStep":1,"startPosition":0,"intervals":[{"start":0,"duration":8,"color":"#22C55E"},{"duration":2,"color":"#EF4444"}]}
```

正确：0..8 和8..10两段。错误：把 duration=3600 当1小时用于已启用 startTime 的模式。

需求指定具体钟点/日期时，各区间也要写真实`startTime`，不只改控件起点再保留数值`start`。后者会回退到数值坐标，画面可能相似却没有验证区间时间解析；移动起点时也不等价。数值相对模式仍使用上例，不要求凭空编造日期。
```json
{"startTime":"2026-10-18 08:00:00","durationHours":8,"minimum":0,"maximum":8,"majorStep":2,"minorStep":1,"scaleLabels":["08","09","10","11","12","13","14","15","16"],"intervals":[{"startTime":"2026-10-18 08:00:00","duration":2,"color":"#22C55E"},{"startTime":"2026-10-18 10:00:00","duration":1,"color":"#EF4444"},{"startTime":"2026-10-18 11:00:00","duration":3,"color":"#3B82F6"}]}
```
上例段宽为2/8、1/8、3/8；动态切班的JSON数组和恢复常量也采用同样的时间项，不能只修改TUI而留下旧Lua覆盖它。

排版检查要覆盖单独读数和回读反馈：旋钮读数不能落在按钮行内被后绘制按钮覆盖；日期型JSON比数值型更长，反馈应在项目分隔处换行并留足高度，而不是裁切、缩成不可读字体或隐藏真实回读。修改坐标轴后，标题/区间说明也要一致，不能残留“0-24h”。
两位数首刻度还要看控件内部左缘：当前左边距为`max(5,frameWidth+5)`，`frameWidth=0`时“08”可能略裁切。移动整个控件不改变内部裁切；可调整现有frameWidth补边距，但它也改变边框和条区尺寸，必须核对目标截图，不能一律替换成单字标签或擅改全局默认。

### 按钮更新与真实回读

`value`不是区间数据源。仅`ui:set('shift_bar', '84')`可能改变普通值回读，却不会替换绘制的intervals。文件中的初始`intervals`必须是typed数组，不能是带转义引号的JSON字符串。

**旧运行器的已验证限制**：2026-10-18本批既有QA运行器的`ui:setProp`仅对QVariantMap解析JSON，未处理QVariantList；传数组JSON会返回成功却把intervals降为QString，条形因toList为空而消失。`ui:getProp`仍能回显同样JSON文字，因此字符串回读和返回值1都不能证明数组更新成功。未确认配套运行器已修复数组转换前，不使用此路径或通过普通value假装切班完成；也不假设`control.update`能写任意未声明Qt动态属性。

修复后的配套运行器保持已存在的QVariantList/QStringList类型：`ui:setProp(id, 'intervals', '[{"start":0,"duration":6,"color":"#22C55E"}]', true)`以完整JSON数组替换；字符串列表只接受字符串元素。错误JSON、非数组和超过65536字符的输入返回-1并保留旧值；返回1不代替实际类型和画面验证。只能对已存在的数组属性使用，不能凭此新增任意属性；正式发布与隔离QA运行器的版本必须分别核对，不能假定旧安装包也有修复。

动态更新要求宿主保持真正QVariantList，再复核数组/对象类型、原区间和值及实际条形PNG；更新应为完整数组替换，重复切班不叠加，恢复保留完整原数据。未知属性、坏JSON、日期解析和越界是不同失败，不能用整体runtime ready代替验收。

`timer` 的周期、脚本启停和页面关闭关系见 [定时器](../logic/timers.md)。event_timeline/state_timeline/gant 等是时间数据展示，不能因为名字带时间就用 timer 的触发字段。

## web：先确认配套运行器的浏览器能力

当前源码在 `TN_RUNTIME_QT_WEBENGINE` 构建下使用 **QWebEngineView**，`runtime.web.available:true`；没有该能力的构建才退回 **QTextBrowser** 并标为 false。不要把旧技能中的 QTextBrowser-only 说明当作所有当前二进制的事实。初始来源按非空 `source → filePath → address` 取值；无 URL scheme 的相对路径以应用程序目录解析，不是工程根。动态 source/address/value 可以切换来源。

WebEngine 的 `viewerLoaded:true` 对应加载成功回调，fallback 则不等于网页实际成功；两条路径都不能仅凭该字段证明内容、脚本或桥接正确。确认实际能力标志，再看本地页面实际画面/DOM与需要的交互。React、WebGL、登录、远端HTTPS、桥接安全边界要分别验证，不因为构建有 Chromium 就承诺任意网站可用。不要新增DLL或修改构建来掩盖目标平台本来没有的能力。

```json
{"source":"","address":""}
```

上述片段用于离线空白演示；要显示文档，配置可解析且实际存在的来源并进行运行验证。错误：仅填 `https://...` 就将工程宣称为离线完整可用。相对路径也不自动等于工程根路径，资源路径部署规则见资源专题。

## PDF 阅读器与 CAD 查看器

可移植工程将资料放在 `project.tnp` 同级目录下。例如 PDF 用 `resources/documents/shift-check.pdf`，CAD 用 `resources/cad/fixture-plate.dxf`。保存相对路径后，编译会把引用的文件装入 XDP，运行端直接从 XDP 读取。指定工程资料目录下的文件缺失、路径不合法或格式不受支持时，先查看构建诊断中定位的控件和字段。应用目录文件或本机绝对路径需要由部署环境提供。

- `pdf` 优先读取 `filePath`，为空时读取 `source`。生成新控件时设置一个权威路径，`showToolbar=true` 提供阅读工具栏。用 `hmi_runtime_status` 核对 `pdf.loaded`、`pdf.pageCount`、从 1 起算的 `pdf.pageNumber` 和实际 `pdf.zoom`。在交互仿真中用 `hmi_runtime_operate` 的 `pdf-next`、`pdf-previous`、`pdf-zoom-in`、`pdf-zoom-out` 分别验证可见工具栏。缩放和当前页保存在运行视图中。
- `cad` 优先读取 `source`，其次 `filePath`、`address`。文本 DXF 当前支持 LINE 和 CIRCLE，运行视图会翻转二维 y 轴并适配画面。用 `cad.loaded` 和 `cad.primitiveCount` 核对加载与数量，再用 `hmi_runtime_view` 核对实际图元。DWG、二进制 DXF、块、文字、尺寸、复杂曲线和 3D 超出当前解析能力。

PDF 与 CAD 都从本地数据加载。PDF 渲染使用配套运行端的 MuPDF 能力。

## map_view：本地 GeoJSON 矢量图

`map_view` 是当前 canonical 控件，不是 `map` 别名。技能目录已补 source-derived 默认记录（明确未执行原生 exporter），缺省尺寸按当前 `WidgetDefaults` 为200×80；旧 schema 的360×240不能当权威。页面设计按实际用途明确覆盖尺寸。

它使用与 CAD 同一轻量矢量查看器，读取本地 GeoJSON 的 FeatureCollection、Feature 或几何对象。支持 Point、MultiPoint、LineString、MultiLineString、Polygon 和 MultiPolygon。

可移植工程将文件放在 `project.tnp` 同级目录下，例如 `resources/maps/workshop.geojson`，最大 16 MiB，也支持符合 GeoJSON 格式的 `.json` 文件。保存 `source=resources/maps/workshop.geojson` 和 `source.mode=file`，其中 `source.mode` 是含点号的字面属性名。编译将引用的资源打入 XDP，仿真和部署都从该 XDP 读取。该目录下缺失或无效的文件会在编译时报告。使用绝对路径或依赖运行程序目录的文件，需要单独负责部署。

地图绘制使用 `strokeColor/strokeWidth`、`fillColor/fillOpacity` 和 `pointFillColor/pointStrokeColor/pointSize`。线宽和点直径以逻辑像素计，缩放时点标记保持大小。Polygon 的内环保留为空洞。离线工程可使用本地平面坐标。

用 `hmi_runtime_status` 查看 `map.loaded`、`map.primitiveCount`、`map.style`、`map.zoom` 和 `map.centerX/centerY`。运行截图用于核对颜色、区域轮廓和点的位置。Polygon 的 `coordinates` 是环数组，例如 `[[[0,0],[100,0],[100,100],[0,0]]]`。

`initialZoom/minZoom/maxZoom` 是相对完整适配视图的倍数，1 表示适配。运行端鼠标滚轮缩放，按住左键平移，分别受 `zoomEnabled` 和 `panEnabled` 控制。交互仿真用 `map-zoom-in`、`map-zoom-out` 和 `map-pan`，平移需要地图视口内四个归一化坐标 `fromX/fromY/toX/toY`。可在 `expect.widgets[].map.zoom` 核对缩放，平移前后比较实际地图中心。该控件支持本地矢量资源和基本显示交互。

## 溯源

- runtime `src/widget_factory/controls/datetime_controls.cpp`：`dateControlModeFromType/defaultDisplayFormatForMode/defaultDateTimeForMode/dateTimeFromWidgetValue`。
- runtime `src/runtime/runtime_lua_util.cpp`：date 输入与 calendar 的 `set/get` 真实值分支、显示格式解析及 ISO 回读。
- runtime `src/widget_factory/controls/time_gauge_control.cpp::CTimeGaugeControl::paintEvent`。
- runtime `src/widget_factory/controls/gauge_control.cpp`：时钟与 numeric-datetime-indicator 分支。
- Qt时钟库 `BCGPQtCompat.h::COleDateTime::GetCurrentTime`、`BCGPAnalogClock.cpp::OnGetClockTime`、`BCGPNumericIndicatorImpl.cpp::CBCGPDigitalClock::OnGetClockTime`：UTC基准及偏移；以上为当前配套实现，不是所有平台承诺。
- runtime `src/widget_factory/controls/placeholder_control.cpp`：`runtimeViewerSource/resolvedViewerUrl/CWebViewerControl/CVectorViewerControl::loadDxf`。
- runtime `src/widget_factory/controls/pdf_control.cpp`：构造、`loadPath/showPage/changeZoom`；`mupdf_document.cpp` 文档封装。
