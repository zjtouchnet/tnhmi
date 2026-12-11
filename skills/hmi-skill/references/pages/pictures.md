# 图片、图库、多状态与便携资源

技能包不保存当前图库的资源清单、预设或状态组快照。按当前入口查询目标图库；缺少查询工具或数据库时报告未查询，不回退旧快照。案例截图仅作说明。

## 源工程只保存图库短文件名

TN HMI 的页面背景、图片控件和图片状态不是 Web/React 的 assets 路径契约。`.tui` 中保存图片库 `common_pic` 已登记的**短文件名（basename，包含扩展名）**，例如 `000_centrifugal_pump_0.svg`；不得写 `assets/home_bg.png`、`../images/a.png`、绝对路径、URL 或预览图路径，也不要为了图片自行创建工程 `assets/` 目录。

图片统一从 [原生批量查询](picture-search-fast-path.md) 一次取得原始文件名、完整preset、参数及状态组，不依赖Python、无需再次show。旧资源用 `hmi_picture_query.exe show <精确短文件名>`，返回仍为整组；预览用同工具preview命令，技能不自带图库PNG。导出的预览output只用于看图，不能写入backgroundImage或imageSource。

`@短文件名` 是目标图片数据库中的系统或自定义图片引用。以原生查询、选择或导入回执给出的保存格式为准。离线新建工程也须核对目标图库。用户提供的新图片先经设计器导入图片库，需要迁移时随工程携带已登记的可移植自定义库。

已有源码工程若保存了设计器管理的 `assets/` 页面背景，保留原引用及文件。交付检查用原生 `hmi_project_check` 定位缺失背景。此路径只适用于现有页面背景，新增图片按图库流程处理。

页面背景也走同一套图片库解析：`backgroundFillType: "image"` 时，`backgroundImage` 直接填 Common Pic 的完整短文件名（含扩展名），设计器和运行器会从图片库读取 SVG/位图并按 `backgroundImageMode` 绘制。不要为了铺满页面增加一个全屏 `picture` 控件；那只适用于需要独立层级、绑定或交互的前景图片。若背景导出为空，先用 `hmi_picture_query.exe show` 核对原短文件名和 `hmi.py check` 核对引用，再检查设计器使用的图片库版本；不回退到Python图库查询。

| 任务 | `.tui` 中允许的值 | 禁止/误用 |
|---|---|---|
| Common Pic 页面背景 | `backgroundImage: "background1_01.svg"`，使用前核对目标图库 | `assets/home_bg.png`、预览 PNG、绝对路径、URL |
| Common Pic 图片控件 | `imageStates[].imageSource: "<basename.ext>"`，保留完整 `preset` | 只抄 `previews[].file`、只抄图片标题、凭文件名后缀猜状态 |
| 目标库系统/自定义图片 | 仅在目标库已确认存在时使用 `@<basename.ext>` | 把 `@` 当作 Common Pic，或在离线工程中凭空创建 `@` 名称 |

## 单张图和多状态图

`picture` 的 imageStates 是对象数组，示例 props：

```json
{
  "fitMode": "contain",
  "value": "0",
  "imageStates": [
    {"value": "0", "imageSource": "000_centrifugal_pump_0.svg", "useImage": true, "isDefault": true, "color": "-1", "colorNode": "", "pic_options": {"color": "-1", "state": "0"}},
    {"value": "1", "imageSource": "000_centrifugal_pump_1.svg", "useImage": true, "isDefault": false, "color": "-1", "colorNode": "", "pic_options": {"color": "-1", "state": "0"}}
  ]
}
```

上例的两个 `imageSource` 都是 Common Pic 注册短文件名，图片字节由图库数据库提供，不是工程目录文件。状态 value 对应设备/业务值；`isDefault` 指定回退状态，至少一个且建议只保留一个。`useImage`、`imageSource`、`color`、`colorNode` 和 `pic_options` 保持正确类型。不要把整个状态数组编码成 JSON 字符串。

系统图片选择器生成的引用是 `@` 加文件名。Common Pic 的状态预设通常使用目录内 fileName 且携带特定 pic_options，应复制完整预设，不擅自加 @。目录 `isMultiState` 决定是否多状态，不能仅凭 states 数量或文件名尾号推断。

bit_lamp/word_lamp/set_bit/set_word/multi_state_switch/combo_button 可有图片状态，但各自还要配置指示/读写逻辑。赋予 imageStates 只完成外观。

## 图像尺寸与矢量选项

常用 `fitMode: "contain"` 保持比例；运行器另有 cover、tile、center、none、contain-top-left 等处理。按具体控件目录选择，不使用 CSS 的 object-fit 字段。

既有 `svg` 控件可以按要求编辑 `svg_cont/svgColors` 等专用属性。新设计图片走用户图库入库与 `picture` 引用，不新建内联SVG控件替代素材管理。Common Pic 的颜色/形状选项应按具体图库预设修改；不同资源选项不通用。空颜色和 `-1` 可能表示保留图库颜色，不能全量改成黑色。

## 工业容器 container

container 的 value 是连续液位，不是图片状态编号。常见 props 为 maximum、value、phase、liquidColor、shellColor、showAccessories、showTop、wallThickness，加上图库 imageStates/pic_options。

图库预设中归一化的 value 和 wallThickness 可能以 0～1 表示，设计器插入预设时转换到控件百分数（乘 100）。读取静态目录时要区分原始图库参数与已生成控件 props，不能再次乘 100，也不能把液位值写成仅有 0/1 的状态开关。

图片动效使用现有字段，例如 picture 默认中的 `eanble_movie`（保留此拼写）、refresh_time、movie_binding、movie_trigger。启用前查对应类型资料与值源；动画不能当作实际设备正在运行的证据。

## 源码依据

- `src/workspace/HmiPictureSelectDialog.cpp`：`normalizedPictureState`、`normalizedPictureSelectionImpl`、`buildSystemPictureSelectionImpl`。
- `src/common/CommonPictureCatalog.cpp`：`buildPresetProps`、`buildNormalPicPresetProps`、container 值转换及 isMultiState 处理。
- `src/document/ProjectStorage.cpp`：`loadCompiledResourceFile` 及其调用方的资源收集。
- `assets/config/widget_default_props.json`：picture/svg/container 的默认字段。
- `tn_ai_app/src/widget_factory/controls/picture_control.cpp`：`pictureFitMode`、资源读取、状态选图与 fitMode 绘制分支。
