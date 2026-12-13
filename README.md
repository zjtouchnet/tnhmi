# TouchNet HMI 工程技能

主分支提供 [完整技能 550](skills/hmi-skill)，包含 2,594 个文件。支持工程对象查询、模板继承、跨步骤绑定、整轮撤销和本地验证。大型工程可以复用页面、脚本和引用分析结果，重复定位时可选用私有增量索引。

[下载主分支源码 ZIP](https://github.com/zjtouchnet/tnhmi/archive/refs/heads/main.zip) 后，取出 `skills/hmi-skill` 整个目录。需要单独的技能 ZIP 时，将该目录连同顶层 `hmi-skill` 文件夹一起压缩。也可下载[已发布的历史版 v536](https://github.com/zjtouchnet/tnhmi/releases/tag/v536)。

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
| [WorkBuddy](https://www.workbuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Skills-Market) | 桌面版「技能 → 添加技能 → 上传技能」，选完整 ZIP | 支持从 `.agents/skills/` 导入 |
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
