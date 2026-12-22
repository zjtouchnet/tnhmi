# 页面生成的批量查询路径

先从需求列出本页真正需要的控件和图片。联网设计器里，设备和点位保存后切换至 `ui` 范围，用 `hmi_ui_context` 一次查询实际页面及所需字段。例如采样页：

```json
{"pageId":"home","fieldPaths":{"lcd":["value","readDevice"],"label":["text","textStyle"],"button":["text","textStyle"]}}
```

UI 上下文完整后，使用 `hmi_change_apply` 当前发布的 `widget.add` 输入合批保存。只有发布的输入缺少本轮所需的字段时，才另查 operation。页面、绑定和 Lua 保存后再校验当前工程版本。工程结构校验回执中的 `counts.widgets` 为 0 时，工程仍没有已保存的控件。

查询 `textStyle` 时，按每种控件返回的 `textAlignmentPaths` 设置对齐。对齐路径从 `widget.add.properties` 开始。标签使用 `properties.textAlign` 和 `properties.verticalAlign`，LCD 使用 `properties.textStyle.textAlign` 和 `properties.textStyle.verticalAlign`。返回空对象时保留控件的默认对齐。

离线工作时，一次查询所需控件：

```text
python scripts/catalog.py controls show-many label button lcd switch-gauge pipe picture
python scripts/catalog.py controls show-many label button lcd switch-gauge pipe picture --output <工程绝对路径>/.tn-ai/control-catalog.json
```

结果中 `defaults.widgetType/defaultProperties/defaultSize` 是实际保存格式；`semanticCoverage` 给出相应属性语义专题。控件默认值是类型依据，不是所有业务属性的穷举。只有本页需要的读写、动作、权限、状态功能再读取对应专题。几何始终写 widget 顶层 `x/y/z/width/height`；`props` 使用完整的 `defaultProperties`，保留其中 `bcg.commandKey` 等带点的字面键。

需要把大批量字段完整结果保存到工程上下文时，给 `show-many` 增加 `--output`，并确保目标父目录已存在、JSON 文件尚不存在且位于只读技能目录外。终端返回文件路径与 SHA-256。直接读取标准输出时，如有 `nextCursor`，保留已读的 `parts`，给原命令加 `--cursor <nextCursor>` 继续。

控件的原生字段允许 `textStyle.unit` 时，可以用 `"px"` 指定像素字号，例如 label 和 LCD。已有字号和单位应保留。省略单位时，20pt 在 96 DPI 下约为 26.7px，中文宽度估算需按实际单位转换。过长文案在用户没有固定相应尺寸时可增宽、拆行或分离地址信息，避免因缩小字号而难以阅读。

