# TouchNet HMI AI 技术库

用于 TouchNet 组态软件的 AI 编写技能。通过自然语言描述需求，辅助配置画面、PLC 点位、Lua 脚本、报警和历史记录。公开版从 TouchNet 的 `hmi-skill` v242 整理，包含可直接加载的技能、参考资料和原生示例工程。也可以从 [GitHub Releases](https://github.com/zjtouchnet/tnhmi/releases) 下载技能 ZIP。

## 从 GitHub 导入技能

在工程目录中执行以下命令。需要 Node.js 22.20 或更高版本。

```bash
npx skills add zjtouchnet/tnhmi --skill hmi-skill --copy
```

按提示选择客户端。也可以在命令末尾添加表里的 `-a` 参数来指定客户端，同时导入多个时重复传 `-a`。

| 客户端 | 安装参数 | 工程内的技能目录 |
|---|---|---|
| Codex | `-a codex` | `.agents/skills/hmi-skill/` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `-a claude-code` | `.claude/skills/hmi-skill/` |
| 独立 DeepSeek Harness（DSH） | `-a codex` | `.agents/skills/hmi-skill/` |
| [OpenCode](https://opencode.ai/docs/skills) | `-a opencode` | `.agents/skills/hmi-skill/` |
| [Cursor](https://cursor.com/help/customization/skills) | `-a cursor` | `.agents/skills/hmi-skill/` |
| [VS Code + GitHub Copilot](https://code.visualstudio.com/docs/agent-customization/agent-skills) | `-a github-copilot` | `.agents/skills/hmi-skill/` |
| [TRAE](https://docs.trae.cn/ide_skills) | `-a trae` | `.trae/skills/hmi-skill/` |
| [TRAE 国内版](https://docs.trae.cn/ide_skills) | `-a trae-cn` | `.trae/skills/hmi-skill/` |
| [Cline](https://docs.cline.bot/customization/skills) | `-a cline` | `.agents/skills/hmi-skill/` |
| [Gemini CLI](https://github.com/google-gemini/gemini-cli/blob/main/docs/cli/using-agent-skills.md) | `-a gemini-cli` | `.agents/skills/hmi-skill/` |
| [Qwen Code](https://qwenlm.github.io/qwen-code-docs/en/users/features/skills/) | `-a qwen-code` | `.qwen/skills/hmi-skill/` |
| [Kimi Code CLI](https://moonshotai.github.io/kimi-code/en/customization/skills) | `-a kimi-code-cli` | `.agents/skills/hmi-skill/` |

安装后，从同一工程目录启动客户端并加载 `hmi-skill`。Codex 可用 `$hmi-skill`，Claude Code 可用 `/hmi-skill`。

## 接入 TouchNet 组态软件

1. [下载 TouchNet HMI Designer 安装程序（Windows）](http://app.zjtouchnet.com:9999/chfs/shared/%E5%AE%89%E8%A3%85%E7%A8%8B%E5%BA%8F/tn-hmi-design.exe)，安装后在设计器中打开实际工程的 `.tnp`。
2. 从该工程打开 **AI 助手**，进入设计器绑定的项目会话。设计器会加载内置 `hmi-skill` 并提供工程工具。
3. 从下方示例选一条需求试用。让 AI 在项目会话完成修改和保存，再按需要运行仿真。读写权限和当前工程绑定由 TouchNet 宿主提供。

导入 GitHub 技能是外部 AI 客户端的技能加载方式。需要执行工程写入时，使用设计器 AI 会话，或使用已经接入 TouchNet 宿主、确实提供相应工程工具的客户端。独立客户端可以先生成审核方案和 Lua 片段，再将明确的需求交给设计器 AI 助手执行。详情见 [TouchNet 接入指南](skills/hmi-skill/references/connection.md)。

## 示例与资料

- [SKILL.md](skills/hmi-skill/SKILL.md) — 可导入的技能入口。
- [外部设备与点位](skills/hmi-skill/references/external-plc.md) — 设备选型、地址换算、控件绑定和改址核对。
- [试用请求](skills/hmi-skill/assets/examples/prompts.md) — 可直接用来体验点表、按钮和本地监控工作流。
- [Lua 按钮示例工程](skills/hmi-skill/assets/examples/validated-lua-click/project.tnp) — 验证按钮回调更新状态标签。
- [本地压力监控示例工程](skills/hmi-skill/assets/examples/local-monitoring/project.tnp) — 演示仿真、报警和历史配置。
- [Local HMI 批量建点与 Lua 保存实测](docs/ai-local-plc-lua-workflow.md) — 建点参数、回执和 Qwen27B 耗时对比。

试用原生示例时复制完整示例目录，再用 TouchNet 打开其中的 `project.tnp`，使设计器同时获得配对页面、Lua 和设备文件。
