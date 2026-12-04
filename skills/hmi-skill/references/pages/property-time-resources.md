# 时间控件与文档查看控件

## date、calendar 与时钟

`date.type` 是 `date/time/datetime` 三种输入模式；未知值按 date。对应缺省 `displayFormat` 为 `yyyy-MM-dd`、`HH:mm:ss`、`yyyy-MM-dd HH:mm:ss`（Qt 时间格式，不是 strftime `%Y`）。`selectedDate/currentText/value` 是初始化或运行值；保存的有效日期优先于 `defaultOpenValue`。若希望每次打开取当天，不要留下一个固定 selectedDate 覆盖动态缺省。

`defaultOpenValue` 的 todayStart/todayEnd 是本地当天 00:00:00/23:59:59，currentTime 是当前本地时间；yesterdayStart/yesterdayEnd、twoDaysAgoStart/twoDaysAgoEnd 等是相对日界。它不是 PLC 时钟同步命令。`showWeekNumbers` 控制日期选择器周数列，不改变星期开始日或日期编码。

```json
{"type":"datetime","displayFormat":"yyyy-MM-dd HH:mm:ss","selectedDate":"2026-09-12 08:30:00","currentText":"2026-09-12 08:30:00","showWeekNumbers":false}
```

正确：固定演示日期用一致的 selectedDate 和显示格式。错误：给 date.type 写 `calendar`，或者把显示格式写 `%Y-%m-%d`。calendar 是独立月历控件，不是 date 的类型枚举。calendar 的 currentMonth 等兼容字段可以保存，但实际创建也通过日期解析设置选中日期；不要只凭 `yyyy-MM` 字符串推断每天都可准确选中。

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

```json
{"value":46313.354166666664,"dateTimeStyle":"datetime","dateFormat":"yearMonthDay","dateParts":"yearMonthDay","yearDigits":"4","dateSeparator":"slash","timeFormat":"24","timeParts":"hoursMinutesSeconds","timeSeparator":"colon","hourLeadingZeros":"enable","markerPosition":"none"}
```

上例显示完整年月日与24小时时分秒；改成`timedate`只改变先后顺序，不改变OLE值。`dateParts/timeParts`决定显示组成，布局要留足完整内容；无显式cells时运行器按组成估算，已有cells不能因默认快照未带此项就删除。对年份/午夜/下午分别核对实际数字和分隔符，不能只看原始数值或标签。

按钮用`ui:set`传数值字符串更新，`ui:get`回读原始值字符串，**不是格式化后的日期时间**。numeric-indicator同样回读原始压力值；`decimals=3`可以画出`0.420`，但回读仍可为`0.42`。显示精度、单位和原始值分开验证，恢复只恢复业务值，不重置新增的格式/精度。小数点与负号还需分别启用已有`drawDecimalPoint/drawSign`并看实际PNG，成功回读不证明已画出来。

## time-gauge 是区间条，不是定时任务

`minimum/maximum` 是横轴范围，`majorStep/minorStep` 是数值刻度间距（运行时整数且至少1）；`frameWidth` 是边框宽度。`scaleLabels` 按小刻度遍历的索引取文字，不是仅按主刻度序号排列。

`intervals` 是 `{start,duration,color}` 数组；未指定 start 时接上一区间结束位置，首个由 startPosition 决定。时间模式使用 `yyyy-MM-dd hh:mm:ss` 的startTime起点，interval.startTime换算成起点后的小时；duration和durationHours都以小时计。非时间模式duration与minimum/maximum同单位。区间画出部分会裁剪到条区域。

**当前实现的模式边界**：运行端通过startTime的QVariant是否有效选择时间模式，不等价于日期解析成功；非时间模式不要生成空字符串startTime来表示“无时间”。时间模式应提供真实有效的起点及正的durationHours。区间横坐标/宽度的分母使用durationHours，而刻度轴仍由minimum/maximum生成，例如相对小时轴0..8应配durationHours=8，不能一处8另一处24。scaleLabels若显示钟点，仍按minorStep索引排列，不只写主刻度的几个标签；例如minorStep=1时08至16需要9个条目。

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

## pdf 与 cad

pdf 初始化优先 `filePath`，其次 source，`showToolbar` 控制翻页/缩放/打印工具栏。运行时通过 MuPDF 文档封装打开本地文件；当前缩放和 pageIndex 是内部视图状态，不是看到成员名就可以当已支持的持久化 props。运行器有渲染能力不表示设计器必须链接或打包 MuPDF。

