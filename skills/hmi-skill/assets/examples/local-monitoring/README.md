# 从零学习：本地压力监控

![设计器验证预览](preview.png)

本目录包含完整工程、预览图和 `verification-summary.json`；学习和复制工程不依赖技能库外的目录。验证摘要区分已验证内容与未验证行为。

这是一个完整、可继续编辑的源工程，不需要 PLC、外部服务或图片库。它展示三个实际关联：本地地址值驱动数值显示、按钮常量写入另一本地地址、压力点位同时关联高限报警和采集历史。生成过程只使用本技能包中的文档与静态目录，没有查询源码仓库、MCP 或 TN 程序。

## 需求与画面

需求：在一页 1280×720 监控画面显示压力，模拟其在 20–100 kPa 范围内变化；80 kPa 为报警高限；记录每秒压力历史，保留七天。另给两个按钮演示运行/停止命令，以及相应数值反馈。

布局分配：上方标题和数据来源；左半宽 558 的压力区；右半宽 584 的命令区；下方规则说明；最下方留空给系统报警条幅。颜色以深蓝标题、青绿压力、灰蓝命令为主，13 个原生可编辑控件，不是页面截图。

运行/停止是**独立的本地命令演示**，没有绑定到压力仿真开关。画面明确说明停止不让仿真波动停止，避免把不存在的控制逻辑暗示给使用者。

## 文件分工

| 文件 | 它负责什么 |
|---|---|
| [project.tnp](project.tnp) | 工程身份、首页、目录，以及压力历史任务和高限报警规则 |
| [device/local_hmi.json](device/local_hmi.json) | 固定本地设备 0；压力点 1001 位于 LW0；命令点 1002 位于 LW2 |
| [simulation.json](simulation.json) | 仅对压力地址 0/LW/0 配置整数往返仿真 |
| [pages/overview.tui](pages/overview.tui) | 控件位置样式、两个 lcd 读地址、两个按钮 Interaction V2 写动作 |
| [pages/overview.lua](pages/overview.lua) | 配对脚本，当前仅说明，无运行逻辑和外部调用 |

本地设备文件中的 members 为空，因为当前本地加载分支不恢复成员；本例直接用地址绑定和 pointId 引用。没有复制驱动 DLL，没有保存真实 IP、用户密码和现场设备信息。

## 从需求到字段

### 1. 定义压力点

设备 ID 是字符串 `"0"`。压力稳定点位 ID 是 `"1001"`，业务名 Pressure，`segment:"LW"`，`address:"0"`，`dataType:"UINT16"`，`length:1`。address 不是 `"LW0"`，因为段已经单独保存。

顶层 sampling.periodMilliseconds 与 fields.get_cycle 均为 1000。pointId 用于报警/历史引用，直接 lcd 绑定则保存地址；二者并不自动互相替代。readWrite 表示地址能力，本例压力控件仅配置读取。

### 2. 产生模拟值

simulation.json 的对应记录使用 `simType:"integer"`、`mode:"cycleBidirectional"`、defaultValue/min/max 为字符串 `"25"/"20"/"100"`，freq 为整数 1000 毫秒。不要把 min/max 写成数字 20/100，当前仿真编译器按字符串读取这几个值。

文档给出了模式和上下界，却没有定义每次变化步幅和到首次峰值的精确时刻。因此本例验收观察值处于范围内并变化，不承诺经过具体秒数一定触发高限。

### 3. 绑定显示

pressure_value 是 `widgetType:"lcd"`，props.readDevice 指定设备 0、LW、地址 0、UINT16、length 1、bitStart -1；props.source 同步类型长度。value="25" 只是离线设计预览初值，不是伪造的实时采集证明。

command_value 使用相同字段结构，地址改为 2。控件位置宽高在顶层，textStyle 在 props 内，不能把目录中的 defaultSize 或 size.width 原样当页面字段。

### 4. 让按钮产生业务效果

start_local/stop_local 分别声明 click 事件。步骤 actionType 为 variable.write，target 是本地 0/LW/2；`write.algorithm` 是带点的完整属性键，type=writeConstant，config.writeValue 是 constant ValueSource，value 分别为 JSON 数字 1 和 0。

