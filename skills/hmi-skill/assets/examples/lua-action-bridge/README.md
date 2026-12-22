# Lua 调用 Action 与真实读绑定

这是可独立复制、打开和编辑的工程。所有必需源文件都在本目录；没有外部设备、图片、网络、数据库依赖或固定开发机路径。工程只使用内置 Local HMI（ID `0`）。

点击“执行测试”后，页面脚本以公开的 `ui:executeAction` 调用 `variable.write`，把常量 41 写到本地 `LW60`（UINT16、长度1）；第二次故意传字符串而不是参数表，返回 false。两个标签显示实际返回值，数值控件通过正常读绑定读取 LW60，不用脚本给数值控件灌期望值。

- [页面](pages/lua_action_bridge_probe.tui) 与 [脚本](pages/lua_action_bridge_probe.lua) 同名配对；自动回调名是 `onClick` 直接拼 `btn_action_probe`，不能多插一个下划线。
- 动作参数的 `target` 是设备地址对象；`write.algorithm` 是带点的完整键。Lua 使用 `["write.algorithm"]`，不是嵌套的 `write.algorithm` 成员访问。
- `writeValue` 是完整 constant valueSource；不能省掉结构或把 Map 编成 JSON 字符串。
- `[params]`、动作目录或 C++ 同名方法不替代页面 Lua 宿主绑定契约；先看 [Lua宿主](../../../references/logic/lua-host-api.md)、[动作](../../../references/logic/actions.md)、[事件连接](../../../references/logic/lua-events.md)。

修改练习：仅把 Lua 的 `constant.value` 从41改成73，并同步相关注释；保持控件、地址、数据类型、回调名及其余文件不变。再次点击应读到73，返回值仍为 true/false。不要修改 `.tui` 的 `props.value` 或在脚本里直接设置数值控件来冒充绑定成功。

本例**会写本地内存 LW60**。首次执行前不要把已占用地址当空白地址；移植到真实工程应先核对占用。不能仅把设备ID替换成PLC就执行，需要另行确认驱动、写地址、类型、权限和现场授权。

## 检查与证据边界

从技能包根目录执行：

```text
python scripts/hmi.py check assets/examples/lua-action-bridge/project.tnp
python scripts/hmi.py verify assets/examples/lua-action-bridge/project.tnp --designer <设计器路径> --output <新验证目录> --build
```

工程生成和编辑不需要安装设计器；原生校验与运行验证需要对应工具。静态导图不能执行按钮逻辑；初始“未执行”不是运行失败。本示例不包含测试器 `replicaTest` 字段或测试期望，不会在普通打开页面时自动写41。

来源页与 Lua 在2026-10-10的真实外部 Qwen 27B 新增、修改测试中，经过原生编译与运行端真实按钮点击：返回 true/false，绑定和独立 Local HMI 快照分别读到41、73；未预种RAM或SQL记录。本版保留原脚本、控件 ID 和 LW60 绑定，数值显示已改为文字式 LCD。

以下交互记录仅适用于改版前的独立目录。本次 LCD 更新重新做了离线检查、原生编译与预览。原独立目录移除了外部设备并改了工程首页/设置，已另外通过深度离线检查、原生重载/clean-room还原/编译及800×480静态渲染，静态看图未见裁切。独立目录也已单独经过运行端程序化按钮点击：返回 true/false、绑定41、Local LW60整数41，源文件保持；测试标注只加在临时验证副本，未放进本例。没有点击后截图，不能把点击前画面当作交互后视觉证据，也不代表完整API/真实PLC通过。验证器实际产生隔离事件库文件，但未预填数据；普通本例配置关闭存储和外部上报。不依赖外部原始日志才能生成和学习。

随包 [preview.png](preview.png) 是点击前的“未执行”画面；[verification-summary.json](verification-summary.json) 保存已核对的独立证据摘要与源文件、工具哈希。摘要明确区分隔离运行候选、当前产品运行端和内置助手验收，不能据此扩大通过范围。
