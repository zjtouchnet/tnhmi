# 设计器命令行与验证证据

不执行 `hmi_designer.exe --help`、`--version`、无参数或猜测的参数；未知参数可能落入普通GUI启动。无需探测CLI支持，使用此文档的已知前置分支。优先包装：

```text
python scripts/hmi.py preview <绝对page.tui> --output <工程绝对路径>/.tn-ai/preview
```

有 TN_HMI_DESIGNER_PATH 时不用传 --designer。包装脚本通过 subprocess 等待GUI子系统进程退出，每次使用新的输出子目录，解析本次 success、退出码并核对PNG位于本次目录，返回 imagePath/imageSha256；继续读取该图，不扫描或裁切旧图。PowerShell 5.1直接 `& GUI.exe` 可能不等待，`$LASTEXITCODE`为空不代表成功/失败；不要不断重导出解决这个等待问题。

生成和编辑不依赖此步骤。需要原生验证时，在有完整设计器安装的机器上运行：

```text
python scripts/hmi.py verify <project.tnp> --designer <hmi_designer.exe> --output <reports-directory> --brief --build
```

需要运行文件时只执行一次上面的命令，同时做源码校验、隔离重载、布局边界、页面渲染和编译 `.xdp`。只做静态检查时去掉 `--build`。成功且无异常时 `--brief` 只返回摘要，含最多三张图的路径。按 `report` 读取剩余页或诊断，完整回执在同目录 `verification.json`，不要为取详情重复构建。逐页检查效果，涉及文字溢出或三维场景时仍用上面的单页预览复核。编译通过不代表已运行。每次生成独立报告目录，记录设计器 SHA-256、退出码、stdout/stderr、JSON 报告与页面 PNG。进程退出成功且本次 `success=true` 才算通过，不读取旧报告顶替。

注意哈希对象：原生质量报告 `details.checks.renderAllPages.evidence.pages[].sha256` 是 `QImage::constBits()` 的原始像素字节哈希，不是 PNG 文件哈希；压缩后的 PNG 经 `Get-FileHash` / `sha256sum` 得到不同值是正常现象，不能据此判定串图或文件被改。需要确认磁盘文件身份时，单独计算并记录 `pngFileSha256`；将原报告值标为 `pixelSha256`，不混用。`hmi.py preview` 返回的 `imageSha256` 则是实际 PNG 文件字节哈希。

`verify` 与 `preview` 都可读取 `TN_HMI_DESIGNER_PATH`；该环境变量有效时可省略 `--designer`。二者都没有可用路径时，`verify` 会明确失败，不探测未知设计器参数，也不打开主窗口。

原生命令为 `--agent-quality-project` 搭配 `--agent-quality-report`、`--agent-quality-render-output`；默认编译，包装脚本在不带 `--build` 时增加 `--agent-quality-no-build`。指定输出路径全部转为绝对路径。需要自行调用时保持工作目录在工程根目录，避免普通相对资源从安装目录解析。

明确要求管道接缝相接时，额外使用 `hmi.py verify ... --require-pipe-joins`（可同时 `--build`）。新版设计器的 `details.checks.pipeConnectionGeometry` 以真实实例矩形、属性和原生绘制内核解析页面坐标端点，记录每对声明连接的距离、朝向及问题；不是将 normalized 元数据简单乘以宽高。普通 `verify` 保持此项为信息性诊断，不把有意分开的逻辑管网强制改成错误；显式 `--require-pipe-joins` 才要求证据完整且接缝对齐。旧设计器缺少这份证据时，显式要求会明确失败，不返回假通过。源文件不会被自动移动或修复。

连接表互反、画面上管体碰到或交叉，都不保证声明的**两个端点**真的相接。必须查看该报告与最终PNG；它仍不证明流动动画、压力模拟或PLC行为。

只核查单个页面外观时，可直接把页面包的绝对路径交给设计器：

```text
hmi_designer.exe --export-ui-image "D:\project\pages\home.tui"
hmi_designer.exe --export-ui-image "D:\project\pages\home.tui" --export-ui-output "D:\review"
```

TouchNet HMI AI 便携版启动时会设置 `TN_HMI_DESIGNER_PATH`，值为其上级设计器目录中的 `hmi_designer.exe`。优先读取这个环境变量，不猜测安装盘符，也不要把机器路径写进工程。便携目录的典型调用是：

```text
"%TN_HMI_DESIGNER_PATH%" --export-ui-image "D:\project\pages\home.tui" --export-ui-output "D:\project\.tn-ai\preview"
```

