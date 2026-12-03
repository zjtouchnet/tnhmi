# 工程编写与验收

## 画面与资源

读取当前页和要改动的控件。用 `hmi_ui_context` 取得所需控件类型、属性交集和原生默认值，按返回的续读请求补齐具体字段。常见控件包括 `label`、`button`、`grid` 和 `picture`。控件几何在页面控件顶层，控件属性在 `props`。按实际字段路径提交差量，保留原控件 ID、未请求属性和事件。

连续温度、压力、设定值等读数优先使用原生 `lcd`。将 `displayStyle` 设为 `"text"` 以使用普通数字字体，绑定已确认的实际读点，在相邻 `label` 标注名称和工程单位。

## 按用途查系统图库

纯选图可以直接用 `hmi_picture_query`。需要常用素材时，先传 `{"usageCategories":true}`，用返回的 `usageCategory` 查推荐分类。设备、实体按钮、开关和仪表整图用 `kind:"picture"`，公共小图标用 `kind:"icon"`。筛选条件相同的词放在同一个 `queries` 数组。

```json
{"queries":["CNC加工中心","实体拨动开关","压力表"],"kind":"picture","limitPerQuery":2}
```

推荐范围未命中时用回执的 `nextRequest` 补查全库，精确目录可通过 `directoryQuery` 取得。核对候选的 `aiSubject`、原文件名和状态组。候选标为 `needs-review` 时先确认外观，整机缺项时说明实际搜到的部件和用途。

按需将候选的 `previewRequest` 交给 `hmi_picture_preview`。放置时使用返回的完整 `placementSelection`，单个素材可用 `hmi_picture_place`，整页可随 `hmi_change_apply.picturePlacements` 批量保存。保留原文件名、完整状态组和原生按钮的按压及释放图片。业务动作和 PLC 状态以实际绑定的回读为准。新图引用使用导入回执的资源标识。

## 参数化 SVG 图片

用 `hmi_picture_query` 查找图库中的 SVG，再放入 `picture` 控件。在图片属性中设置适配和旋转。主色、辅色等选项由资源声明，支持图例的饼图可在属性中切换图例。

对支持表格数据的 SVG，点击图片属性中「值」旁的按钮打开「图示数据」。在表格或 JSON 中编辑并保存，作为工程的默认数据。列名以资源的声明为准，SmartArt 的 `id` 要匹配资源中实际声明的节点。

运行时用 `ui:setJsonValue(widgetId, json)` 更新当前图片实例。已有 `CSelectHelp` 表格时可用 `ui:setHelpValue(widgetId, data)`。两个接口均返回布尔值，数据无效时保留当前显示。

下例分别更新饼图和 SmartArt 节点。把 `pie_svg`、`smart_svg` 换成实际控件 ID，把 `assembly` 换成实际节点 ID。

```lua
local pie = [=[{"columns":["label","value"],"rows":[["运行",8],["待机",2]]}]=]
assert(ui:setJsonValue("pie_svg", pie))

local smart = [=[{"columns":["id","text","state"],"rows":[["assembly","装配工位",2]]}]=]
assert(ui:setJsonValue("smart_svg", smart))
```

## 工程数据与保存

外部设备和点表参照 [外部设备与点位](external-plc.md)。报警和历史通过实际点位 ID 引用。流程逻辑优先写页面 Lua，复用控件回调。报警阈值、采样和仿真量程放在对应的原生项目配置中。

范围较大的任务按页面或模块保存，结合回执确认源文件与设计器已刷新。出错时查当前操作和失败字段，复用准确的 ID 与版本。预计写入真实 PLC 或部署到设备时，按现场授权和设计器提供的流程执行。

## 本机验收

- **静态检查**确认页面、控件、绑定及必要资源正确，验证布局可见和文本无重叠。
- **本地仿真**使用设计器的本机运行入口。在支持该工具的绑定会话中，可用 `hmi_run_project` 启动，再用 `hmi_runtime_verify` 验证实际控件值和回调。优先复用本次构建产物进行未改源文件的后续验证。
- **关联检查**根据任务验证按钮反馈、报警触发及恢复、历史读取和导出结果。带联锁的按钮要核对拒绝时的反馈，指令发出后以独立的状态回读确认动作是否完成。交付时分别记录保存、构建、本机运行和设备验证的实际结果。
