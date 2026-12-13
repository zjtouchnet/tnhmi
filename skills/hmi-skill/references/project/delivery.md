# 源工程交付与部署边界

交付回复用简短摘要和真实文件/报告位置；详细设备、资源、验证证据放工程内 README 或报告，不在对话中重放几十段命令输出。列清明确的未验证项，不把“没有观察到错误”当作所有功能通过。用户需要时再展开。

不安装设计器也能交付完整可编辑源工程。交付根目录保留 `.tnp`、pages 指定目录内全部 `.tui`/同名 `.lua`/公共脚本、devices 指定目录内设备 JSON、存在时的 `simulation.json`，以及实际引用的图片/SVG/其他资源。保持相对目录和引用稳定；不可把当前机器的源码目录、临时目录或盘符当作工程依赖。

Windows 设计器内需要导出 ZIP 时，先读取 `hmi_project_check` 或 `hmi_workspace_inspect` 的当前 `workspaceRevision`，再调用 `hmi_project_transfer`，传 `operationId`、`scope:"project"` 和准确的 `expectedWorkspaceRevision`。工具从该已保存版本捕获源文件、项目资源和编译器识别的项目内依赖文件，在本机生成 `project/` 为顶层的可编辑 ZIP。PDF、CAD 等按工程相对路径引用的资料保留原路径。用成功回执的 `artifact.localPath` 交付实际文件，并列出 `bytes` 和 `sha256`。若用户还需要编译包，另调用 `hmi_project_build` 并分别核对输出。ZIP 导出只处理本地文件，部署与云端发布需要各自的流程和授权。

交付云端例子时使用同名的首页预览 PNG 和可编辑 ZIP。云端例子下载入口支持 ZIP 内唯一的 `project/` 目录，或唯一的与 ZIP 文件同名的目录。AI 导出的 ZIP 可以保留内部 `project/` 并改用用户指定的 ZIP 文件名。按云端例子下载入口复验时，重新打开下载目录的 `.tnp`，从这份副本构建并运行。

验收可编辑 ZIP 时，解包到独立目录并打开包内的 `.tnp`。随工程保存的用户素材可用 `hmi_picture_query` 的 `library:"project"` 复用。分别核对实际页面的图片状态、工程构建和运行端显示；新环境的同名图库素材可能有不同版本，应以随工程保存的素材为准。

设计器「备份工程」选择存放位置后，会在该目录下建立独立的带时间戳的备份目录。「恢复工程」读取其中的 `.tnp`，在独立目录校验后再替换当前工程的源文件、配对 Lua、工程图库和相对路径资源。还原覆盖须经用户确认。恢复完成并重新加载后，AI 应重新获取页面和资源回执，再从恢复后的工程构建。

内置资源名可以引用，但自定义资源不能只写一个不存在的 ID。用户已有的组件/图库资产按 [资源复用](../pages/pictures.md) 保留；自定义图库数据库/二进制资源依产品存储能力处理，不手工伪造数据库文件。设计器尚未支持可靠相对解析的资源路径要明确列为验证项，不能保证“复制即运行”。

既有工程通过设计器保存的 `assets/` 页面背景随工程快照一起构建和导出。`hmi_project_check` 的 `page_background_resource_error` 会给出 `pageId`、`propertyPath` 和 `resourceRef`。核对原文件位置后恢复原资源，或按用户要求替换成图库查询命中的图片，再重新检查和构建。

交付说明至少列出首页与目标分辨率、设备/驱动/地址配置、需要现场确认的网络参数和权限激活、资源清单、实际执行的验证。演示数据与真实设备配置分开，禁用未经确认的输出写入；不因生成项目而扫描公司网络、下发 PLC 写入或启动部署。

`.xdp` 是可选的原生编译交付物，不能替代可编辑源文件。无程序时交付源工程并明确未编译；有设计器时按 [原生命令行](../verification/designer-cli.md) 生成编译产物和新报告。目标机的运行器、采集驱动、系统资源、授权与硬件配置是部署环境，不属于 AI 离线生成所需依赖；目标机实际运行/PLC 采集必须另行验收。

依据：`src/document/SourceProjectManifest.cpp`、`src/document/SourceProjectStorage.cpp::saveProject/cloneProject`、`src/document/SourceProjectBuilder.cpp`、`src/document/ProjectStorage.cpp` 及 `src/ai/workspace/HmiAgentQualityGateService.cpp`。
