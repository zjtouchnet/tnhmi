# AI 图片设计、用户图库和页面引用

适用于设计器连接模式。新素材存入用户图库，再由普通 `picture` 控件引用。单张自绘静态 SVG 若要同时上页，使用 `hmi_picture_place` 的 `authoredSvg`。多张图、状态组及只入库的任务使用 `hmi_resource_import`。保留文字、数值、按钮和管道等原生控件的可编辑性。原有手工 SVG 控件仍可按要求编辑或明确复制。

要设置图片 `value`、绑定点位或制作多列动态图时，先读[图片和图表数据绑定规范](picture-data-binding.md)。动态 SVG 优先复用已登记图库模板。新动态源稿经 AI 导入后查 `svgDataModes`，保留通过校验的原生声明。多张静态图可经独立状态组实现按值选图。

明确要求设计新的动态图时，按[动态 SVG 创作和交付](dynamic-svg-authoring.md)选择数据入口，沿用真实图种的绘制契约与脚本入口。

```json
{"operationId":"pump-art-01","pageId":"home","geometry":{"x":150,"y":140,"width":240,"height":200},"apply":true,"authoredSvg":{"semanticName":"离心水泵","svgContent":"<svg xmlns='http://www.w3.org/2000/svg' width='32' height='32'><circle cx='16' cy='16' r='12' fill='#0891b2'/></svg>"}}
```

`importedPicture` 是实际入库回执。`saveReadback:"passed"` 表示页面也已保存。入库成功而放置失败时保留图库资源，按返回的 `resume` 只修正或继续放置。保存结果未知时先查询回执指向的原操作。

## 按能力与格式选择

先读 `hmi_context.imageAuthoring` 和本轮工具。`svg.available:true` 表示文字模型可编写自包含SVG。`raster.status:"query-required"` / `generationAvailable:null` 表示尚未查询，不能当成有能力或无能力；调用 `hmi_image_generate(action:"capabilities")` 取得真实 `models/supportedProviders`。仅实际SDK声明图片输出且具备原生凭据的模型可生成位图；看图不等于生图，不按Qwen/DeepSeek等名称猜能力。

