# Lua 按钮示例

复制整个目录并在 TouchNet HMI Designer 打开 [project.tnp](project.tnp)。从设计器开启本机仿真，点击确认按钮。状态标签从 `WAITING` 更新为 `ACKNOWLEDGED_V2`。

配对脚本 [home.lua](pages/home.lua) 使用 `onClickack_button()` 更新 `ack_status`。示例来自实际技能包的原生工程，使用本地页面控件。
