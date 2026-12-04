# Lua 脚本流程练习

直接调用 Action、识别非 Map 参数失败并通过真实 Local HMI 绑定读值的独立练习见 [Lua 动作桥接](../lua-action-bridge/README.md)。完整工程位于技能库内，不依赖测试目录。

![运行时验证预览](preview.png)

这是一个完整可编辑工程，从 starter 的原生 `.tnp/.tui/.lua/device` 结构扩展；不是贴到空页面就能运行的片段。把整个目录复制到新的工程目录即可编辑，不需要 MCP、在线查询或固定开发机路径。预览、验证摘要和测试脚本都包含在本目录；维护时产生的外部原始日志不是示例依赖。

## 三条可模仿流程

| 交互 | 代码入口 | 正常结果 / 失败结果 |
|---|---|---|
| 填倍率，点“读取并计算” | `refresh_local_value` → `calculateValue` | 读本地 deviceId=0/LW0，乘倍率后显示；空读数、非法倍率、超界时明确报错 |
| 输入带空白名称，点两个宏按钮 | `normalize_name` / `tn_demo_label` | 使用已发布 `cutil:trim(s,t)`；CIntent code=0/value；空名称 -2、函数异常 -1、显示失败 -3 |
| 点“重填示例表格”，再选择一行 | `load_sample_rows` / `show_selected_row` | 固定两行 CSelectHelp → grid；主动读取 0 基选中行和字段；无选中/越界不读不存在行 |

本地 LW0 由运行器提供，可能为 0，也可能尚无可读数据；例子不写入初始化值，更不把 21 偷偷代替真实读数。表格中的 21/8 明确是纯演示数据，与第一条采集路径无关。只有一个 local_hmi 设备、没有物理 PLC、没有网络调用、没有历史/上报/SQL 写入。

先读 [页面脚本](pages/home.lua)，对照 [页面控件](pages/home.tui) 的 15 个 widgetId。事件注册传全局函数名；回调没有自动位置参数。普通 `normalize_name` 显式检查 CIntent，`tn_demo_label` 直接挂到宿主时同样满足 tn_ 宏约定；后者是本示例自定义宏，不是系统内置函数。没有调用会写设备的 `tn_stable_write`。

## 如何改成自己的逻辑

1. 先改纯函数 `calculateValue` 并补成功/错误输入用例。
2. 修改 UI 值时保持字符串接口、数值转换和失败判断。
3. 改表格字段时同步 `.tui columns[].field`、`addFieldMult` 与 `getValue`，不要只改标题。
4. 新增事件时选正确 `set*Event`，避免重复挂接；复杂任务再读线程专题，不往回调塞无限循环。
5. 接入真实硬件是独立步骤，必须明确驱动、地址、类型、权限与超时，不能只把 deviceId=0 换成任意 IP。

语义文档：[值和错误](../../../references/logic/lua-values-and-errors.md)、[事件](../../../references/logic/lua-events.md)、[对象/表格](../../../references/logic/lua-objects-and-tables.md)、[线程](../../../references/logic/lua-threading.md)、[公共函数/宏](../../../references/logic/functions.md)。

## 离线和原生验证

以下命令从技能包根目录运行；`<设计器>`、`<运行器>` 是验证环境实际可执行文件路径，不能写进工程配置。

```text
python scripts/hmi.py check assets/examples/script-workflows/project.tnp
python assets/examples/script-workflows/tests/check_lua.py
python scripts/hmi.py verify assets/examples/script-workflows/project.tnp --designer <设计器> --output <新验证目录> --build
<运行器> --validate-runtime-project <新验证目录内的project.xdp> --runtime-validation-report <新报告.json> --runtime-lua-smoke
```

第二条是可选测试：需要验证机已有 `lupa.lua51`（不自动下载安装）。它执行 Lua 5.1 语法编译并用明显标识的模拟宿主测试正常/零/空/非法值、宏返回、错误处理、表格选择与重复刷新。模拟 CIntent/GUI 是 Lua table，不能证明真实原生 userdata、表格 GUI 或驱动行为。

设计器验证负责源文件、引用、编译和静态渲染；静态渲染不执行页面 Lua，截图中表格空白不等于填表脚本失败。运行器 `--runtime-lua-smoke` 才会创建真实控件、执行页面脚本及生命周期。本例两个宏按钮带 `replicaTest.kind=controlValue` 测试元数据：该 headless 模式会在独立页面内程序化 click，核对 name_result=`Batch A`，不移动鼠标/键盘。没有单独配置交互测试的控件不会自动验证全部错误分支；本地读取和表格选择的真实交互仍需另验。

此版本验证实绩见 [验证层级记录](verification-summary.json)。不要把 `nativeValidationExecuted=false` 或 native 报告中 `required=false/evidence={}` 的可选检查当成已执行的运行器测试。

本例已通过：offline-basic；Lua 5.1 语法和 16 类模拟分支；设计器原生校验/重载/编译/静态渲染；运行器原生页面脚本/生命周期、两行表格实际渲染、两个宏按钮程序化点击检查（均输出 Batch A）。本地 LW0 读取按钮、交互选行及注入错误分支尚未逐项原生执行，不能把模拟测试冒充这些场景的原生验收。完整报告和截图由维护流程保存在工程之外，复制此目录不依赖它们。

## 独立业务片段

`append_ten.lua` 使用本页真实三列grid及独立append_button，每次追加10行，扫描已有代码后分配唯一编号；保留home.lua原来的两行替换案例。接入时沿用实际控件ID，不能同时注册两条回调。验收两次点击分别+10/+20、编号唯一，异常后可再次执行。

`login_feedback.lua` 补充清空和原生会话反馈；完整认证/错误分支/退出动作见[登录流程](../../../references/logic/custom-login-page.md)，不比较或保存密码。它不是自建认证实现，也未随这次说明执行登录验收。
