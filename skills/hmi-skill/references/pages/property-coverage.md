# 75 个 canonical 控件的语义覆盖账本

基线来自包内 `catalogs/widget-types.json.types`；这里每个类型恰好一行。103 份 authoritative 是 canonical 类型加 BCG 命令请求的精确默认，不等于103个独立控件。BCG 命令变体从 chart 对应语义及其专用默认继续展开。

状态定义：**专属部分**＝已经解释本类型的实质字段/单位/关系，但不宣称全部字段穷尽；**专题路由**＝已有对应功能文档，本账本不把它升级为每字段语义完备；**仅通用**＝本轮只保证通用外观/身份/默认入口，专属字段语义尚不足；**实现限制**＝已发现保存字段或类型名称不能推导实际能力。没有任何一行表示全平台、全组合和真实设备已验证。

| canonical 类型 | 当前语义入口 | 状态 / 未完成边界 |
|---|---|---|
| `analog-clock` | [时间](property-time-resources.md) | 专属部分；时区基准和全部时钟样式未实测 |
| `barcode` | [数值指示](property-numeric-indicators.md) | 专属部分；各码制输入限制及扫码需验证 |
| `bit_lamp` | [图片状态](property-svg-state-media.md) | 专属部分；全部图形与闪烁组合未实测 |
| `breadcrumb` | [导航](property-navigation-editor.md) | 实现限制；target不自动导航 |
| `button` | [按钮](property-buttons-state.md) | 专属部分；写算法另见动作专题 |
| `cad` | [查看器](property-time-resources.md) | 实现限制；仅确认DXF LINE/CIRCLE |
| `calendar` | [时间](property-time-resources.md) | 专属部分；月份兼容输入边界未全测 |
| `chart` | [图表](property-charts-gauges.md) | 专属部分；BCG各命令专属公式/枚举未全解释 |
| `checkbox` | [选择控件](property-selection-and-color.md) | 实现限制；默认保存indeterminate而当前运行器启用三态读取tristate |
| `circle` | [基础图形](property-primitives.md) | 专属部分；全部动态样式组合未逐项实测 |
| `circular-gauge` | [仪表](property-charts-gauges.md) | 专属部分；全部指针/范围样式未穷尽 |
| `circular-progress-indicator` | [专用控件](property-specialized-controls.md) | 专属部分；确定进度、marquee、形状和字面点键已说明，组合效果仍需渲染验证 |
| `color-indicator` | [专用控件](property-specialized-controls.md) | 专属部分；形状、颜色、透明度和闪烁已说明，业务状态映射不自动产生 |
| `color_brush` | [基础图形](property-primitives.md) | 实现限制；完整fill对象绘制填充预览，不读取colors/value，没有内置取色交互 |
| `color_button` | [选择控件](property-selection-and-color.md) | 专属部分；PLC颜色整数编码仍需目标协议确认 |
| `combo_button` | [按钮状态](property-buttons-state.md) | 专属部分；动作序列另见logic |
| `combobox` | [选择控件](property-selection-and-color.md) | 专属部分；数字文本值与索引冲突需实际配置验证 |
| `container` | [图片](pictures.md) | 专题路由；液位图形不是通用页面容器 |
| `date` | [时间](property-time-resources.md) | 专属部分；设备日期编码另需校验 |
| `digital-clock` | [时间](property-time-resources.md) | 专属部分；格式全枚举未逐项说明 |
| `dock` | [导航](property-navigation-editor.md) | 专属部分；水平图标布局、四边距、悬停标题与按权限过滤的选择 |
| `edit` | [输入](property-input.md) | 专属部分；表达式/类型/范围组合需验证 |
| `ellipse` | [基础图形](property-primitives.md) | 专属部分；全部旋转和动态样式组合未逐项实测 |
| `event_timeline` | [数据控件](controls-data.md) | 专题路由；时间轴专属字段需进一步语义化 |
| `event_view` | [数据控件](controls-data.md) | 专题路由；报警视图列和过滤需业务配置 |
| `function_key` | [按钮](property-buttons-state.md) | 专题路由；系统命令见logic/functions |
| `inference` | [推理与视频](property-inference-video.md) | 专属部分；Windows图片输入/不支持反馈经隔离原生验证；真实模型、结果映射与目标平台推理未验证 |
| `map_view` | [时间与资源](property-time-resources.md) | 本地 GeoJSON、配色、点标记、缩放和平移，原生默认从源码取得 |
| `gant` | [数据控件](controls-data.md) | 专题路由；区间、单元宽及编辑行为未穷尽 |
| `grid` | [表格](property-grid.md) | 专属部分；所有代理/虚拟表/导出未全测 |
| `group` | [布局](layout-and-groups.md) | 专题路由；可视分组框而非控件父子树 |
| `knob` | [仪表](property-charts-gauges.md) | 专属部分；旋钮写入及全部键鼠行为未全测 |
| `label` | [字体](property-text-surface.md) | 专属部分；文本格式及所有触发样式未穷尽 |
| `lcd` | [数值指示](property-numeric-indicators.md) | 专属部分；数码溢出/字形需实际渲染 |
| `line` | [基础图形](property-primitives.md) | 专属部分；非none箭头名称当前不区分具体形状 |
| `line_wait` | [专用控件](property-specialized-controls.md) | 实现限制；默认字段与运行时字段不对齐，且当前不是自动等待动画 |
| `linear-gauge` | [仪表](property-charts-gauges.md) | 专属部分；线性专有外观需继续查默认与面板 |
| `list_view` | [页面容器](property-page-containers.md) | 已实测模板行数据、Lua 初始化、关闭拦截和原生分页 |
| `listbox` | [选择控件](property-selection-and-color.md) | 专属部分；动态来源和全部多选组合未实测 |
| `mileston` | [数据控件](controls-data.md) | 专题路由；里程碑专属数据行为未穷尽 |
| `mult_edit` | [专用控件](property-specialized-controls.md) | 专属部分；多行、替换/旧版追加、只读与写绑定优先级已说明 |
| `multi_state_switch` | [图片状态](property-svg-state-media.md) | 专属部分；写算法及资源状态需联合验证 |
| `numeric-datetime-indicator` | [时间](property-time-resources.md) | 专属部分；数值日期非Unix秒 |
| `numeric-indicator` | [数值指示](property-numeric-indicators.md) | 专属部分；全部状态/格式枚举未穷尽 |
| `pdf` | [查看器](property-time-resources.md) | 实现限制；本地文件/运行器依赖边界 |
| `picture` | [图片状态](property-svg-state-media.md) | 专属部分；图库内部参数走资源专题 |
| `pipe` | [管网](pipes.md) | 专题路由；独立拓扑与流动设置 |
| `pro_h` | [数值指示](property-numeric-indicators.md) | 专属部分；整数范围与百分比关系已解释 |
| `pro_v` | [数值指示](property-numeric-indicators.md) | 专属部分；纵向具体文本渲染需验证 |
| `prograss` | [数值指示](property-numeric-indicators.md) | 专属部分；保留真实拼写与整数范围 |
| `radiobutton` | [选择控件](property-selection-and-color.md) | 专属部分；真实PLC写入和失败回退未实测 |
| `recipe_view` | [配方](../logic/recipes.md) | 专题路由；配方数据与持久化需业务验证 |
| `rect` | [基础图形](property-primitives.md) | 专属部分；全部旋转/圆角/填充组合未逐项实测 |
| `sci_edit` | [代码编辑](property-navigation-editor.md) | 专属部分；全部lexer样式ID未逐项说明 |
| `set_bit` | [按钮](property-buttons-state.md) | 专题路由；写算法/松开/失败逻辑另需验证 |
| `set_word` | [按钮](property-buttons-state.md) | 专题路由；整数操作/越界策略另需验证 |
| `shape` | [图片](pictures.md) | 专题路由；图形资源参数由图库维护 |
| `slider` | [数值指示](property-numeric-indicators.md) | 专属部分；只读/整数步长，写目标另需验证 |
| `spliter` | [专用控件](property-specialized-controls.md) | 专属部分；历史拼写、方向、同级目标与运行时拖动已说明 |
| `state_timeline` | [数据控件](controls-data.md) | 专题路由；状态区间和时间编码需补充 |
| `svg` | [SVG](property-svg-state-media.md) | 专属部分；不是浏览器脚本执行器 |
| `switch` | [图片状态](property-svg-state-media.md) | 专属部分；二态外观，不等于设备写成功 |
| `switch-gauge` | [专用控件](property-specialized-controls.md) | 专属部分；开关样式、只读回显、位写目的地和即时写入算法，目标设备反馈需实测 |
| `sync_plc` | [交互](../logic/interactions.md) | 专题路由；传送任务实际配置与设备需验证 |
| `tab` | [页面容器](property-page-containers.md) | 专属部分；单活动页销毁影响已解释 |
| `thermo` | [数值指示](property-numeric-indicators.md) | 专属部分；阈值仅视觉，不自动产生报警记录 |
| `time-gauge` | [时间](property-time-resources.md) | 专属部分；数值区间与小时区间分开 |
| `timer` | [定时器](../logic/timers.md) | 专题路由；非普通可见动画控件 |
| `toggle_switch` | [图片状态](property-svg-state-media.md) | 专属部分；与switch共用创建路径 |
| `toolbar` | [导航](property-navigation-editor.md) | 专属部分；标题不是自动系统命令 |
| `tree` | [导航](property-navigation-editor.md) | 专属部分；稳定ID与运行时row区别已解释 |
| `ui_list` | [页面容器](property-page-containers.md) | 专属部分；模板数据不自动绑定同名控件 |
| `video` | [推理与视频](property-inference-video.md) | 专属部分；隔离原生本地文件解码帧/播放控制已验证；普通桌面合成、流和摄像头播放未验证 |
| `web` | [查看器](property-time-resources.md) | 实现限制；QTextBrowser不是现代JS浏览器 |
| `word_lamp` | [图片状态](property-svg-state-media.md) | 实现限制；图片/回退显示映射不等效 |

维护者补充一族时同步这一行的状态与实际证据，不以“catalog有字段”替代语义解释。旧66份schema缺项也不能成为删除类型或合并近似类型的理由。

同一账本的机器可读版本位于 [semantic-coverage.json](../../catalogs/controls/semantic-coverage.json)，供 `scripts/catalog.py controls show` 返回。机器状态同样只是解释深度，不能提升为运行验收结果。