正确：同一文档只配置一个权威路径，避免 filePath 指向旧文件而 source 指向新文件。错误：只改 source 就认定覆盖了非空 filePath；或将 PDF 地址当自动下载任务。

cad 当前是轻量 DXF 查看：文本 DXF 解析仅确认 LINE 和 CIRCLE 实体，二维 y 轴做翻转并适配视图。**不是 DWG 阅读器，也不是完整 DXF 解析器**；块、文字、尺寸、复杂曲线、3D 不可依此宣称支持。source/filePath/address 的通用来源优先级同 web，但 CAD 加载用 QFile，并非网络下载器。

正确：提供包含已支持实体的实际 DXF 并验证图元。错误：给 .dwg 改扩展名 .dxf，或看到“viewerLoaded”便宣称工程 CAD 全兼容。

## map_view：本地 GeoJSON 矢量图

`map_view` 是当前 canonical 控件，不是 `map` 别名。技能目录已补 source-derived 默认记录（明确未执行原生 exporter），缺省尺寸按当前 `WidgetDefaults` 为200×80；旧 schema 的360×240不能当权威。页面设计按实际用途明确覆盖尺寸。

它使用与 CAD 同一轻量矢量查看器，读取本地 GeoJSON 的 FeatureCollection/Feature/geometry；支持 Point/MultiPoint、LineString/MultiLineString、Polygon/MultiPolygon。`source.mode` 是含点号的字面 key。相对 source 按应用目录解析，不自动以 `.tui` 所在目录或工程目录解析。资源应有明确部署归属，不能把测试机器绝对路径当可移植工程交付。

当前轻量查看器仍硬编码图元笔刷与标记尺寸；目录保存着的 `strokeColor/strokeWidth/fillColor/fillOpacity/pointFillColor/pointStrokeColor/pointSize` 不代表实际绘制消费它们，不能承诺修改这些字段会换色/缩放点。点标记目前为6个场景单位，不是固定6屏幕像素：输入跨度很小的经纬度时，标记可能遮住其它图元。离线测试几何可用清楚标明的本地工程坐标，不把它伪装成真实地理投影。

`viewerLoaded` 加 `viewerPrimitiveCount` 能佐证文件解析/图元建立，仍需检查文件格式与真实PNG；尤其 Polygon 的 `coordinates` 是环数组，例如 `[[[0,0],[100,0],[100,100],[0,0]]]`，缺一层数组仍是合法JSON，却不是有效多边形。当前解析器可能产生退化路径，图元计数不证明形状正确。

同样，保存着 `initialZoom/minZoom/maxZoom/zoomEnabled/panEnabled` 并不证明当前运行时实现缩放或平移；当前查看器加载/resize时 fitInView，不应生成无实际行为的“放大/拖动”按钮冒充功能。它不是联网地图瓦片、定位或 GIS 全功能引擎。这些是明确的原生能力缺口，不能通过反复改技能、硬编码成功反馈或擅自新增接口抹平。

## 溯源

- runtime `src/widget_factory/controls/datetime_controls.cpp`：`dateControlModeFromType/defaultDisplayFormatForMode/defaultDateTimeForMode/dateTimeFromWidgetValue`。
- runtime `src/runtime/runtime_lua_util.cpp`：date 输入与 calendar 的 `set/get` 真实值分支、显示格式解析及 ISO 回读。
- runtime `src/widget_factory/controls/time_gauge_control.cpp::CTimeGaugeControl::paintEvent`。
- runtime `src/widget_factory/controls/gauge_control.cpp`：时钟与 numeric-datetime-indicator 分支。
- Qt时钟库 `BCGPQtCompat.h::COleDateTime::GetCurrentTime`、`BCGPAnalogClock.cpp::OnGetClockTime`、`BCGPNumericIndicatorImpl.cpp::CBCGPDigitalClock::OnGetClockTime`：UTC基准及偏移；以上为当前配套实现，不是所有平台承诺。
- runtime `src/widget_factory/controls/placeholder_control.cpp`：`runtimeViewerSource/resolvedViewerUrl/CWebViewerControl/CVectorViewerControl::loadDxf`。
- runtime `src/widget_factory/controls/pdf_control.cpp`：构造、`loadPath/showPage/changeZoom`；`mupdf_document.cpp` 文档封装。
