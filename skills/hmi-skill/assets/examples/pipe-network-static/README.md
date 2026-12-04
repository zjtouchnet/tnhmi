# 静态管网连接示例

这是一个可继续编辑的原生 TN HMI 工程，用四段独立 `pipe` 控件演示一个三通及其互反端点连接。页面为 `1280×800`，不使用图片、外部资源路径或自定义 Lua 逻辑。

打开 `project.tnp` 后，首页包含左、右主管，向上支管和三通。端点关系如下：

| 管段 | 本地端点 | 对端 | 对端端点 |
|---|---|---|---|
| `pipe_west` | `end` | `pipe_tee` | `west` |
| `pipe_east` | `start` | `pipe_tee` | `east` |
| `pipe_north` | `end` | `pipe_tee` | `north_branch` |

直管方向分别使用 orientation `0`（横向）与 `1`（纵向）；端点身份仍是管型定义的 `start/end`，不会因旋转而改名。各段外宽为 24，三通的主干和支管宽也均为 24。页面中不含 PLC 点位/地址、绑定、交互动作或设备写入。Starter 本地 HMI 设备保留为禁用空骨架，点位数组为空。

`pipe.enable_flow` 全部为 `false`。预览图中可能仍看见管道的静态方向纹样；它不是流动动画，也不代表有压力、介质或现场数据。

![设计器静态预览](preview.png)

目录内容：`project.tnp`、`simulation.json`、`device/local_hmi.json`、`pages/home.tui`、配对脚本 `pages/home.lua`、静态预览 `preview.png`、[机器可读验证摘要](verification-summary.json) 和[验证说明](verification-summary.md)。
