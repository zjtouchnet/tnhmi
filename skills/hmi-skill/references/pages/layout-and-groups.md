# 布局、组合、层次与复制

## 坐标模型

`.tui` 的 widgets 是平面数组，`x/y` 为页面坐标，`width/height` 为控件尺寸，`z` 决定叠放。它不是 React DOM，不支持靠 JSX、CSS flex/grid 或任意 `children` 字段自动布局。可以在 AI 自己的生成脚本中算网格、对齐和分栏，但落盘时必须展开为真实几何值。

`z` 不是唯一标识，多个控件可以使用同一个值。新增控件时，不为“避免 z 重复”顺带改旧控件的 `z`；只有本轮确实要求调整叠放、或需要处理实际遮挡时才改相关层级。设计器静态导图按 `z` 稳定排序，同值保留原记录顺序；不要把这个排序细节当成跨运行控件的通用布局保证。

先确定目标页面分辨率、标题/导航/内容区域，再安排控件。批量移动一组控件应对每个成员的 `x/y` 增加相同偏移。批量缩放需要同时检查文字字号、图标、边线、表格列宽和管道厚度，不能只缩外接矩形后宣称画面已适配。

为文字留下字体倾斜和数字增长的余量；长设备名、单位和告警文本应独立考虑。实际裁切以设计器渲染验证，不以 JSON 边界检查替代。

## 三种不同的“组”

| 字段或类型 | 含义 |
|---|---|
| widget 顶层 `group_id` | 设计器多控件组合，0 表示未组合，正整数表示同组 |
| `widgetType: "group"` | 可视分组框控件，自己的位置、大小、标题与样式 |
| `widgetType: "container"` | 工业容器/液位显示，不是通用子控件布局容器 |

不要通过把控件放进某个 group 的 `children` 实现组合；序列化没有这样的通用父子树。把背景框置于较低 z，内容置于较高 z，再按需给它们相同 `group_id`。

`group` 的标题字段是 `props.text`，不是显示名或组号；默认已有文本，只改`value`不保证替换默认标题。运行时用`ui:set("record_group", "运行记录")`可同时更新标题与text，`ui:get("record_group")`回读实际标题。文本框清空不需要重置分组标题；恢复内容和标题时分别检查两个目标，不把一次写入当跨控件事务。

标题字体放在嵌套`textStyle`里，例如`{"size":16,"bold":true}`；用户要求字号/粗体须显式合并，不能因默认快照含textStyle就认为已满足。不要改其它字体成员或把字号写成控件顶层字段。`backgroundColor`、`borderColor`、`borderWidth`、`borderLineStyle`控制框内背景与边线；内容几何仍用页面坐标，保留标题条及边框内边距。修改现有页面时，一次inspect取目标字段/hash，再一次update合并标题、字体和配色，不为几个字段读整页或所有默认。

现有普通group自绘标题/外框不依赖真实子控件层次。旧`flat`可保留，但当前自绘分支没有按该值切换边框；不要仅凭Qt flat属性回读为true承诺视觉扁平化（该分支尚未单独运行验收）。需要明确的边框效果，使用已核对的边线字段，不借此改页面结构。

`group_id` 是 0～2147483647 的整数。整组复制时，复制出的组要分配工程页面内未占用的新组号；只复制一个组成员时清除它的组号。源码克隆辅助函数按“复制成员至少两个”保留组合，避免单成员幽灵组。

`locked` 是编辑保护标记；`enabled`、`visible`、`readOnly` 影响控件状态，不能用 `locked` 表示运行时权限。

## 页面承载控件

`tab`、`ui_list`、`list_view` 可以关联已有页面，属于专用运行逻辑，不是平面控件的任意嵌套机制。`ui_list/list_view` 的 `templateUiCode` 必须指向独立存在的页面。防止模板页直接或间接引用自己；运行器有重入保护，但生成器应先检查引用环。

`toolbar`、`dock` 内部项目用对应数组数据定义。工具按钮的 ID 与页面 widgetId 不同，不能用同一个位置字段替代其列表项格式。

## 精确修改与交付

1. 读取目标页面及其外部引用。
2. 以 widgetId 选中对象；文字相同不能作为唯一身份。
3. 计算新几何，保留绑定、事件、类型和组关系。
4. 检查越界、遮挡、零尺寸、重复 ID、错误组号。
5. 有设计器时渲染所有受影响页面，包括使用它的模板宿主页。

几何检查通过仅证明布局数值合理；字体替换、实际绘制边界和运行容器布局由渲染确认。

## 源码依据

- `src/document/PageWidgetRecord.h`：`PageWidgetRecord.position/zValue`。
- `src/print/PrintPageRenderer.cpp`：绘制记录按 `zValue` 稳定排序。
- `src/editor/WidgetRenderState.h`：`normalizedWidgetGroupId`、`isValidWidgetGroupId`、`remapClonedWidgetGroupIds`。
- `src/document/ProjectStorage.cpp`：`widgetRecordToJson` 的平面记录。
- `src/editor/WidgetDefaults.cpp`：`isContainerType` 与具体 `container` 工业类型的差异。
- `tn_ai_app/src/widget_factory/controls/container_controls.cpp`：`hostedPageWouldReenter`、`ScopedHostedPageBuild`、`createRowPage`。
