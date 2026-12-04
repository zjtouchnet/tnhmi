# 源工程交付与部署边界

交付回复用简短摘要和真实文件/报告位置；详细设备、资源、验证证据放工程内 README 或报告，不在对话中重放几十段命令输出。列清明确的未验证项，不把“没有观察到错误”当作所有功能通过。用户需要时再展开。

不安装设计器也能交付完整可编辑源工程。交付根目录保留 `.tnp`、pages 指定目录内全部 `.tui`/同名 `.lua`/公共脚本、devices 指定目录内设备 JSON、存在时的 `simulation.json`，以及实际引用的图片/SVG/其他资源。保持相对目录和引用稳定；不可把当前机器的源码目录、临时目录或盘符当作工程依赖。

内置资源名可以引用，但自定义资源不能只写一个不存在的 ID。用户已有的组件/图库资产按 [资源复用](../pages/pictures.md) 保留；自定义图库数据库/二进制资源依产品存储能力处理，不手工伪造数据库文件。设计器尚未支持可靠相对解析的资源路径要明确列为验证项，不能保证“复制即运行”。

交付说明至少列出首页与目标分辨率、设备/驱动/地址配置、需要现场确认的网络参数和权限激活、资源清单、实际执行的验证。演示数据与真实设备配置分开，禁用未经确认的输出写入；不因生成项目而扫描公司网络、下发 PLC 写入或启动部署。

`.xdp` 是可选的原生编译交付物，不能替代可编辑源文件。无程序时交付源工程并明确未编译；有设计器时按 [原生命令行](../verification/designer-cli.md) 生成编译产物和新报告。目标机的运行器、采集驱动、系统资源、授权与硬件配置是部署环境，不属于 AI 离线生成所需依赖；目标机实际运行/PLC 采集必须另行验收。

依据：`src/document/SourceProjectManifest.cpp`、`src/document/SourceProjectStorage.cpp::saveProject/cloneProject`、`src/document/SourceProjectBuilder.cpp`、`src/document/ProjectStorage.cpp` 及 `src/ai/workspace/HmiAgentQualityGateService.cpp`。
