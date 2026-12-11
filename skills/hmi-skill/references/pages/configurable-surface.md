# 全控件配置表面：分层入口

本页是设计器可配置表面的路由，不以一个简版 JSON 覆盖全部字段。读取顺序为：`catalogs/controls/authoritative-index.json` → 每项 defaults/fields → 下面的共通分类 → `catalogs/field-evidence/index.json` 中专属面板 → `catalogs/source-contracts/index.json` 中对应源码契约快照。fields 的 pathComponents 数组区分真实嵌套与带点键；field-evidence 是源码检索索引，不是允许字段白名单。源码快照是离线包的数据文件，可直接查阅，不要求安装设计器或取得仓库。

`PlatformCapabilityCatalog::widgetSchema` 基于默认值推导基础字段并补充部分约束；空默认数组无法完整推导元素字段，动态面板和专项编辑器也可能添加默认值中不存在的字段。最终应以面板保存函数及运行器读取共同确认，不能将未知字段自动判错后删除。

字段全路径与实际 JSON 键必须区分。`props["bcg.commandKey"]`、`props["chart.title"]`、`props["chart.series"]`、`props["target.ref"]` 和 `props["pipe.type"]` 是实际带点字符串键，禁止通用 split('.') 展开为对象。`props.textStyle.color` 表示先进入 textStyle 对象再访问 color，只有真实结构证明它是对象时才展开。

## 共通配置层

| 分类 | 落盘位置/字段 | 详细入口和源码保存依据 |
|---|---|---|
| 身份、位置、尺寸、层次 | widgetId/displayName/x/y/z/width/height/group_id | [page-format](page-format.md)、[layout](layout-and-groups.md)；CommonOtherPropertiesPage、ProjectStorage |
| 静态状态 | 顶层 visible/enabled/locked/readOnly | WidgetRenderState、CommonOtherPropertiesPage::applyToItem |
| 字体与排版 | props.textStyle、各类型 textAlign/verticalAlign、表格 bodyTextStyle/headerTextStyle | [text](text-and-translation.md)；ControlPropertiesDialog::applyToItem/saveChartUi |
| 颜色、填充、边框 | backgroundColor/borderColor，或 border/fill；图库 pic_options | [basic](controls-basic.md)、[pictures](pictures.md)；buildGeneralTab/buildFulldrawShapeParamEditors |
| 当前内容/值 | text/value/items/rows/nodes/columns 及类型特定字段 | [data](controls-data.md)；buildContentTab/buildDataTab/专项页 |
| 读值/格式/地址 | readDevice、值源及类型/长度/表达式 | 技能绑定分类；DataBindingPropertyPage、saveEditDataBindingPage |
| 写值/位操作 | writeDevice、useDiffAddress 及 bit/multi-bit 专项配置 | 技能绑定/交互分类；WriteBindingPropertyPage、BitWriteBindingPropertyPage、MultiBitWriteBindingPropertyPage |
| 事件/动作 | props.interactions；functionKey/comboButton 为专项结构 | 技能交互分类；InteractionEventPropertyPage、InteractionRegistry |
| 页面导航 | target.type/target.ref/target.openMode、专项页面承载结构 | 技能交互及项目引用分类；ControlPropertiesDialog/运行器 action executor |
| 动画 | props.animations 对象 | [animations](animations.md)；animation_config_serializer 和 animation_capability_registry |
| 操作安全 | props.rightLevel、props.security | [security](security.md)；CommonSecurityPropertiesPage::applyToState |
| 图片/图标/状态 | imageSource/imageStates/iconSource/pic_options 及各专属字段 | [pictures](pictures.md)；HmiPictureSelectDialog/CommonPictureCatalog |
| 多语言 | 页面根 lang_tr；翻译适用的内容键 | [text](text-and-translation.md)；PageTranslationStorage |
| 页面入口和生命周期 | 页面根 lifecycle、launcherVisible/Icon/Order、同名 Lua | [lifecycle](lifecycle.md)、[page-format](page-format.md) |

## 专属面板路由

