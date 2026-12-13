# 循环泵站业务参考工程

![设计器验证预览](preview.png)

本例是一个完整可编辑的 TN HMI 原生工程，用一页展示画面与常用业务配置如何共存。文件使用 `.tnp`、`.tui`、同名 `.lua` 和设备/仿真 JSON；没有 HTML 页面、机器本地资源路径或现场 PLC 依赖。

## 功能覆盖

| 专题 | 本例配置 | 边界 |
|---|---|---|
| 画面与图库 | 1280×720 中文页、储罐标签、单态离心泵图片、4 段独立可编辑管道 | 离心泵图片用于静态展示，管段各自保留可编辑属性 |
| 本地值与动作 | 压力 LCD、标准 switch、启停按钮及刷新回调；地址均为 Local HMI `deviceId:"0"` | 按钮只在配置中写本地 `LW2`，未执行真实设备写入 |
| 报警与历史 | 压力点 `1001` 的 ≥80 kPa / 1 s 报警；同点 1 s 采样、保留 7 天 | 静态配置不证明报警触发或历史记录落库 |
| 配方 | `addressMode:"individual"`；`batchSetpoint` 映射 `LW10`，`rampSeconds` 映射 `LW12`；按钮示范新增本地配方记录 | 不下装 PLC；逐字段地址按 mapping 保存，不用旧枚举 `mapping` |
| PID | PV `LW20`、OUT `LW22`，FLOAT，回路 `enabled:false` | 仅结构示例；没有执行闭环调节 |
| 定时器 | 页面 onDelay 使用本地 `LB0/LB1/LB2`；全局定时器使用 `LB3/LB4/LB5` 且禁用 | 配置和预览不证明现场计时精度 |
| Lua 与安全 | 显式全局回调更新状态标签；operator `rightLevel:3` 且 locked/pending activation | 示例用户不含密码、密钥或 token；Lupa mock 不是 TN Lua 宿主 |
| 项目设置与设备 | `sys_name`、中文、TS156 横屏和实际首页；Modbus TCP/Ethernet 设备 `1001` 保留禁用 | `192.0.2.10` 是文档保留地址；设备 `enabled:false/featureFlags:0`，页面不绑定它，也不发起网络请求 |

只有压力 `0/LW/0` 在 `simulation.json` 中模拟，固定为 85，范围 0–100。其它命令、配方、PID 和定时器地址仍是本地 HMI 内存示例；不存在外部设备采集。

开关与按钮写入 LW2，刷新时只显示命令回读。工程没有独立运行反馈点，不能由 LW2 推断泵已启动或停止。需要确认设备动作时，先核实单独的反馈点，再按[命令与独立反馈](../../../references/project/lua-tasks.md#命令与独立反馈)接入。

## 文件

| 文件 | 内容 |
|---|---|
| `project.tnp` | 工程设置、报警/事件历史、测量历史、individual 配方、禁用 PID、待激活用户与禁用全局定时器 |
| `pages/home.tui` | 画面、局部绑定、Interactions V2 动作与可编辑管道 |
| `pages/home.lua` | 刷新按钮和普通开关都注册 `click`，拨动开关后回读本地 LW2。被动刷新不会触发这个回调。 |
| `device/local_hmi.json` | 本地点位：压力、启停命令、两个配方字段和禁用 PID 的 PV/OUT |
| `device/1001.json` | 禁用的 Modbus TCP/Ethernet 配置示例，无凭据 |
| `simulation.json` | 仅压力点的静态本地仿真值 |
| `tests/check_lua.py` | 原生结构断言与可选 Lua 5.1 mock 分支测试 |
| `preview.png` | 设计器导出的静态画面参考，不是运行画面截图 |
| `verification-summary.json` | `currentStaticPreview` 对应本次静态预览。其余结果为旧版示例的历史记录 |

## 验证

2026-12-13 用 QA 设计器离屏导出当前 `pages/home.tui`，已核对 1280×720 预览中的“本地启停命令 · LW2”和“命令回读：待刷新”。调整四处标题高度后，渲染器检查的 15 项文字均无溢出提示，28 个控件无越界或重叠。静态画面不能证明按钮已执行、设备已反馈或报警已触发。历史报告中的编译、运行结果和旧图哈希仅适用于当时的版本。

从技能目录运行：

```text
python scripts/hmi.py check assets/examples/pump-station-business/project.tnp
python assets/examples/pump-station-business/tests/check_lua.py
python scripts/hmi.py preview assets/examples/pump-station-business/pages/home.tui --designer <hmi_designer.exe> --output <preview-directory>
python scripts/hmi.py verify assets/examples/pump-station-business/project.tnp --designer <hmi_designer.exe> --output <reports-directory> --build
```

第二条需要当前 Python 环境已有 `lupa.lua51`；脚本不会安装依赖，mock 只验证 Lua 逻辑，不执行 TN Lua 宿主。第三条执行原生源码校验、隔离重载、布局渲染并额外编译工程。报告中的 `headlessRuntime.required:false` 仍意味着没有运行时验证。预览仅用于检查布局、文字截断和绘制，不是 PLC 或真实运行行为证明。`verification-summary.json` 区分这些静态/编译证据与尚未验证的运行时行为。

## 可继续练习

- 将压力仿真值改为 60/85，分别检查画面表达与报警配置；这不会替代真实运行器的触发测试。
- 给 `individual` 配方增加字段时，同时增加记录值键、Local HMI 点和独立 mapping 地址，再运行离线检查。
- 只有取得实际 PLC 地址与操作约定后，才可启用 Modbus 设备或更改配方传输目标；不要把文档保留 IP 当成现场地址。
