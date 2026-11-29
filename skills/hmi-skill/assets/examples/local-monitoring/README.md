# Local HMI 压力监控示例

复制整个目录并在 TouchNet HMI Designer 打开 [project.tnp](project.tnp)，使用本机仿真。

- 压力点为本地 `LW0`，仿真范围为 20–100，关联 80 高限报警与周期历史采样。
- 运行和停止按钮操作本地命令点 `LW2`，可观察命令反馈。压力仿真继续运行。
- 原生工程包含 [本地点表](device/local_hmi.json)、[仿真设置](simulation.json)、[页面](pages/overview.tui) 和 [配对 Lua](pages/overview.lua)。

该工程来源于实际技能包的本地压力示例。报警是否触发和历史是否落盘，以本次本机运行观察为准。