下表的一般控件函数在 `src/workspace/ControlPropertiesDialog.cpp`，或由它实例化的独立属性页。BCG 命令另由 `src/workspace/bcg_chart_gauge/BCGPropertyDialogRouter.cpp` 优先识别 props["bcg.commandKey"] 并转到独立图表/仪表对话框，不能只读通用 ControlPropertiesDialog。完整真实类型列表由 catalogs 层提供，表中按实际面板路由组织。

| 类型/类型族 | 可配置子面板 | 专属保存/构造入口 |
|---|---|---|
| label | 文字、字体、对齐、外观、读绑定、动画、安全、事件、其他 | buildGeneralTab/buildContentTab；label 不建通用 Data 页 |
| edit / mult_edit | 输入内容、格式、位数/小数、输入范围、只读、多行、读写地址 | buildEditTab、saveEditDataBindingPage、saveEditWriteBindingPage |
| sci_edit | 常规、文本、语言、语法风格、缩进、自动完成 | buildSciEditGeneralTab/buildSciEditContentTab/buildSciEditSyntaxStyleTab |
| bit_lamp | 状态、图片/矢量外观、值源 | buildBitLampGeneralTab/buildBitLampAttributeTab |
| word_lamp / multi_state_switch | 字状态/状态范围、图片外观、读写配置 | buildWordLampGeneralTab/buildWordLampAttributeTab 及实际类型分支 |
| set_bit / set_word | 位/字操作、状态外观、写绑定 | buildSetBitGeneralTab、buildSetBitAttributeTab/buildSetWordAttributeTab |
| checkbox / radiobutton | 文字、选中状态、互斥组/三态 | buildCheckboxGeneralTab/buildRadioButtonGeneralTab |
| switch / toggle_switch | 状态、颜色、开关文字 | buildSwitchGeneralTab 或对应普通类型默认分支 |
| combobox / listbox | 选项、当前选择、多选、箭头、字体 | buildComboBoxGeneralTab/buildListBoxGeneralTab |
| ui_list / list_view | 模板页面、标题模板、行数据、布局、分页、间距/选中色 | buildTemplateListGeneralTab |
| group | 框标题及样式 | buildGroupGeneralTab |
| tab | 页项目、页面参数、当前项、页签显示/单活动页 | buildTabGeneralTab、loadTabValueEntries/loadTabParameterEntries |
| toolbar | 按钮数组、图标、布局、文字、边界线 | buildToolbarGeneralTab |
| dock | 项目、图标、方向、悬浮放大、指示器、跳动 | buildDockGeneralTab |
| spliter | 分栏内容、方向、尺寸 | buildSpliterGeneralTab |
| calendar / date | 选定日期、类型/打开默认值、日期显示 | buildCalendarGeneralTab/buildDateGeneralTab |
| barcode | 编码种类、内容、文字与类型显示 | buildBarcodeGeneralTab |
| pro_h / pro_v / prograss | 范围、值、方向、百分数、颜色/单位 | buildProHGeneralTab/buildProVGeneralTab 或类型普通分支 |
| thermo / time-gauge | 量程、刻度、显示和专属默认参数 | buildGeneralTab/defaultProps 及运行器具体 builder |
| container | 液位、最大值、壳体、颜色、厚度、图库属性 | buildContainerGeneralTab/buildBitLampAttributeTab |
| color_button / color_brush | 调色板、自定义颜色；画刷填充 | buildColorButtonGeneralTab/buildGeneralTab |
| lcd | 显示值、数字样式/字体 | buildLcdGeneralTab |
| web / pdf / cad | URL/资源源、PDF 工具栏 | buildWebGeneralTab/buildPdfGeneralTab/buildCadGeneralTab |
| gant | 任务、依赖、时间范围、尺度、样式 | buildGantGeneralTab |
| slider | 范围、当前值 | buildSliderGeneralTab |
| tree | 常规外观、图标、节点内容 | buildTreeGeneralTab/buildTreeContentTab |
| breadcrumb | 节点、分隔符、导航内容 | buildBreadcrumbGeneralTab |
| pipe | 管型、方向、厚度、连接、流动；`pipeh`/`pipev` 仅识别旧工程并必须迁移为 pipe | buildPipeGeneralTab/buildImportedWaterPipeGeneralTab |
| line_wait | 连续线性进度条的高亮色、未完成色 | buildLineWaitGeneralTab |
| event_view | 行数、排序、对象、确认方式、命令条 | buildEventViewGeneralTab |
| state_timeline / event_timeline / mileston | 时间线/事件/里程碑专项参数 | buildTimelineGeneralTab、TimelinePropertiesWidget::properties |
| recipe_view | 配方选择、操作按钮、表格外观与列 | buildRecipeViewGeneralTab/buildGridGeneralTab/buildGridColumnsTab |
| grid | 常规、列、右键菜单、绑定、静态数据 | buildGridGeneralTab/buildGridColumnsTab/buildGridContextMenuTab/buildGridDataBindingTab/buildGridDataTab |
| combo_button | 指示与动作链、执行策略、安全、图片、文字 | ComboButtonPropertyPage、buildComboButtonGeneralTab/buildFunctionKeyLabelTab |
| function_key | 系统功能/页面操作、图片、文字 | buildFunctionKeyGeneralTab/buildBitLampAttributeTab/buildFunctionKeyLabelTab |
| svg | SVG 内容、颜色节点、图片源 | buildSvgGeneralTab |
| picture | 图片库/状态/属性 | buildBitLampAttributeTab（实际 picture 路由） |
| rect / ellipse / circle / line / shape | 几何形状、填充、边框、矢量专属参数 | buildGeneralTab/buildShapeGeneralTab/buildFulldrawShapeParamEditors |
| sync_plc | PLC传送参数与按钮外观 | SyncPlcPropertyPage、buildSyncPlcGeneralTab/buildButtonGeneralTab |
| timer | 定时器输入、输出、测量、预置和复位 | TimerPropertyPage、buildTimerGeneralTab |
| button | 文字、图片、外观、操作 | buildButtonGeneralTab |
| 普通 chart | 通用图表、类型/系列/坐标/图例、数据 | buildChartGeneralTab/buildChartDataTab/saveChartUi |
| BCG 图表命令 | 常规、坐标轴、交互、数据、数据表、实时绑定 | BCGChartPropertyDialog::buildGeneralPage/buildAxisPage/buildInteractionPage/buildDataPage/buildDataTablePage/buildRealtimeBindingPage/applyToItem |
| BCG 仪表命令 | 量程、指针、刻度、状态、外观、数据、读写绑定 | BCGGaugePropertyDialog::buildGeneralPage/buildDataPage/buildBindingPages/applyToItem；BCGChartGaugeCatalog 默认参数 |