命令成功后必须继续用图片读取工具读取 JSON 中的 `imagePath`。图片读取会把 PNG 作为视觉输入交给模型；检查文字截断或缺字、控件重叠、越界、间距、对齐、对比度、状态表达和视觉层级，然后修改源页面并重新导出。项目有多个页面时，枚举 `pages/*.tui`，每个页面只渲染一次并可并行执行；不要为同一轮检查反复启动相同页面。

输入必须是绝对 `.tui` 文件路径。省略 `--export-ui-output` 时，图片写到页面文件旁的 `ai-preview` 子目录；指定输出时，该目录也必须是绝对路径。输出 PNG 与 `.tui` 同名，尺寸采用页面设计尺寸，任一边超过 4096 像素时等比例缩小。命令不打开主窗口、不执行同名 Lua、不修改源页面；退出码 `0` 表示成功，stdout 返回包含 `success`、`pageId`、`imagePath`、`width`、`height` 的单行 JSON。该图证明设计器静态渲染结果，不等同于运行器动态状态、脚本或 PLC 验收。

Windows 下不要为该命令强制设置 `QT_QPA_PLATFORM=offscreen`。便携包应保留设计器同目录的 `platforms/qwindows.dll` 和 `fonts/msyh.ttc`；使用 Windows 平台字体服务才能稳定得到中文文字，而不是方框占位符。

程序质量检查复制工程并重新加载，但工作目录及共享资源仍可能影响资源解析。隔离重载不等于所有外部资源已经打包；图片/字体/共享图库跨机器可用性需要单独验证。查看每张 PNG 的文字、资源和布局；像素有变化只证明非空白，不证明视觉合格。

## Common Pic 编译与运行的依赖核对

“完整设计器安装”不等于单独一个 EXE。使用当前工程内嵌资源的运行器时，编译端还需要真实图库的资源数据（当前为设计器 `ini/hmi_picture.db` 中的 `bs_file`）；仅有元数据清单、DLL、短文件名或成功的设计器预览，不证明编译后的工程带有图片字节。公共内置图库按正式资源安装或既有图库初始化流程准备，不把用户本地图银行库、历史、整个 data 目录或图片预览缓存复制进技能/工程/安装包。

- 固定并记录设计器与运行器两个 EXE 的身份及资源契约；不要混用旧的依赖图库运行器和新的工程内嵌资源编译器。版本文字相同也不能替代实际能力与 SHA-256 核对。
- 编译多状态图时，核查编译 XDP 的 `bs_file` 包含实际使用的完整状态组、原短文件名和非空资源字节，而不只是当前默认状态。只读核对该工程的资源，不写数据库去补造数据。
- 分别看设计器图和运行端图，至少检查默认状态与本轮修改的状态。运行报告 `ready`、进程退出0或图像有变化，都不能把文件名占位框判为图片已显示；必要时检查资源字节与图库原资源是否一致。
- 若隔离环境缺公共图库，先准确补齐隔离资源前提再复测；不能为过关将状态改回0、改成错误别名或改写为 `assets/...`。保留原失败并标明是旧资源契约、缺资源环境，还是模型/产品错误。

自动化 QA 可以使用明确的隔离离屏环境和已存在的 Qt 平台插件来验证结构、资源与脚本，另记字体/普通桌面的未验收边界；这不是修改用户默认平台，也不替代上面 Windows 正常导图的字体要求。不要放大超时来隐藏平台插件或安装资源缺失。

`details.checks.headlessRuntime.required=false` 表示没运行运行器；即使这个对象的 passed=true，也不能报告运行验证通过。质量服务的 releaseBuild 表示工程编译，不是重新构建设计器可执行文件。真实 PLC 通信、写值、设备型号识别与目标机性能都不包含在本验证中。

现有 `--compile` / `--source-build-project` 分支包含停止本地运行器的行为；本技能使用 `--agent-quality-*` 分支，不把停止运行器作为验证前置操作。

## 源码依据

- `src/app/main.cpp`：agentQualityProject 与 sourceBuildProject 命令分支。
- `src/ai/workspace/HmiAgentQualityGateService.cpp`：validate、cleanRoomRestore、renderAllPages、releaseBuild。
- `src/document/SourceProjectBuilder.cpp`：build。
- `src/document/RuntimeArtifactValidator.cpp`：可选运行器验证；属于原生工程验证组件，不依赖旧内部 AI。
