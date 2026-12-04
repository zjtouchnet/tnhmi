# 字体、外观与尺寸的语义

适用：使用共享文本样式的 `label/edit/button` 等。表格的 `headerTextStyle/bodyTextStyle`、图表的轴/标签字体由专用路径解释，不假定所有键共用一个实现。

## 文本样式

| 路径 | 含义和组合规则 |
|---|---|
| `textStyle.size`、`textStyle.unit` | 正数字号；unit 为 `px` 时是像素字号，否则是 point 字号，省略 unit 也不是 px。不要把控件高度直接当字号。不同 DPI 的物理显示需实际检查。 |
| `textStyle.bold/italic/underline/strikeOut` | 四个独立布尔效果，不是枚举。斜体会改变字形外伸；文本容器仍受自己的可绘制矩形限制。 |
| `textStyle.color` | 文本前景色；不改变控件背景。使用 `#RRGGBB` 或当前颜色解析支持的字符串，别把 CSS class 名写入。 |
| `textAlign` | `left/right/center/justify`。作用于控件内文本，不改变控件顶层 x，不是整个控件的页面定位。 |
| `verticalAlign` | `top/bottom/middle`，`center` 也作为垂直居中。 |
| `textStyle.textAlign/verticalAlign` | 共享对齐函数的备选值：非空顶层 `props.textAlign/verticalAlign` 优先。只改 textStyle 里的对齐，可能仍被顶层旧值覆盖。 |
| `textStyle.family` | 能保存，但共享 `fontFromWidget` 当前显式使用应用字体族，没有按此字段切换族；size 和四个样式仍会应用。不要承诺指定 family 一定在运行时生效。专用控件可有自己的字体处理。 |

未知对齐值走控件自身 fallback，不报错不代表识别。`"right-align"` 不是 `"right"`。

正确：在共享对齐入口设置右对齐，指定字号单位；同时给 widget 顶层合理的宽高，例如宽 180、高 36。实际宽度仍根据最长文本和字体校验。

```json
{
  "text": "系统压力",
  "textAlign": "right",
  "verticalAlign": "middle",
  "textStyle": {"size": 16, "unit": "px", "italic": true, "color": "#1F2329"}
}
```

错误：`{"fontSize":16,"italic":true,"align":"right"}` 把共享文本字段写到未消费的位置；或保留 `textAlign:"left"` 只改 `textStyle.textAlign:"right"`，结果依旧左对齐。

## 外观不是布局

`backgroundColor` 是控件绘制区域的底色；`borderColor` 是边线；有该能力的控件还用 `borderWidth` 控制线宽、`borderRadius` 控制圆角、`borderLineStyle` 控制笔型。普通按钮线型支持 `solid/dot/dash/dashdot/dashdotdot`，未知值回到实线。`edit.showBorder` 是输入框是否绘制边框的开关，不要把按钮/形状所有属性机械复制给 edit。

顶层 `width/height/x/y` 是页面逻辑坐标的几何信息，`props` 里的文本与边线都不会自动扩大它。按钮内部还需扣除边线和图文间距。把高 23 的默认按钮写成 28 point 字体不保证完整显示。

正确：保留控件默认属性，只覆盖适用于按钮的底色、边线和圆角。

```json
{
  "backgroundColor": "#FFFFFF",
  "borderColor": "#2563EB",
  "borderWidth": 1,
  "borderRadius": 4,
  "borderLineStyle": "solid",
  "textStyle": {"color": "#1E40AF"}
}
```

错误：用 `textStyle.color` 设置“白底”，文本就会变白；用 `props.width` 解决裁字不会更新 `.tui` 控件几何。

## 排查文本裁切的次序

先核对实际 widget 几何、字号单位与最长内容，再核对最终有效对齐，再检查该控件绘制区域和字体路径。右对齐不等于预留斜体外伸边距。不要通过删字符、改成错误单位或者缩放整个页面掩盖裁切；生成样例应为斜体长文本保留空间并用设计器/运行器分别验证。

## 溯源

- runtime `src/widget_factory/widget_style_utils.cpp`：`widgetAlignment`、`horizontalAlignmentFromTextAlign`、`verticalAlignmentFromTextAlign`、`fontFromWidget`。
- runtime `src/widget_factory/controls/button_control.cpp`：`buttonBorderPenStyle`、`buttonBackgroundColor`、`buttonTextColor`、`paintButtonPanel`。
- designer `src/workspace/ControlPropertiesDialog.cpp`：共享字体/外观控件创建与 `applyToItem`；实际字段默认由 `src/editor/WidgetDefaults.cpp::makeWidgetSchemaState` 提供。
