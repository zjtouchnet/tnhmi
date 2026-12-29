# TouchNet HMI 工程技能

**主分支 v629**。用[工业 Blender 建模指南](skills/hmi-skill/references/project/blender-industrial.md)创建可编辑设备，检查四视图并比较精修结果。设计多页组态时，可以按工艺关系布置设备、就近放置反馈与操作，并优先选用同系列图库素材。

[下载 v629 全量技能包](https://github.com/zjtouchnet/tnhmi/releases/download/v629/hmi-skill-v629-full.zip) · [SHA-256 校验文件](https://github.com/zjtouchnet/tnhmi/releases/download/v629/hmi-skill-v629-full.zip.sha256) · [版本说明](https://github.com/zjtouchnet/tnhmi/releases/tag/v629)

**v626**。完整技能位于 [skills/hmi-skill](skills/hmi-skill)。从[任务指南](skills/hmi-skill/references/task-guide.md)选择入口，可用[多页生成器](skills/hmi-skill/references/pages/project-builder.md)创建本地工程，按[采集说明](skills/hmi-skill/references/project/acquisition.md)导入多工作表 Excel 或 CSV 点表。工程已保存但设计器验收失败时，可[单独补验](skills/hmi-skill/references/project/workflow.md#保存后单独验收)，避免重复写入。

**v623**。从零设计多页工程，请先看[多页生成与跨页联动](skills/hmi-skill/references/pages/creation-fast-path.md)。按工艺关系和设备端口[组织新页面](skills/hmi-skill/references/pages/page-compose.md)，按需读取控件和示例。生成后运行 `python scripts/hmi.py check <工程目录> --new-design`，再核对联锁状态、数值和[历史趋势](skills/hmi-skill/references/pages/chart-styles.md)。

**v617**。新增 [17 个独立控件参考页](skills/hmi-skill/assets/examples/control-pages)，可按[用途](skills/hmi-skill/references/pages/control-uses.md)选择趋势图、生产统计、循环泵管路和现场报警等示例。在技能目录运行 `python scripts/catalog.py controls search "现场报警"`，再用 `python scripts/example_brief.py control-pages fieldalarm --id banner` 查看报警条配置。现场报警联动需使用支持该功能的 TN HMI 设计器和运行端。

**v612** 新增 [深色趋势](skills/hmi-skill/assets/examples/process-trends-dark)、[浅色趋势](skills/hmi-skill/assets/examples/process-trends-light)和[同页平面与三维饼图](skills/hmi-skill/assets/examples/energy-share)。参阅[图表样式与数据更新](skills/hmi-skill/references/pages/chart-styles.md)。在技能目录运行 `python scripts/example_brief.py energy-share share --type pie-chart pie3d-chart` 可按控件提取配置摘要。

**v611 新增[开关与反馈选型指南](skills/hmi-skill/references/pages/control-choices.md)。** 界面切换直接使用内置开关，机械开关按机构和档位选图，指示灯默认只读。可打开 [11 页开关示例](skills/hmi-skill/assets/examples/svg-selector)和 [SVG 仪表盘示例](skills/hmi-skill/assets/examples/svg-gauge-panel)查看配置。

[完整技能目录](skills/hmi-skill)包含 2,816 个文件。解压后保留整个 `hmi-skill` 目录，从 `hmi-skill/SKILL.md` 开始使用。

v608 支持从设备清单、布局图和多角度照片生成[可编辑三维场景](skills/hmi-skill/references/project/scene-generation.md)，可拆分机械部件、检查管路并[回放历史动作](skills/hmi-skill/references/project/scene-replay.md)。另见[大工程批量变更与中断恢复指南](docs/batch-changes.md)。设计器与可选摄影测量工具需单独安装。

大工程可按模块生成，遇到输出截断或会话中断时，先检查已保存的进度，再继续未完成的部分。参阅[分批生成与断点续作](skills/hmi-skill/references/project/bounded-io.md)，了解如何用 `hmi.py resume` 核对工程状态，以及用 `--brief` 精简批量操作回执。

使用[采集配置助手](skills/hmi-skill/references/project/acquisition.md)，可整理待确认的设备和点位清单。可按控件查询[动画参数](skills/hmi-skill/references/pages/animations.md)，或根据[三维场景指南](skills/hmi-skill/references/pages/property-scene3d.md)选择草稿、相机和模型实例的编辑入口。已有工程支持模板继承、跨步骤绑定、整轮撤销和增量检索。

## 导入 Agent

在要开发的工程目录里运行。`npx skills` 需要 Node.js 22.20 或更高版本。

```bash
npx skills add zjtouchnet/tnhmi@main --skill hmi-skill --copy
```

按提示选择客户端，或加 `-a` 指定客户端。手工安装时，把解压后的完整 `hmi-skill` 目录复制到下表所示的位置，保持 `SKILL.md`、`scripts`、`catalogs` 和 `assets` 的相对路径。

| 客户端 | 安装方式 | 工程内的技能目录 |
| --- | --- | --- |
| [Codex](https://developers.openai.com/codex/skills) | `-a codex` | `.agents/skills/hmi-skill/` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `-a claude-code` | `.claude/skills/hmi-skill/` |
| [独立 DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/skill/skill-filesystem/README.md) | 使用 `-a codex` 安装到共享技能目录，也可手工复制 | `.agents/skills/hmi-skill/` 或 `.dsh/skills/hmi-skill/` |
| [WorkBuddy](https://www.workbuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Skills-Market) | 桌面版「技能 → 添加技能 → 上传技能」，选完整 ZIP | 5.11.3 默认扫描 `.codebuddy/skills/hmi-skill/`，参见[安装说明](skills/hmi-skill/references/project/skill-installation.md) |
| [TRAE](https://docs.trae.cn/ide_skills) | `-a trae`，国内版 `-a trae-cn` | `.trae/skills/hmi-skill/`，也可用 `.agents/skills/hmi-skill/` |
| [ZCode](https://zcode.z.ai/cn/docs/skill) | `-a zcode`，或在技能页面导入 | `.zcode/skills/hmi-skill/`，也可用 `.agents/skills/hmi-skill/` |
| [OpenCode](https://opencode.ai/docs/skills/) | `-a opencode` | `.agents/skills/hmi-skill/` 或 `.opencode/skills/hmi-skill/` |
| [Cursor](https://cursor.com/help/customization/skills) | `-a cursor` | `.agents/skills/hmi-skill/` |
| [VS Code + GitHub Copilot](https://code.visualstudio.com/docs/agent-customization/agent-skills) | `-a github-copilot` | `.agents/skills/hmi-skill/` |

## 安装设计器并开发工程

1. [下载 TouchNet HMI Designer Windows 安装程序](http://app.zjtouchnet.com:9999/chfs/shared/%E5%AE%89%E8%A3%85%E7%A8%8B%E5%BA%8F/tn-hmi-design.exe?download=1)，按安装向导操作。导入技能和安装 Windows 软件各有独立入口。
2. **设计器内开发**。打开 `.tnp` 后启动 AI 助手，随产品安装的 DSH 和 HMI 插件会绑定当前工程。通过工程工具查询图库、编辑画面和脚本、配置设备点位，并检查保存回执。
3. **从外部 Agent 开发**。打开授权编辑的工程副本，加载 `hmi-skill`，使用 [外部文件模式](skills/hmi-skill/references/project/external-file-mode.md) 和随包脚本修改工程。按 [设计器验证指南](skills/hmi-skill/references/verification/designer-cli.md) 在 Windows 用 `hmi.py verify` 重新加载、渲染与编译。Python 支持辅助脚本，Lua 任务助手还需要可用的 Lua 解释器，具体条件见各任务文档。

外部 Agent 的原生写入由 TouchNet 宿主提供工程授权和可信会话。仅配置客户端的通用 MCP 入口，无法进入该宿主会话。需要当前工程绑定、原生图库搜索或在线运行验收时，从打开的工程进入设计器 AI 助手。图库资源随设计器产品提供，技能库提供查询方法和示例。

## 第一次试用

复制一个完整示例目录，再打开其中的 `project.tnp`。可以先用 Agent 查页面和按钮，要求在副本中改一段按钮文案，随后用设计器重新加载确认结果。

- [Lua 按钮示例](skills/hmi-skill/assets/examples/validated-lua-click/project.tnp)
- [本地压力监控示例](skills/hmi-skill/assets/examples/local-monitoring/project.tnp)
- [动态图创作与数据结构](skills/hmi-skill/references/pages/dynamic-svg-authoring.md)
- [任务索引](skills/hmi-skill/catalogs/task-index.json)
- [设计器连接模式](skills/hmi-skill/references/project/designer-connected.md)

完整目录按任务分段读取。优先从 `SKILL.md` 找到当前任务的查询入口，再读取所需控件、驱动或 Lua 接口。
