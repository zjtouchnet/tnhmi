# TouchNet HMI AI 技术库

用于 TouchNet 组态软件的 AI 编写技能与技术示例。通过自然语言描述组态需求，辅助完成 PLC 点位配置、Lua 脚本编写和工程保存。

## 技术文档

- [Local HMI 批量建点与 Lua 保存](docs/ai-local-plc-lua-workflow.md) — 一次提交点位与仿真参数，使用回执中的实际点位 ID 编写页面 Lua，并通过回执确认保存。

例如，可以让 AI 在本机仿真工程中创建一个流量点，再复用页面上的按钮，读取流量并显示倍率换算结果。
