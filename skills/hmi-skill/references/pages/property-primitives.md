# 基础图形和色板属性语义

本页覆盖 `rect`、`ellipse`、`circle`、`line`、`color_brush`，并区分图库形状 `shape`。前五种是运行器绘制控件，不是 HTML/CSS；不要把其几何字段套到 `shape`。

## shape：使用图库真实预设

矩形布局用原生 `rect`。有图库形状需求时，先查询目标图库中的原短名，再读取 `shape` 对应的原生属性和完整预设。已知短名可用 C++ 工具 `show`，多种资源可一次 `batch`。保存时使用查询返回的原短名、状态组和 `pic_options`，保留控件顶层几何及原 ID。

仅填 `shapeStandardRef`、`shapeFamily` 或 `shapeGeometryTemplate` 不能代替当前真实图片预设；这些自造/遗留字段没有当前绘制消费者，会留下 `[picture]` 占位。运行器从编译工程的 `bs_file` 读取保存资源，不保证回退设计器安装库。因此必须先以真实短名预设让原生工程转换收集资源，再看实际运行 PNG，不能以页面 JSON 或图库查询成功代替显示验收。

## border

`border.enabled` 控制是否绘制；`color` 是颜色，`width` 是像素线宽，运行器最小按1像素处理；`opacity` 限制到0..1。`lineStyle` 支持 `solid`、`dash`、`dot`、`dashdot`、`none`，未知值回退 solid；`joinStyle` 支持 `miter/bevel/round`，`capStyle` 支持 `square/flat/round`。

若嵌套 `border` 没有 color/width，运行器才回退顶层 `borderColor/lineColor/lineWidth`。因此同时存在时以嵌套值优先，不能只改顶层旧字段后假设生效。

## fill

`fill.mode=color` 使用 `color`；`gradient` 使用 `color` 到 `color2`，`gradientType` 支持 `linear/radial/conical`；`hatch` 使用 `hatchStyle`。可识别纹理为 `dense1..dense7`、`hor`、`ver`、`cross`、`bdiag`、`fdiag`、`diagcross`，未知纹理回退实心。`fill.opacity` 同时应用到两端颜色。

rect 的 `borderRadius` 为非负像素圆角。`rotationAngle` 为角度；`rotationCenterX/Y` 为控件矩形内相对比例，缺失时0.5/0.5。ellipse 和 circle 共享绘制路径，但 circle 使用宽高中较小值保持正圆，改变控件宽高不会把它拉成椭圆。

`circle`、`ellipse` 的 `shapeText` 是设计器与运行器都绘制在中心的可见文字，不是形状类型、控件 ID 或控件名称。默认值 `circle` 只是默认标题。用户说“圆形/椭圆中间写 X”时，在原 `widget.add` 的 `properties.shapeText` 中填写 X，不额外叠加 label；文字样式使用该控件已发布的 `textStyle` 字段。只要求显示文字不等于要求修改 `displayName`，不要另开一次提交改名。

这里不能把各基础图形混为一谈：设计器的 `rect` 预览不绘标题，但运行器的 `rect` 仍会消费兼容 `shapeText`；不能据此承诺两端一致的矩形文字预览。`line` 和图库 `shape` 另有消费者，不套用上述圆形/椭圆文字规则。

## line

`geometry.startX/startY/endX/endY` 都是0..1的控件内归一化坐标，运行器会夹紧范围；不是页面像素坐标。缺失 geometry 时使用从左中点到右中点。`startArrow/endArrow` 只要非空且不等于 `none` 就绘制三角箭头；当前运行路径没有按其它名称区分多种箭头形状。箭头大小由线宽计算并限制，不能将名称当成尺寸参数。

line 不使用 fill。反向、垂直和斜线靠四个归一化端点表示，不要通过负 width/height 表示方向。

## 运行按钮修改属性

`ui:setProp`只更新已保存或Qt元属性中存在的字段，不按绘制代码的隐式缺省创建新字段。需要按钮改旋转时，先在原生props明确保存`rotationAngle:0`（JSON数字），再调用`ui:setProp(id,"rotationAngle","15",true)`并核对返回整数1、真实getProp和PNG；否则可能返回-1，画面仍是0度。不要把`if not result`当成功判定，也不要放开程序属性检查来掩盖初始配置遗漏。

上述rotationAngle是运行器兼容绘制属性，不代表设计器原生rect/ellipse/line属性页或静态预览已经提供相同旋转能力。当前运行器在固定控件视口内旋转，几何不自动扩张，外伸角会裁切；不能承诺完整图形旋转后仍全部可见，也不要靠改字段到控件顶层解决。需要完整旋转外观时先确认产品能力和实际PNG，不自行改变运行器边界语义。

## color_brush：填充预览，不是多色块数组

当前`createColorBrushControl`显示一个填充预览框和右侧箭头装饰，绘制读取完整`fill`对象（color/gradient/hatch、opacity及相关字段），不读取旧说明中的`colors`数组或单个`value`作为色块。默认fill是白色；仅新增colors仍会显示白色，这不代表图库或渲染加载失败。多色图例应使用多个实际图形/标签，不能要求color_brush把数组画成多块，也不能据右箭头声称存在取色弹窗或写绑定。

```json
{"fill":{"mode":"gradient","color":"#2563EB","color2":"#22C55E","gradientType":"linear","opacity":1,"hatchStyle":"none"}}
```

需要运行按钮改填充时，初始保存完整typed fill；`ui:setProp(id,"fill",'<完整JSON对象字符串>',true)`会按原Map类型解析，对象是完整替换，不自动深合并。保留未请求的mode/color2/gradientType/opacity/hatchStyle等成员，返回必须为1，再以真实`ui:getProp(id,"fill")`与PNG核对。不要传Lua table给这个字符串接口，不把`fill.color`当作嵌套路径。配置、脚本更新、点击选择是不同证据；当前实现未提供color_brush自身选色交互。

依据：配对运行器 `src/widget_factory/controls/shape_control_utils.h`、`line_control.cpp`、`ellipse_control.cpp`、`rect_control.cpp`、`color_brush_control.cpp`。基础绘制已由现有全控件工程渲染覆盖；全部动态属性组合和跨平台像素效果未逐项验证。
