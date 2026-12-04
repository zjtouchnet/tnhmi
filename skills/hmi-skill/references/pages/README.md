# 页面与控件：按任务阅读

本目录约定直接编辑源工程的 `.tui` JSON 和同名 `.lua`。生成和修改只需要技能包与文件工具；设计器用于后续加载、校验、预览和编译。下列源码定位是技能维护者的溯源证据，最终使用者不需要源码。

| 任务 | 读取文档 |
|---|---|
| 新建页面、增删控件、修改页面身份 | [page-format.md](page-format.md) |
| 查找全部控件专属面板和共通配置层 | [configurable-surface.md](configurable-surface.md) |
| 坐标、尺寸、层次、组合与克隆 | [layout-and-groups.md](layout-and-groups.md) |
| 选择控件、通用属性、输入输出、形状与媒体 | [controls-basic.md](controls-basic.md) |
| 表格、树、列表模板、分页、图表与业务视图 | [controls-data.md](controls-data.md) |
| 文字、字体、页面多语言 | [text-and-translation.md](text-and-translation.md) |
| 页面初始化、关闭、周期脚本 | [lifecycle.md](lifecycle.md) |
| 图片、矢量图库、液位、多状态、便携资源 | [pictures.md](pictures.md) |
| 独立管道控件及连接关系 | [pipes.md](pipes.md) |
| 动画支持范围、触发与参数 | [animations.md](animations.md) |
| 控件安全、使能、权限反馈 | [security.md](security.md) |
| 图片库、状态图片组、组件函数库与复用 | [resource-libraries.md](resource-libraries.md) |

从技能根的 `catalogs/controls/authoritative-index.json` 查具体类型/BCG命令的 defaults 与 fields 路径；`catalogs/widget-types.json` 给出类型和命令对应关系。`authoritative` 是实际默认属性，`fields` 使用 pathComponents 保留真实键层级；`catalogs/field-evidence/index.json` 导航到面板保存字段证据，进一步查 `catalogs/source-contracts/index.json` 中对应实现。`catalogs/config` 为配置补充。旧 `controls/controls/*.schema.json` 仅作补充参考，不是整个 `.tui` 的 JSON Schema；它的 `size.width` 等内存字段必须转换为页面文件中的顶层 `width`。不能把旧参考文件数量当成产品支持的控件总数。

离线编辑通用顺序：读原文件 → 定位稳定 ID → 读取相关类型资料 → 修改必要字段 → 检查跨文件引用和资源 → 保存 → 有设计器时加载/渲染/编译。不得把整页重写成一个大图片来替代可编辑控件。

## 依据

- 设计器 `src/document/ProjectStorage.cpp`：`widgetRecordToJson`、`pageDocumentToJson`、`replacePageDocumentContent`。
- 设计器 `src/editor/WidgetDefaults.cpp`：`widgetTypeDisplayName`、`makeWidgetSchemaState`。
- 运行器 `tn_ai_app/src/widget_factory/widget_factory.cpp`：实际控件建立和交互分发。

本文档中的 `tn_ai_app/` 前缀表示与设计器并列的运行器仓库，不是生成工程的目录。