动作页不是所有控件都有：`ActionEventPropertyPage::supportsWidgetType` 和 supportedTriggersForWidgetType 决定事件。组合按钮和功能键有独立事件逻辑，不能额外复制普通事件导致重复。动画也按能力表启用，不能仅因为 props 支持对象就给所有控件添加动画。

## 新字段查证流程

若需求在简版 schema 中找不到，先查包内源契约的该面板构造和 `applyToItem` 保存，再查独立编辑器 `properties/config/props/toVariantMap`，最后查运行器真实读取。记录字段全路径、类型、默认值、枚举、启用条件、引用对象和验证方式后再写工程。仅发现一个 UI 标签而未找到保存字段不能据此发明字段。

## 源码依据

- `src/ai/PlatformCapabilityCatalog.cpp`：`widgetTypes`、`widgetSchema`、`schemaFor`、`enrichPropertySchema`。
- `src/workspace/ControlPropertiesDialog.cpp`：`buildUi`、`applyToItem`、`saveChartUi` 与上表构造入口。
- `src/workspace/CommonOtherPropertiesPage.cpp`、`CommonSecurityPropertiesPage.cpp`。
- `src/workspace/animation/animation_capability_registry.cpp`。
- `src/workspace/ActionEventPropertyPage.cpp`、`InteractionEventPropertyPage.cpp`。
- `src/workspace/bcg_chart_gauge/BCGPropertyDialogRouter.cpp`、`BCGChartPropertyDialog.cpp`、`BCGGaugePropertyDialog.cpp`。