| 用途 | 首选 | 必须关注 |
|---|---|---|
| 固定标题、说明 | label | text/textStyle；文字在 props，不是顶层 |
| 用户操作 | button | text、标准 actions/events 和有效写目的地；外观不等于写成功 |
| 储罐、搅拌釜、料斗 | picture | 优先从 `03_容器` 选择[支持液位的 SVG](picture-data-binding.md#容器液位选型)，按图库预设和量程绑定，避免静态罐图 |
| 仪表盘、指针表、负载环 | picture | 优先系统图库 `00_常用/06_仪表盘` 的动态 SVG，核对单位、量程、value 和绘制变化。见[三表示例](../../assets/examples/svg-gauge-panel/README.md) |
| 只读工艺数值 | lcd | 设 displayStyle 为 text，背景与面板同色。 复制保存点位的完整 readBinding 到 readDevice，保留数据类型和 length。名称及单位使用相邻 label |
| 工艺参数输入 | edit | 使用有效的写目标，确认范围和读回值 |
| 物理开关、拨码与命令键 | 先查[控件选型](control-choices.md) | 按语义区分档位、独立位、方向和外观帧，读回与命令分开。指示灯仅显示 |
| 界面切换、滑块式开关（首选内置） | switch-gauge | 六种 style、value、onLabel/offLabel、drawTextLabels、switch.* 字面键；见专用控件专题 |
| 普通交互二态开关 | switch/toggle_switch | onText/offText、读写目的地；不要套用 BCG switch.* 属性 |
| 管网 | pipe | pipe.type、旋转、宽度、连接端点、流动属性；禁止 pipeh/pipev |
| 工业设备图、图标 | picture | 一次图片批量查询返回完整 preset，原始短文件名写进 imageStates |

`switch-gauge` 的默认目录写能力标志不是专用属性页能力总表；它在当前设计器走位写绑定页。状态显示设 `readOnly=true`，操作需求按 [专用控件](property-specialized-controls.md) 配置完整位写绑定并验证；不要因原始快照标志为 false 就否定 BCG 操作开关，也不能因为样式正确就报告控制成功。

普通标题、数值显示、图片、开关样式和 pipe 的默认配置，都可以从以上批量结果直接使用。只有查询结果缺少本轮必需行为、出现明确矛盾或实际检查失败，才进入源码契约专题；不要为确认已返回的默认属性再递归搜索全部 source-contracts。布局完成再一次检查/导出，不必每插入一个控件就渲染。

一页涉及多种图片时按 [批量选图](picture-search-fast-path.md) 一次查询。离线检查通过后导出整页一次并实际读取 PNG 复核，这一次页面图可以同时检查文字、图标、管道、布局。业务或视觉错误修好后只重跑受影响页面。

## 补全监控页时的占位检查

几何占位使用完整的控件矩形 `[x, y, x+width, y+height]`，不按文字长度或已填写行数缩小。表格没有数据的部分仍绘制背景和边框：在旧 `grid` 的下半部分新增另一张表，必须先缩短或移动原表，而不是把新表直接覆盖上去。图表的标题与轴标记也必须留在自己的区域内，不拿报警表覆盖图表顶部来“节约空间”。

一个区域调整时，把需要保持间距的标题、读数与单位一起检查，并合批修改几何；不要只移动文字标签却留下被管道遮挡的读数。设备图片与管道的合理搭接不等于管道可以覆盖数值显示、开关或表格。几何诊断只是排查依据，不替代实际 PNG 的文字裁切、绘制范围和视觉复核；没有图像识别证据时，不声称“看图确认无遮挡”。

## 明确约束下的视觉修复

用户明确给定的页面/控件坐标、尺寸、各列宽、文案和数值是本轮验收条件，不是可以自动优化的建议。首次生成时记录这些值；后续查看页面图、修正重叠或文字裁切时仍逐项保持。只有用户进一步授权的差量才能改变它们。

先放置用户固定的矩形，再把未固定的按钮、状态标签和说明放到剩余空间。图表标题与按钮/状态的矩形相交时，移动或调整未固定对象，而不是扩宽图表、挪动表格或改掉已固定的标题坐标。不能仅按控件用途顺序分配 y 值而忽略高度；非装饰控件的完整矩形与文字都需核对。

例如用户指定四列宽度为 `72/90/132/90` 时，最后一列标题过长也不能把 `90` 改成 `110`，更不能删列、改标题或删数据。先查询该控件实际支持的表头字体/显示属性；在用户没有固定这些属性且结果仍可读的情况下调整后重新预览。`grid` 的表头使用 `headerTextStyle`，表体专用样式使用 `bodyTextStyle`，通用 `textStyle` 只提供后者未指定时的字体回退；原生属性编辑器保存表体样式后会移除通用 `textStyle`。不要只改变被专用样式覆盖的通用字段。控件专属字段以当前 MCP schema 或对应属性资料为准。

若保持用户明确要求后依然无法展示完整可读内容，指出具体字段和受限范围，询问是否允许调整；不要报告已满足需求。最后回读本轮相关原生字段，核对精确值、控件 ID、原始数据与最新图像，避免视觉修复偷偷改变已经正确的内容。

## 新建、移动页面与常用显示控件

- 用户要新建页面、指定首页或启动页时，文件模式先看[建页与首页](../project/external-file-mode.md#建页与首页)，将 `.tui`、所需 `.lua` 和 `homePageId` 计入同一轮。单独建页默认保留原首页。仅在已选设计器专用变更通道时，在 `hmi_change_apply` 的 `changes` 中提交 `{"kind":"project.homePage.set","pageId":"实际页面ID"}`。可在建页批次中一起提交。保存后用 `hmi_workspace_inspect` 独立核对 `project.homePageId`。运行验收先检查实际首帧的页面 ID。

- 用户要把整页移到已有目录或移回页面根目录时，先查[整页换目录](../project/external-file-mode.md#整页换目录)。文件命令用 `movePage` 单独一批，核对源页、配对脚本和工程清单版本，保留文件名与 `ui_code`。改内容另分批，共用 `--request-dir`。发现手改或目标占用时停下核对。

- 新增温度、压力、设定值等只读数值读数时，默认创建原生 `lcd`，用 `displayStyle:"text"` 显示普通字体，并使用已确认的读取来源。名称和单位用相邻 `label`，文案沿用工程语言。布尔报警使用原生 `bit_lamp` 并以 `label` 标注含义，数值输入用 `edit`。用户明确指定 BCG 数码管时使用 `numeric-indicator`。详见[原生 LCD](property-numeric-indicators.md#lcd-与-numeric-indicator-不是同一个控件)。

- 显示固定日期时间时，读回数值和格式两项。用户示例里的 `/`、`-`、`.` 分别用 `dateSeparator:"slash"`、`"minus"`、`"dot"`，在预览调整时保留指定格式。数值日期指示器的七段外观可以画斜杠。详见[时钟与日期](property-time-resources.md)。

- 新建普通单行文本框、批号和名称字段时，在 `edit` 的 properties 显式设置 `dataFormat:"string"`。只填文字初值或 `contentType:"text"` 会保留原生 UINT16；配置[键盘动作](../logic/actions.md)前，先读回实际目标的格式。
