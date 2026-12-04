# 图库参数含义与相互关系

先读 [选图流程](picture-selection.md)。本表解释当前导出注册参数出现的全部参数名，具体类型/默认/支持枚举仍按所选条目的 parameters 与 preset；同名键在不同图库族的作用可能不同，不能全控件批量套用。

## 状态、颜色、按钮样式

| 字段 | 含义与使用约束 |
|---|---|
| state | 图库绘制状态，不等于现场运行状态；可能是数字字符串，也可能是 normal 等名称。使用真实状态的 pic_options，不能统一改为布尔 |
| color | 图形着色覆盖；`-1`/空值可能表示保留内置色。不同SVG是否响应由该资源实现决定，不能认为它会改掉所有节点/渐变 |
| value | 图库族相关：常见是状态值；容器是连续液位比例。先识别图族再解释，不能一律当开关 |
| fillColor / borderColor | 参数化按钮/指示样式的填充和边界颜色，与通用控件backgroundColor不同；是否支持空值/自动色按该项默认 |
| text | 参数化图中的文字，不是所有SVG内文字都可由此替换；另有控件text时要区分谁实际绘制 |
| shape | 该注册样式中的形状变体，复制条目枚举，不把另一个族的shape名字放过来 |
| type | 该注册族的类型分支；不是页面widgetType，也不是点位dataType |
| variant | 同一族内部视觉变体；必须采用对应条目枚举，不能等同PLC状态序号 |

## 几何图形

| 字段 | 含义、单位、关联 |
|---|---|
| stroke_color | 轮廓/线的颜色；不同于整个控件边框 |
| stroke_width | 笔宽，绘制坐标单位随控件缩放；注册范围提示通常1..12，不是0..1归一化厚度 |
| stroke_style | solid实线、dash虚线、dot点线、dash_dot点划线；实际支持集合按条目 |
| fill_enabled | 是否填充闭合图形；false时改变fill_color不会出现实体填色。注册常为字符串"true"/"false" |
| fill_color | 填充颜色，仅在图形支持填充且fill_enabled启用时有效 |
| points | 归一化几何点字符串`x:y;x:y`，不是JSON坐标数组；相对于图形绘制矩形。折线/贝塞尔等点数和意义不同 |
| rotation | 图形旋转角，单位度；并非动画rotation绑定。部分按包围盒决定几何的基础形状会被规范化为0 |
| start_arrow / end_arrow | 起点/终点箭头；none、triangle、open_triangle、diamond、circle、bar等以条目为准。非线形图不一定支持 |
| arrow_length / arrow_width | 箭头长度/宽度，绘图坐标单位；要与stroke_width和短线长度协调，避免箭头遮住线段 |
| start_angle / span_angle | 圆弧/扇形/饼形的起始角与扫过角，单位度，符号影响方向；points可能决定几何基准 |
| corner_radius | 圆角比例参数，注册提示通常0.02..0.45；不是页面绝对像素半径 |
| chamfer_size | 倒角比例参数，与显式points有优先关系 |
| side_count | 正多边形边数，取整数，注册提示通常3..16 |
| point_count | 星形顶点数，取整数；与side_count不是同一字段 |
| inner_radius_ratio | 星形/环形内外半径比例；越大内空区域/星形内凹半径越大，不是线宽 |

参数驱动形状（倒角矩形、多边形、星形、环形）如果仍带显式 points，绘制器可能优先用点表，导致改边数/半径“无效”。使用这类参数时采用真实 preset 中已规范化的 points 处理，不把原始参数注册的示例点表强行补回去。反过来，用户手工绘制的点表应保留。

## 容器/液位图形

| 字段 | 含义、单位、关联 |
|---|---|
| liquidColor | 液体颜色；不改变金属壳体颜色 |
| shellColor | 壳体底色，实际高光阴影由绘制器派生 |
| phase | 波面相位参数，只有推进值才产生动画；静态配置不会自动让液体运动 |
| showAccessories | 是否显示附件，注册值为字符串"true"/"false"；附件存在与否取决于该容器模板 |
| showTop | 是否显示可隐藏的顶部盖/接缝；某种容器没有此结构时效果可能不明显 |
| wallThickness | 壳体归一化壁厚，图库原值例如0.022；控件container的百分数属性可能是2.2，不能重复乘100 |
| value（容器） | 图库比例常为0..1，container控件用value/maximum映射；例如45/100代表45%液位，不是第45张状态图 |

容器顶层 value/maximum、相应图库 pic_options.value 的尺度由保存/运行器转换连接。新增以真实控件preset为起点，修改控件层值；直接调用图库预览时才使用图库比例。`imageStates[].value` 仍是选图状态标识，不能用它替代液位值。

## 元数据不是万能校验器

parameters.options 既可能是真枚举，也可能是`"0.010..0.050"`这样的范围提示文本。范围提示不能作为单个有效值写入工程。当前 `buildConfiguredPreset` 对非空options做精确字符串集合判断，部分数值范围参数经这个辅助入口会被拒绝；离线编辑要按真实保存/绘制路径使用数值并做原生验证，不能从“辅助接口拒绝”推断产品没有该能力。

保留 preset 的类型。注册字符串"true"不是通用JSON布尔要求；可配置值通过对应族的读取规则解释。不要跨族复制整个pic_options，也不要只修改顶层color却留下状态内部旧color，导致状态切换恢复原色。

依据：`src/common/CommonPictureCatalog.cpp::buildConfiguredPreset/buildReplacementPropertyChanges/normalizeShapeOptions/resolvedStateOptions`；图库依赖 `draw_meta/fulldraw/src/tn_static_button_draw.cpp` 中 queryShapePicParamsInternal、drawShapePicInternal、queryContainerPicParamsInternal 与 drawContainerPicInternal。维护源码与部署DLL版本可能不同，以打包目录、实际预览及原生验证共同判断。