| 素材 | 入口与保真 |
|---|---|
| 已有系统图库、多态图 | 用默认系统图库查询类别和关键词，复用完整预设。 |
| 已有用户图库、多态图 | 用 `hmi_picture_query` 的 `library:"user"` 查名称、已登记关键词或组名，直接复制 `placementSelection`。本轮新导入的素材也可直接用导入回执。 |
| 新静态 SVG | `hmi_resource_import.pictures[].svgContent`。宿主验证、清理 Metadata、计算哈希并用 zstd 保存。 |
| 新制静态位图 | 默认按图库规格制成 256 色索引 PNG，再用已批准的产物或工程相对文件导入；详见[静态位图制作规格](#静态位图制作规格)。 |
| 已有 PNG/JPEG/BMP/WebP | 当前工程的批准附件或安全相对文件；按用户要求保留原编码，不额外套 zstd。 |
| GIF、支持的动态WebP | 保留编码帧、逐帧延时和文件循环次数；GIF时间帧不自动当作PLC状态 |
| 多状态图 | 显式声明状态值、类型、默认态、回退态和图片对应关系，同事务成组写入；不根据颜色猜业务含义 |

`image_model_unconfigured` 仅表示缺少位图生成模型，不影响可用的SVG创作、已有图片导入或图库查询。缺凭据时只在DSH原生设置填写，不在聊天、工具、工程或日志暴露。常用格式仍须通过本机真实解码器验证；单图20MiB、40MP、120帧，累计解码160MP；一批1..16张、64MiB。

## 静态位图制作规格

- AI 新制的设备插画、图标、静态背景和多状态图的位图帧默认使用 PNG-8。先按目标控件或整页的实际像素尺寸缩放，再量化为最多 256 色。透明素材保留边缘透明度并在目标背景上预览。动态 SVG、GIF 和动态 WebP 继续使用其原有动态格式。
- 生图原稿可保留用于再编辑，实际组态使用量化后的文件。用可用的本地图片工具量化，例如 `pngquant --output output.png 256 -- input.png`。保存后检查 PNG 的 IHDR 位深为 8、颜色类型为 3、PLTE 不超过 256 项，并实际解码预览。固定分辨率静态背景直接引用 PNG，避免把位图作为 Base64 放入 SVG。原生控件继续独立摆放。
- 入库或引用时使用量化后文件的实际路径和 SHA-256。生成器返回的原稿编码尚未达到默认格式时，先另存合规产物，再通过 `hmi_resource_import` 使用批准的附件或工程相对 `sourceFile`。工具链没有量化能力时，明确报告缺少这一步。用户明确指定其他格式或要求忠实保留已有素材时，按该要求处理。

## 设计或引入图片

1. SVG用自包含 `svgContent`、`semanticName`、可选 `keywords`。同一批需要的新素材一次提交，不逐张反复导入。相同设备画一次并复用入库回执，不为每一行重复生成SVG。不要创建内联SVG控件试验渲染路径；导入回执已有经过验证的picture路径。不传外部脚本/链接/嵌入位图，不自行猜哈希。PNG/JPEG/BMP/WebP/GIF用准确 `artifactUri` 和 `expectedSha256`；已有工程文件用安全相对 `sourceFile`。只选一种来源；`sourceUrl`仅记录来源，不能用它选择附件。
2. 写实生成先 `hmi_image_generate(action:"capabilities")`，复制真实provider/model到 `action:"generate"`，给稳定operationId、prompt、semanticName。原生返回的产物已经符合本任务要求时，用同一operationId的 `action:"import"` 入库，由桥接层复用其产物和哈希。需要量化时按上节导入实际派生文件。设计并引用的任务继续完成放置、保存和验证。
3. 连接模式向 `hmi_resource_import` 提供稳定operationId和pictures/stateGroups，省略prepareOnly即可在一次调用中完成原生准备与提交。需要单独准备时仍可显式prepareOnly:true，随后原样回传nextRequest给hmi_resource_import；不能用hmi_change_commit提交入库计划，不猜哈希。只写独立用户图库“用户自定义／AI上传”，宿主分配全局唯一tnu_新名，不改现有名称或拆分多态组。
4. 不确定是否成功时查询同一operationId。生图 `received/admitted` 用 `nextRequest` 或 `resume` 完成本地处理；整批文件经哈希校验并落盘后才可恢复。`storage-failed` 表示本地产物尚不完整或无法读取，修复存储后先查同一operationId，不宣称已恢复；`outcome-unknown` 不重复付费请求。入库重试由宿主查询原生日志，只有同一操作明确确认未新增内容时才重新准备；未知结果不换ID。

## 多状态一次入库

需要将多个生图任务的产物组成业务状态时，先保留各任务的真实images回执，再把其中artifactUri/sha256直接复制到同一个hmi_resource_import批次并填写stateGroups；不要逐张先调用生图wrapper的action:import。后者用于普通图片入库，不会自动推断或传递分组，不重新生成或重算哈希。

在同批图片上给唯一 `tempRef`，以 `stateGroups[].states[].pictureRef` 引用它。下面是完整的小型示例；实际设计按用户要求替换图形：

```json
{"operationId":"pump-states-01","prepareOnly":true,"pictures":[
  {"tempRef":"off","svgContent":"<svg xmlns='http://www.w3.org/2000/svg' width='32' height='32'><circle cx='16' cy='16' r='12' fill='#64748b'/></svg>","semanticName":"水泵停止指示"},
  {"tempRef":"on","svgContent":"<svg xmlns='http://www.w3.org/2000/svg' width='32' height='32'><circle cx='16' cy='16' r='12' fill='#16a34a'/></svg>","semanticName":"水泵运行指示"}],
 "stateGroups":[{"semanticName":"水泵运行状态","dataType":"BOOL","defaultValue":"0","fallbackValue":"0","states":[
   {"value":"0","label":"停止","pictureRef":"off"},{"value":"1","label":"运行","pictureRef":"on"}]}]}
```

仅在状态业务含义已明确时采用这些值。支持BOOL、INT16/UINT16/INT32/UINT32/INT64/UINT64/STRING；value均为准确字符串，整数需在类型范围内。每组2..64个唯一状态，最多8组；状态值不得带前后空白，空串只可用作默认态。默认/回退必须选已有状态。同一图片可以用于同组多个值；不能跨不同组共享同一帧（包括既有组），否则原生选择器无法区分组，整批拒绝且保留原组。宿主将临时引用解析成最终实际文件名后与图片一起原子提交，失败不留下半组。图库显示一个组，右侧展示所有状态；不把每个状态作为独立业务图处理。多张图片不会被自动推断成一个状态组。

## 直接应用、保存和验证

单图复制 `resources[].recommendedWidgetType/preset`；多态复制 `stateGroups[].preset`。保持 `imageStates[]`嵌套和完整状态，不能扁平化成根 `imageSource`。preset中的 `fallbackImageSource` 是已发布控件属性：未命中业务状态时使用该图，可与 `isDefault` 默认态不同。完整组元数据另在回执 `states/dataType/defaultImageSource/fallbackValue`，不要把这些组字段塞进控件属性。

导入回执同时提供裸 `fileName`、控件 `widgetImageSource`（一个@）和可直接复用的 `previewRequest`；组提供带 `groupId/stateValue` 的 `previewRequests[]`，stateValue就是该组的业务值，可批量预览；省略时选默认态。无需重新搜索，不要把groupId和shortFileName放在同一个请求。单帧资源按自己的previewRequest预览，不给它套用所属组的业务值。GIF仍是 `picture` 控件，直接用回执含 `legacyGif/legacyGifAutoPlay/gifPlayCount:0` 的preset，0表示遵循原文件循环；不要虚构 `widgetType:"gif"`，也不要用状态定时动画代替GIF内部帧。

保存实际页面，再验证设计器静态预览、工程打包bs_file字节和本机运行显示；GIF需看实际多帧推进、延时及循环，多状态需切换每个业务值。入库成功不代表页面已保存或运行验收。当前图库字节/组被用户后来删除只影响当前可用性，不改写历史操作回执。

## 静态素材交付

- AI 新制的静态位图默认按图库规格输出 256 色索引 PNG（PNG-8），按实际显示像素制作，确认调色板后再入库或随工程交付。详见[静态位图制作规格](ai-image-authoring.md#静态位图制作规格)。
