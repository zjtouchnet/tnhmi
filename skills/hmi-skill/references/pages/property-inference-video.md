# 视频与推理控件

`video` 播放媒体，`inference` 取得图片或视频帧后调用目标运行时模型；两者都不是普通 `picture`/`svg`。保存默认属性或通过设计器编译，不证明媒体源能打开、模型能加载或结果正确。生成静态页面时不要凭控件名称打开摄像头、播放视频或运行推理。

“只测保存/静态渲染、不播放、不推理”仍需创建请求的真实 `video` / `inference` 控件，不是用开关、输入框或 picture 模拟一张媒体属性面板。用 `catalog.py controls show-many inference video` 取原生默认，再用 `page_builder.py` 合并下面的最小安全差量；先核对产物的 `widgetType` 和真实 props，再谈检查通过。不要猜 `video-player` 类型。

```json
{"page":{"ui_code":"media_lab","pageWidth":1280,"pageHeight":800},"widgets":[{"id":"inference_preview","type":"inference","x":40,"y":80,"width":560,"height":600,"props":{"inferenceEnabled":false,"sourceMode":"image","source":"","modelDir":"","resultBindings":[]}},{"id":"video_preview","type":"video","x":640,"y":80,"width":560,"height":600,"props":{"autoPlay":false,"sourceMode":"file","source":"","fitMode":"contain","showToolbar":true,"showProgress":true}}]}
```

这是 helper 的 JSON 输入，不是新的页面格式。保存为工程 `.tn-ai/` 下的 spec，调用 `page_builder.py create --spec <spec.json> --page <工程>/pages/media_lab.tui`；配对 Lua 自动创建，不存在 `--lua` 参数。已有页面不得用 create 覆盖；替换错误控件类型需要明确授权，保留旧页面快照并检查 ID 引用。此例只做 designer 验证，不能执行媒体 runtime 测试。

## inference

设计器属性面板由 `InferencePropertiesWidget` 保存以下字段。数组/对象必须保留为 JSON 类型。

| 字段 | 含义与约束 |
|---|---|
| `inferenceEnabled` | 控制是否运行模型 worker，默认 `false`。它不等价于“媒体源没有被打开”：运行器显示控件时仍会执行 `startSource()`。 |
| `modelDir` | 相对于工程目录的模型目录；只有启用推理时必须填写。目录由运行器读取，不会下载或转换模型。需要 `model.json`、当前目标 SoC 对应模型文件及可选标签文件。 |
| `taskType` | `detect` 或 `cls`，必须与模型 `model.json.task` 一致。面板将检测/分类两种任务分开。 |
| `sourceMode` | `image`、`file`、`stream`、`v4l2`。 |
| `source` | `image`/`file` 使用工程内相对文件路径；`stream` 使用 RTSP 地址；`v4l2` 使用摄像头序号/设备选择。不能将这些路径或地址当作 Common Pic 图片名。 |
| `fitMode` | `contain`、`cover`、`stretch`，控制输入画面如何适配控件区域。 |
| `intervalMs` | 推理帧间隔，属性面板范围 16–10000 ms，默认 33 ms。超过此频率的帧会被跳过/合并，不会保证固定 FPS。 |
| `confidence` | 置信度阈值，0–1，默认 0.25。它不是 PLC 阈值，也不会创建报警。 |
| `drawBoxes` / `showLabels` | 结果框和分类/对象标签的显示选项。`drawBoxes` 只对检测框有意义；分类结果没有边界框。 |
| `resultBindings` | 推理结果映射到同页控件的数组，每项为 `{ "field": "count", "targetWidgetId": "result_count", "targetWidgetType": "label" }`。目标控件 ID 必须存在。可映射 `count`、`classes`、`id`、`label`、`confidence`、`x`、`y`、`width`、`height`；ListBox/ComboBox 只能按分类 `id` 匹配。分类任务的框坐标为 null。 |

面板的图片源/视频文件源选择器只接受工程目录内的相对路径，并阻止绝对路径或 `..` 越界。分类模型由 `model.json` 声明 `models` 的 SoC 文件、输入尺寸/通道顺序和输出 decoder；必须使用运行器已实现的任务/decoder，不能把任意 YOLO 输出格式写成受支持。运行器会读取当前项目模型文件，不会在设备端下载模型。

需要真正的安全图片预览时，可显式选择 `sourceMode:"image"`、工程内有效图片路径及 `inferenceEnabled:false`，不用空源假装图片已显示。这是输入文件契约，不是把普通 picture 的 Common Pic 原短文件名改成 assets 路径的许可。图片生成脚本退出0、文件存在或工程check通过，都不证明PNG能解码；先验证真实格式，再看原生画面。优先复用合法输入资源，不要求模型手工拼二进制头。预览、状态文字和按钮应保留无重叠间距；错误提示“Unable to read inference image”不是成功预览。

写入结果绑定之前，用 `hmi_capability_query` 查 `inference` 的 `resultBindings` 元素契约，从同页读回目标的真实 `widgetId` 和 `widgetType`，填在 `targetWidgetId` 和 `targetWidgetType`。标记检测数到文本标签时使用 `{field:"count",targetWidgetId:"实际标签ID",targetWidgetType:"label"}`。下拉框和列表框用 `field:"id"`。保存后读回数组。配置映射与获得真实推理输出是两项验收。

图片模式下，已保存控件引用的可读工程内图片随 XDP 打包，运行器优先解码包内图片。用 `hmi_runtime_status` 读目标控件的 `inference`，用 `frameValid`、`frameWidth`、`frameHeight` 和 `frameCount` 核对实际输入帧，用 `enabled`、`running`、`completedCount` 和 `failure` 判断推理状态。Windows 离线预览样图时，预期有有效帧、无源错误，推理关闭且完成次数为 0。

