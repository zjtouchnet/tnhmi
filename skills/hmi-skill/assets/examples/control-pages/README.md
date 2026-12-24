# 单页控件参考

新建设计从空控件列表开始。先按需求设计设备关系、分区与走管，再按 ID 取用法。不要复制页面、整套设备坐标或管网。即使同一行业，也应独立规划示意图，实际工艺次序和现场图纸优先。先用 `python scripts/example_brief.py control-pages 页名 --id 控件ID --pattern`，完成新工程后运行 `python scripts/hmi.py check 工程目录 --new-design`。已有工程和指定模板保留原布局。

在当前工程中按控件取例。每一行都是独立参考页，页间没有跳转。需要哪个控件就读哪个 ID，按当前页面布局组合，不整页导入。用同名 Lua 查数据结构、刷新和反馈，按实际点表重绑。演示写入、测试按钮、样本数、阈值和地址均不得直接带入现场。

| 要解决的问题 | 页面 | 控件 ID 和用途 |
|---|---|---|
| 二态、多态和颜色反馈 | [feedback](pages/feedback.tui) | `pumpLamp`、`tower`、`care` 只读，样本按钮独立 |
| 进度、料位与温度 | [indicators](pages/indicators.tui) | `completion`、`progress`、`fill`、`temperature` 由两组样本切换 |
| 交接表单与设备码 | [handover](pages/handover.tui) | `inspected`、`subjects`、`notes`、`assetCode`，仅本地输入和显示 |
| 工序节点及时间 | [steps](pages/steps.tui) | `stages`、`waiting`、`clock`，进度需 min、max、value |
| 计划与实绩比较 | [output](pages/output.tui) | `grouped` 并排比较，`volume` 三维展示，通常取其一 |
| 质量组成、能耗排名 | [quality](pages/quality.tui) | `mix` 堆叠互斥项，`rank` 横条排序 |
| 负荷变化、状态时长 | [power](pages/power.tui) | `usage` 面积，`share` 环形占比 |
| 补水设备反馈 | [water](pages/water.tui) | `pump` 泵、`valve` 阀、`tank` 连续液位、`lineA` 管道流动 |
| 现场报警与联锁 | [fieldalarm](pages/fieldalarm.tui) · [运行图](fieldalarm.png) · [事件片段](fieldalarm.events.json) | `banner` 现场报警条，`pw_pump` 跳闸，`fa_pressure` 失联，`pw_tank` 低液位。列表确认另查 alarms |
| 循环泵与供回水回路 | [pumpwatch](pages/pumpwatch.tui) · [运行图](pumpwatch.png) | `pw_pump` 右吸上排，`pw_intake` 接 `pw_tee`，`pw_tank` 的液位窗叠 `pw_sight`，`pw_chart` 用本页压差采样 |
| 输送和风冷 | [drive](pages/drive.tui) | `belt` 运行帧、`fan` 转角、`motor` 运行反馈、`load` 负载 |
| 停过多久、先发生什么 | [states](pages/states.tui) | `lanes` 状态区间，`records` 事件时刻 |
| 排程和工单完成度 | [schedule](pages/schedule.tui) | `plan` 甘特，`complete` 进度条 |
| 查看与确认报警 | [alarms](pages/alarms.tui) | `alarmsList` 绑定当前工程事件规则，核对记录权限、确认与解除 |
| 尺寸分布和波动 | [distribution](pages/distribution.tui) | `bins` 直方图，`spread` 箱线图 |
| 逐级损耗、三指标关系 | [yieldview](pages/yieldview.tui) | `funnel` 漏斗，`bubbles` 气泡 |
| 回看时间窗口 | [history](pages/history.tui) | `samples` 历史曲线，示例只保留 90 秒内存数据 |

例如给已有水处理页面加液位、流量趋势与泵反馈，先查 `python scripts/example_brief.py control-pages water --id tank pump`，再从 `process-trends-dark detail --id temperature` 取折线用法。共用目标工程的点位，重设流量单位和坐标轴。只读画面不带启停或写入。

## 脚本依赖

下列 LW 仅供读懂示例。每页独立使用本地 UINT16，跨页引用时按数据用途分配，切勿按相同地址合并。

- output、quality、power 以 LW0 切换班次，distribution、yieldview 用 LW0 选择样本或批次。用真实数据替换样本后同步重算小计、合计和图例。
- water 以 LW0、2、4、6 表示液位、阀、泵、流量。泵阀回读仅演示通路，实际流量取测量点。drive 参考同名脚本中 LW8 至 LW16 的各项反馈和相位。
- states 使用固定时间范围。schedule 以 LW2 表示完成百分比。alarms 需另配项目事件源和存储，演示条件为 LW0 ≥ 80 kPa 持续 1 秒，确认不表示解除。
- history 以 LW2 演示采样，跨班次须使用实际历史源。仅需界面样式时不复制上述写入和初始化。

- 设备名称应放图外，优先使用相邻留白，和底座、法兰、管路及报警框保持间距。重新排版后检查控件矩形和运行截图，不在泵图内叠字。
- 单泵 LOCAL 的 LW8 为供回水压差，按 fieldalarm.lua 的 updateDemoDP 在定时器内从当前值收敛。只由运行反馈定目标，示例运行时 215 kPa，停机时 0 kPa。手停、跳闸均应逐步卸压。确认、恢复不写固定压差。验证起停各取多帧，运行上升、停泵下降、恢复后保持低值，手动重启再升。信号无效显示未知。实测、静压或多泵共管时不要套该模型。
- fieldalarm 配[脚本](pages/fieldalarm.lua)与[事件配置说明](../../../references/logic/alarms.md)。示例限独立 LOCAL。LW2 过载、LW4 失联、LW6 请求、LW8 供回水压差、LW16 液位、LW18 反馈。先恢复条件，再启动、故障演练、确认此条、恢复条件。确认后过载仍锁定，恢复只解锁。只复用页面时去掉演练、恢复按钮及写反馈代码，改用目标工程真实点位和联锁。不要覆盖同地址的其他点。
- pumpwatch 是只读示例。先按 imageSource 查本机系统图库的 8 张 hx_*_flanged.png，缺图时换用接口方向相符的素材并重对法兰。管路始终用原生 pipe，按同名 Lua 检查动画涉及的全部 ID。泵出口经止回阀送板换，末端回水和补水在泵前汇合。示例 LW8、10、16、18 分别为压差、负载、液位、运行反馈。无流量计时动画只表示运行示意，补水支路没有反馈，保持静态。趋势只保留本页采样，移植时核对周期与量程。

选用条件和不适用情况见[选图指南](../../../references/pages/visual-selection.md)。
