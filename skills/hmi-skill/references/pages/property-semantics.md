# 控件属性语义与模仿入口

本层回答“这个属性产生什么效果、怎样组合”，不是重复默认值。生成控件先从 `catalogs/controls/authoritative-index.json` 查到对应 `requestedType` 的默认记录，复制其 `defaultProperties`，再按本层示例覆盖。`defaultSize` 转为控件顶层 `width/height`；不要写进 `props`。完整文件契约见 [page-format.md](page-format.md)。

## 按任务选读

| 要实现的效果 | 语义文档 |
|---|---|
| 字号、斜体、对齐、背景、边框与布局大小 | [字体与外观](property-text-surface.md) |
| 输入数字、显示小数、限制范围、只读、步进 | [输入与格式](property-input.md) |
| 复选/单选、互斥、多选列表、颜色值 | [选择控件和颜色按钮](property-selection-and-color.md) |
| 矩形、圆、椭圆、线条、填充、箭头、色板 | [基础图形](property-primitives.md) |
| 多行编辑、等待条、可拖分隔条、BCG进度/开关/颜色指示器 | [专用控件](property-specialized-controls.md) |
| 按钮图文、状态指示、范围映射、读写区别 | [按钮与状态](property-buttons-state.md) |
| 表头、列字段、编辑策略、行数据与多选 | [表格](property-grid.md) |
| 多曲线、轴范围、历史窗口、仪表刻度与指针 | [图表和仪表](property-charts-gauges.md) |
| 标签页、模板列表、网格卡片、页面实例生命周期 | [页面容器](property-page-containers.md) |
| 日期、时钟、时间区间、web/PDF/CAD实际支持边界 | [时间与查看器](property-time-resources.md) |
| SVG内联、图片动画、位灯/字灯图片分支 | [SVG与图片状态](property-svg-state-media.md) |
| 条码、数码管、进度比例、温度阈值 | [数值指示](property-numeric-indicators.md) |
| 树、工具条、Dock、面包屑、语法编辑器 | [导航与代码编辑](property-navigation-editor.md) |

按 canonical 控件逐项查 [74类型语义覆盖表](property-coverage.md)，可识别哪些已有专属解释、哪些只解释通用属性、哪些仍存在实现限制。专属解释不等于全部字段和组合都已验证。

这里的 JSON 块是可解析的 `props` 覆盖片段，不是完整控件，也不是 JSON Merge Patch 协议：合并嵌套对象时保留未涉及默认项，数组则按完整数组替换。例如替换 `columns` 后必须保留全部需要的列。没有设备绑定的例子只用于静态学习，不会证明 PLC 采集或写入正确。

## 字段解释的证据层级

1. `authoritative/` 是当前源码生成的精确默认；`fields/` 提供路径组件和类型。默认未出现不等于属性不支持。
2. 本层解释已交叉核对的高频字段、组合和失败模式。它没有宣称 102 份默认中每个字段均已有逐项人工语义。
3. 未列字段查 `catalogs/field-evidence/` 的属性面板读写和 `catalogs/source-contracts/` 对应运行时快照。属性面板提供输入不等于每个平台都有相同执行效果。平台差异还须看能力目录。
4. 修改语义、枚举或别名要以包版本对应的证据为准；保留旧工程未知字段，不“清理”成默认字段白名单。

特别注意：`"bcg.commandKey"`、`"chart.series"`、`"axis.y.min"` 是一个 JSON 键。`textStyle`、`legend`、`comboButton.indicator` 则是真实对象层级（最后一个在文字中表示两个对象，不表示字面键）。判断依据是 `fields` 的 `pathComponents`，不是看键名有没有点。

## 学习与验收边界

每族均提供正确配置和反例，先验证其表达的状态、数据或布局关系，再复制到完整工程。静态检查证明结构和引用；设计器加载/渲染证明当前默认或示例能被该版本读取。默认控件全集 fixture 的原生通过不能扩张成全部属性组合、真实实时数据、交互动作和硬件平台通过。
