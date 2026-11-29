# TouchNet HMI AI 技术库

用于 TouchNet 组态软件的 AI 编写技能。通过自然语言描述需求，辅助配置画面、PLC 点位、Lua 脚本、报警和历史记录。公开版从 TouchNet 实际使用的 `hmi-skill` 222 整理，包含可直接加载的技能、参考资料和原生示例工程。

## 从 GitHub 导入技能

在要使用技能的工程工作目录运行。此命令使用 [Vercel Skills CLI](https://github.com/vercel-labs/skills)，需要 Node.js 22.20 或更高版本。

```bash
npx skills add zjtouchnet/tnhmi --skill hmi-skill -a codex -a claude-code -a opencode --copy
```

| 客户端 | 工程内的技能目录 | 使用方式 |
|---|---|---|
| Codex | `.agents/skills/hmi-skill/` | 用 `$hmi-skill` 指定技能 |
| Claude Code | `.claude/skills/hmi-skill/` | 用 `/hmi-skill` 指定技能 |
| OpenCode | `.agents/skills/hmi-skill/` | 让 AI 加载 `hmi-skill` 后提出需求 |
| 独立 DeepSeek Harness（DSH） | `.agents/skills/hmi-skill/` 或 `.dsh/skills/hmi-skill/` | 上述命令会安装到 DSH 可发现的共享目录。从同一工程目录启动 DSH，要求加载 `hmi-skill` |

只安装到一个客户端时保留对应的 `-a` 选项。独立 DSH 可单独执行 `npx skills add zjtouchnet/tnhmi --skill hmi-skill -a codex --copy`，把文件放入共享的 `.agents/skills` 目录。Codex、Claude Code、OpenCode 和独立 DSH 已用干净工作区验证技能正文加载。

### 其他客户端

在工程目录使用同一条安装命令，把 `-a` 换成所用客户端。以下客户端已核对安装器参数并验证技能文件落盘。

| 客户端 | 安装参数 | 技能文档 |
|---|---|---|
| Cursor | `-a cursor` | [Cursor Skills](https://cursor.com/help/customization/skills) |
| VS Code + GitHub Copilot | `-a github-copilot` | [VS Code Agent Skills](https://code.visualstudio.com/docs/agent-customization/agent-skills) |
| TRAE | `-a trae`，国内版用 `-a trae-cn` | [TRAE 技能](https://docs.trae.cn/ide_skills) |
| Cline | `-a cline` | [Cline Skills](https://docs.cline.bot/customization/skills) |
| Gemini CLI | `-a gemini-cli` | [Gemini CLI Agent Skills](https://github.com/google-gemini/gemini-cli/blob/main/docs/cli/using-agent-skills.md) |
| Qwen Code | `-a qwen-code` | [Qwen Code Agent Skills](https://qwenlm.github.io/qwen-code-docs/en/users/features/skills/) |
| Kimi Code CLI | `-a kimi-code-cli` | [Kimi Code CLI Agent Skills](https://moonshotai.github.io/kimi-code/en/customization/skills) |

例如只导入 Cursor：

```bash
npx skills add zjtouchnet/tnhmi --skill hmi-skill -a cursor --copy
```

同时使用多个客户端时，可以重复传 `-a`。也可以省略 `-a` 按安装器提示选择，或把 [整个技能目录](skills/hmi-skill/) 复制到客户端的技能搜索路径。安装后打开新会话加载 `hmi-skill`。

客户端的技能发现规则见 [Claude Code](https://code.claude.com/docs/en/skills)、[OpenCode](https://opencode.ai/docs/skills)、[DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness/blob/master/docs/subsystems/skills.md) 和 [Skills CLI 客户端列表](https://github.com/vercel-labs/skills/blob/main/docs/agents.md)。

## 接入 TouchNet 组态软件

1. [下载 TouchNet HMI Designer 安装程序（Windows）](http://app.zjtouchnet.com:9999/chfs/shared/%E5%AE%89%E8%A3%85%E7%A8%8B%E5%BA%8F/tn-hmi-design.exe)，安装后在设计器中打开实际工程的 `.tnp`。
2. 从该工程打开 **AI 助手**，进入设计器绑定的项目会话。设计器会加载内置 `hmi-skill` 并提供工程工具。
3. 从下方示例选一条需求试用。让 AI 在项目会话完成修改和保存，再按需要运行仿真。读写权限和当前工程绑定由 TouchNet 宿主提供。

导入 GitHub 技能是外部 AI 客户端的技能加载方式。需要执行工程写入时，使用设计器 AI 会话，或使用已经接入 TouchNet 宿主、确实提供相应工程工具的客户端。独立客户端可以先生成审核方案和 Lua 片段，再将明确的需求交给设计器 AI 助手执行。详情见 [TouchNet 接入指南](skills/hmi-skill/references/connection.md)。

## 示例与资料

- [SKILL.md](skills/hmi-skill/SKILL.md) — 可导入的技能入口。
- [试用请求](skills/hmi-skill/assets/examples/prompts.md) — 可直接用来体验点表、按钮和本地监控工作流。
- [Lua 按钮示例工程](skills/hmi-skill/assets/examples/validated-lua-click/project.tnp) — 验证按钮回调更新状态标签。
- [本地压力监控示例工程](skills/hmi-skill/assets/examples/local-monitoring/project.tnp) — 演示仿真、报警和历史配置。
- [Local HMI 批量建点与 Lua 保存实测](docs/ai-local-plc-lua-workflow.md) — 建点参数、回执和 Qwen27B 耗时对比。

试用原生示例时复制完整示例目录，再用 TouchNet 打开其中的 `project.tnp`，使设计器同时获得配对页面、Lua 和设备文件。
