# 低压供气机组 · SVG 仪表盘

用正式设计器打开 [project.tnp](project.tnp)，进入 [pages/overview.tui](pages/overview.tui)，运行后观察三块表和对应的文字 LCD。[首页预览](preview.png) 为设计器静态初值。所有读数均为教学数据，无需外部设备。

| 仪表 | 系统图库短名 | Local HMI | 图面量程 |
|---|---|---|---|
| 气路压力 | `gauge_industrial_pointer.svg` | LW0 | 0–100 kPa |
| 电机负载 | `hud_dual_layer_instrument.svg` | LW2 | 0–100 % |
| 转速 | `hud_vortex_blade_gauge.svg` | LW4 | 0–9000 r/min |

[页面](pages/overview.tui) 使用系统图库 `00_常用/06_仪表盘` 的完整图片预设。每组 `picture` 与 `lcd` 读取相同的 UINT16 字，图内参数 `value` 驱动指针或圆环。[页面脚本](pages/overview.lua) 在初始化和每秒定时回调中写入本地 LW0、LW2、LW4，36 秒一轮。不要同时启用其他写入源。

复用时先从目标端图库核对短名、单位、量程和绘制绑定。更换数据源时移除示例初始化及定时写入，成对修改表盘和 LCD 的读绑定。不要把教学写入改到外部设备。用两个不同读数核对图形与显示值，详见[验证记录](verification-summary.json)。