Windows 当前 `CTNLuaInfer:isSupported()` 返回 false，图片显示仍可正常工作；在按钮反馈中如实展示不支持，不能用 start/setWnd 返回true声称模型已执行。只有目标平台有实现、模型/运行库齐备且实际取得结果，才验收真实推理。Lua接口详见[媒体输出](../logic/lua-media-interfaces.md)。

**安全与启动边界：** `showEvent()` 会调用 `startSource()`，即使 `inferenceEnabled=false`。因此只关掉推理开关不足以保证无媒体 I/O：配置为视频文件、RTSP 或 V4L2 时，运行器仍可能打开源；V4L2 空/default 源还会枚举摄像头设备。只做离线/设计器展示时使用 `inferenceEnabled:false`、`sourceMode:"image"`、`source:""`、`modelDir:""`、`resultBindings:[]`，不要切到 stream/file/v4l2。空图片源在实际运行器中显示缺源状态，不代表真实图片或推理通过。`modelDir` 一旦填写且启用推理，会读取模型目录并加载模型。

## video

`video` 的完整默认属性位于 `catalogs/controls/authoritative/video.json`；设计器保存字段为 `sourceMode`、`source`、`autoPlay`、`fitMode`、`showToolbar` 和 `showProgress`，另含通用颜色/文本样式。

| 字段 | 含义与约束 |
|---|---|
| `sourceMode` | `stream`（默认 RTSP）、`file`（工程内媒体文件）、`v4l2`（摄像头）。 |
| `source` | `stream` 填真实 RTSP URI；`file` 填工程内相对视频路径；`v4l2` 填摄像头序号。来源不同，不能把本机绝对路径或摄像头序号写成 URL。 |
| `autoPlay` | 默认 true；控件构造时只有 source 非空或 `sourceMode:"v4l2"` 才排队启动播放。静态/离线测试设为 false 且 source 为空。 |
| `fitMode` | `contain`、`cover`、`stretch`。 |
| `showToolbar` | 显示播放/暂停与停止工具栏。 |
| `showProgress` | 仅在 `sourceMode:"file"` 且工具栏显示时呈现进度/时间；其它模式不支持文件定位条。 |

Interaction V2 使用 `video.operate` 对已存在的视频控件执行播放操作，字段以动作目录为准。仅保存操作步骤不是播放证据；测试动作时必须提供获准的本地媒体文件并在实际目标运行器验证，不要用真实摄像头或在线流代替静态页面测试。

文件模式优先使用项目内的有效媒体文件，例如 `resources/media/machine-test.mp4`。设计器把已保存视频控件明确引用的项目内视频列入编译快照及 XDP，保留控件里的相对路径。使用该产物做隔离仿真时，可以直接测试播放、暂停、定位、继续、停止。动态 Lua 路径只有在匹配同一个已打包的视频时才自动取随包内容，任意外部文件仍需在目标机可用。验证时用 `getDuration()`、`getPosition()`、`isPlaying()` 和 `isPaused()` 观察实际播放状态，并检查画面确有解码帧。

用 `hmi_runtime_status` 读取目标 video 控件的 `video` 对象。`positionMs`、`durationMs` 用毫秒，`playing`、`paused` 是实际运行状态。Windows Qt Multimedia 还提供 `frameValid`，有效帧的 `frame.width`、`frame.height`、`frame.startUs` 来自实际视频输出，时间戳用微秒。暂停后定位需等到新帧时间戳接近目标再验收。原生验收可在 `hmi_runtime_verify` 的 `expect.widgets` 项写入 `video:{"playing":false,"paused":true,"positionMs":5000,"frameValid":true}`。用暂停或停止状态核对准确位置，播放中的位置持续变化。从 `hmi_runtime_status` 回读实际帧尺寸和微秒时间戳。使用 `page.navigate` 的 `replace` 离开后返回时，按重新打开页面的初始控件状态验收。返回后的标签和视频初值来自新页面实例。Windows 窗口抓图可能只包含播放器界面和进度条，硬件视频表面可为空；解码验收可基于连续两次有效帧和实际变化的时间戳。未发布帧字段的平台需用对应后端的观察证据。

## Windows/Linux 与验证边界

实际后端由 `tn_ai_app` 的构建定义决定。Windows Qt 6 构建启用 Qt Multimedia；其 `video` 路径不支持 V4L2。RK3568 Linux qmake 构建启用 GStreamer，视频流/视频文件及 inference 视频源依赖 GStreamer；部分 inference 视频转换可选启用 RGA。MPP 解码器、模型运行库与目标 SoC 版本影响实际运行。不能因控件出现在目录、页面校验通过或 `.xdp` 编译通过，就声称 Windows/Linux 两端均完成播放或推理验证。

安全的纯结构 fixture 可包含 `video`（`source:""`、`autoPlay:false`、`sourceMode:"file"`）和 `inference`（上述空图片源/关闭推理配置），只做 `hmi.py check` 与 designer `verify --build`。该路径不会启动 `tn_app`，不读取媒体、不枚举摄像头、不加载模型。不要运行媒体 runtime 验收来验证该 no-I/O fixture；需要真实播放/推理时再用独立、受控的媒体文件/模型和明确指定的平台验收。

溯源：设计器 `src/editor/WidgetDefaults.cpp`、`src/workspace/InferencePropertiesWidget.cpp`、`src/workspace/ControlPropertiesDialog.cpp`；运行器 `src/widget_factory/controls/inference_control.cpp`、`inference_result.cpp`、`video_control.cpp` 与 `widget_factory.cpp`。模型目录/解码器数据结构见配对运行器的 `src/inference/MODEL_DIRECTORY.md`。
