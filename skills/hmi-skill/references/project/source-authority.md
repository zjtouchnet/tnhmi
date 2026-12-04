# 依据、版本与维护

本技能由冻结目录快照和后续逐项核对的修订组成，不是当前工作副本的完整镜像。各功能文档标注关键路径/函数，便携包在 `catalogs/source-contracts/` 保存相关源文件的文本快照及摘要；这些只是知识文件，不需要编译，也不需要安装 TN 程序。包内摘要一致只证明文件没有变化，不证明全部接口已经运行验证。

文档的“源码依据”不表示每个C++实现文件都随包。需要快照时先在`catalogs/source-contracts/index.json`按source精确定位并使用其file；没有登记则本包不提供该实现，不能猜`.cpp.txt`路径或递归找一份不存在的源码。优先使用功能文档与已发布Lua签名完成当前任务；实现细节确有缺口才报告，不下载/依赖设计器仓库来生成工程。

依据优先顺序：当前源文件读写和运行代码 → 已验证原生工程示例 → 静态属性/动作/驱动目录 → 辅助 JSON Schema。发现冲突时保留已有合法数据，以实际解析结构判断，不把过时目录当作强制删字段规则。

`catalogs/widget-types.json` 从 WidgetDefaults 名称表与 BCGChartGaugeCatalog 命令表导出，明确区分原生 widgetType 和图表 commandKey。`catalogs/controls/authoritative-index.json` 覆盖该全集的真实默认配置；其 fields 分文件保留每个默认字段的类型和路径组成。默认之外的面板配置见功能文档、field-evidence 和完整源码；旧 controls/controls schema 只作补充。点位驱动从缓存导出的 meta 原文可离线使用，不能代表现场识别或端口配置已验证。

`catalogs/package.json` 的 `designerSourceVersion`、`deviceCatalogVersion` 保留原始导出版本；不能仅因设计器升级就改成新版本。`sourceHashes` 记录冻结导出输入，`filesSha256` 校验当前知识包。后续核对范围、当前来源差异及明确未复核的项目见 [source-review.json](../../catalogs/source-review.json)。未复核差异不能通过重新计算摘要变成“已核实”，也不能据此自动重建目录。原生验证报告单独记录实际程序摘要。

本轮只核对检索、提交/读取契约、页面脚本装载编码、浏览器回调参数及记录中列出的示例流程。示例的 `specific-expected-behavior` 表示预期来自源码与示例流程核对，不表示新增运行证明；`generic-guidance` 必须结合具体任务另定验收条件，不得当作接口实际执行成功的证据。

维护先用 `scripts/maintainer/refresh_catalogs.py --repo <repo> --types-only` 更新真实类型/命令表。再用 `scripts/maintainer/export_native_catalogs.py --repo <repo> --qt <existing-qt-root> --vcvars <vcvars64.bat> --build-directory <new-build-directory>` 编译小型维护工具，执行当前 `makeWidgetSchemaState()`、BCG/Timeline 默认函数和 `siteSettingDefinitions()`。使用产品已有 Qt/VS，不下载依赖、不修改产品 CMake。嵌入真实 widget_default_props 资源；把动态默认时间与维护机时区当作快照值，不当作跨平台常量。该工具更新静态 JSON 和源摘要，二进制仅留在外部维护构建目录，不进入技能包。

只有明确批准的来源快照才运行 `python scripts/maintainer/refresh_catalogs.py --repo <repo> --device-catalog <metadata-cache.json>` 全量刷新；不能在包含无关改动的工作副本上顺手刷新。当前数量从随包索引读取，不沿用旧版本的固定数字。它核验 native-export-provenance 源摘要、产物摘要和当前类型集合；源码发生变化不能沿用旧默认快照。消费者拿到整个 hmi-skill 目录即可离线工作，不需要执行维护导出，也不需要源仓库或 Qt。

只更新来源记录时，先对批准的冻结来源运行 `refresh_frozen_provenance.py --expected-manifest-sha256 <hash>` 查看只读计划，逐项检查后才以同一 `--approved-plan-sha256 <planHash> --apply` 执行。输入变化会拒绝旧计划；该工具不会更新包文件清单。最后复核修改，再用 `refresh_package_manifest.py --skill-version <new-version>` 封装。本轮没有对未核实来源执行全量刷新。

若要分发，使用 `scripts/maintainer/package.py --output <new.zip>`。包内只包含文本知识、示例和辅助脚本，不包含设计器或驱动二进制。维护脚本不会代替功能文档审查。

## 图库与技能分开维护

技能不保存图库内容快照、文件名清单、AI语义索引或旧分组；当前资源存在性、说明、参数和完整状态组均由实际 `hmi_picture.db` 的原生查询返回。缺少工具/数据库时明确报告未查询或未核验，不退回旧结果。工程中的原短名和多态引用保持不变。

产品仍分发系统图库、独立用户图库和原生查询工具。`AI/resources/tools/hmi_picture_catalog.json` 仅是与实际程序/数据库绑定的小型版本计算缓存，不是图片清单，也不放在技能目录中。修改图库不再要求重建技能图片索引。

`catalogs/package.json` 排除整个 `catalogs/pictures`，消费者复制、ZIP、同步及安装输入门禁同时拒绝旧副本。升级已存在的消费目录前，先备份并按明确的目录边界清理旧图库快照，再按完整清单复制技能、更新 DSH 集成回执。案例截图、控件 schema、原名引用规则与多态参数语义继续保留；不要删除产品数据库或用户数据。

固定路径检查针对消费者脚本和 starter 的可移植性，不表示所有维护导出工具能脱离批准的源码/编译环境运行。仅改文档时可调用 `verify_package.py` 模块的 `package_checks(skill, False)` 检查链接、路由、JSON示例和完整清单；完整脚本另含隔离工程创建/修改回归，按实际变化选择。