因此每次点击应让右侧读取同地址的数值同步为 1 或 0。按钮的普通 writeDevice 关闭，写入只来自已声明的动作；不再添加 Lua 点击函数，避免重复触发。

### 5. 接报警和历史

project.tnp.events 中报警 sourceKind=point，引用 deviceId=0/pointId=1001；trigger 为 >=80，monitorDelayMs=1000。配置底部条幅、七天事件日志、禁用声音和写设备通知。

project.tnp.history.groups 中 pressure_history 也引用 0/1001，以 periodic 模式每1000毫秒采样，目录 data/history，保留7天。该配置是实际历史任务；页面的“历史记录”label 只是说明，不是历史查询控件。本例没有冒充显示已经产生的历史曲线。

## 怎么使用与验证

1. 把整个 local-monitoring 目录复制到新的工作目录。技能包可以不在同一位置。
2. 使用包内 `scripts/hmi.py check <复制目录>/project.tnp` 做离线基础检查。
3. 有设计器时，使用包内 verify 命令并传入用户安装的设计器路径；可加 --build。也可直接打开 project.tnp。
4. 按设计器的本地仿真执行流程运行，观察下列预期结果。原生编译通过也不等于这些交互已执行。

验收清单：

- 页面显示完整，两个数值区和运行/停止按钮无重叠，底部给报警留有空间。
- 压力值来自 0/LW/0，在配置范围内随仿真变化，而不是一直停在预览初值25。
- 点运行后命令值变1，点停止后变0；压力仍继续变化。
- 压力满足高限条件后出现配置的报警呈现；低于高限后的事件状态按运行器处理。
- 历史服务实际生成记录，可读取对应压力点和时间戳；不存在记录时不能仅据文件配置宣称采样成功。
- 整个例子没有外部设备、真实 PLC 写入或网络请求。

本次生成已经通过离线 basic check：1页、13控件、1设备，无错误与警告。设计器渲染、编译、按钮执行、报警触发和历史记录由后续原生验收确认；该初始结果不是最终原生验收结论。

## 常见改造练习

**让报警容易复现。** 把 simulation 的 mode 改 static、defaultValue 改字符串 "85"，在仿真执行环境重新加载；应在条件延迟后满足高限。再改为 "60" 重复验证。不要只修改 lcd.value，它仅改静态初值。

**压力高限改90。** 改 project.tnp 中 alarm_pressure_high.trigger.value 为数字90，同时改页面 pressure_range/alarm_note 文案和报警 message。只改文案不会改判定逻辑。

**压力地址改LW10。** 同时改 device 的点1001.address、simulation对应address、pressure_value.props.readDevice.address 为字符串"10"。报警和历史仍引用点1001，无需改稳定ID。若以后增加直接地址事件也须更新该直接地址。

**加第二个温度值。** 分配未占用的十进制pointId，选择不重叠的LW地址，新增仿真记录和lcd。若用REAL32，一个值占两个word，连续地址步长至少2；同步类型、length、模拟float类型，再添加独立报警和历史point引用。不要复用原widgetId或pointId。

**把运行命令改成开关位。** 将命令点和两个动作target改为本地LB地址、BOOL；显示控件应换成有明确 BOOL 支持的指示控件。若用位灯，先处理所需图库资源。不能只把数值控件文字改成“开关”而保持错误类型。

## 本例实际读取的技能资料

- [页面格式](../../../references/pages/page-format.md)、[布局与组合](../../../references/pages/layout-and-groups.md)
- [设备文件示例](../../../references/devices/offline-device-examples.md)、[绑定和值来源](../../../references/devices/bindings-and-value-sources.md)、[仿真](../../../references/devices/simulation-and-monitoring.md)
- [交互](../../../references/logic/interactions.md)、[动作](../../../references/logic/actions.md)、[报警](../../../references/logic/alarms.md)、[历史](../../../references/logic/history.md)
- [lcd默认属性](../../../catalogs/controls/authoritative/lcd.json)、[button默认属性](../../../catalogs/controls/authoritative/button.json)、[动作目录](../../../catalogs/config/interaction_actions_v2.json)

教学工程从这些包内证据向前构建，未调用源码解析程序来事后补齐未知字段。
