# 自定义登录页：原生认证、登录结果与退出

适用于组态本地 SQLite 用户的登录、会话显示和退出。用原生认证动作及运行端已有账号。中心 MES 登录属于独立业务，确认需求和 TouchNet（ICE）中心连接后，按中心已发布的认证接口另做。详见[本地用户与权限](security.md)。

## 一次取得所需契约

连接模式先读 `hmi_context`，再向 `hmi_context_prepare` 传真实目标页、`widgetTypes:["label","edit","button"]` 和以下精确选择器。独立文件模式按同一原生契约取精确目录条目，不扫描整个动作或系统变量目录。

```json
{
  "task":"制作登录页及登录后的用户信息页",
  "pages":["实际目标页ID"],
  "widgetTypes":["label","edit","button"],
  "actionIds":["session.login.silent","command.execute","page.navigate","script.execute"],
  "systemVariableIds":["session.user.name","session.user.login_state","session.user.level"],
  "maxBytes":200000
}
```

返回的 `runtimeContracts` 含所选动作完整参数、值源形状、错误分支、系统变量类型及指纹。直接复用；不要再分页读取 `interaction_actions_v2.json` 或 `system_register_catalog.json`。未知动作先定向查知识；精确 ID 不存在就修正该 ID，不猜同义名字。

## 页面与数据

- 账号、密码均为原生 `edit`，显式 `dataFormat:"string"`。账号 `inputMode:"text"`，密码 `inputMode:"password"`；初值为空。其它属性严格按本轮 edit schema，不能给未发布的 `textStyle.unit` 等字段强行写值。
- 登录按钮使用 `session.login.silent`。`userName` 与 `password` 分别读取同页真实输入控件的 `value`：

```json
{"sourceType":"controlProperty","controlProperty":{"controlId":"实际输入控件ID","property":"value"}}
```

- 认证成功后的下一步才是 `page.navigate`，`target` 为真实主页 ID，`navigationMode:"replace"`。认证失败走动作的 `branches.error`，停止事件并显示反馈，不能失败后仍跳转。具体 `execution.onError` 与分支结构取当前选定模型。
- 退出使用 **`command.execute` + `commandId:"system.logout"`**，随后导航回登录页；不存在 `session.logout` 动作。
- 用户信息读取 `session.user.name`、`session.user.login_state`、`session.user.level`。Lua 已发布实例接口为 `ui:getSystemVariable(id)`；登录状态按真实布尔/数值/字符串结果转成“已登录／未登录”，不要把 `true/false` 当业务文案。
- 清空按钮如需 Lua，用 `onClick` 直接拼接真实 `widgetId` 的具名函数，清空两输入框和反馈。不要同时在自动回调与 V2 动作执行同一业务。
- 空账号/空密码是正常校验分支，不能用 Lua `error()` 触发错误分支，否则会出现全局“运行时错误”。可先正常更新空值提示，再用不含 thenSteps/elseSteps 的 `flow.condition` 作门禁；条件为假正常结束当前事件，为真继续认证。表达式代码需要完整 Lua chunk 并显式返回布尔值，例如 `return ui:get('实际账号ID') ~= '' and ui:get('实际密码ID') ~= ''`，ID 必须换成本页真实 ID；此环境有当前页 `ui`。不要把裸比较式当脚本。详见[值源表达式](value-source-expressions.md)。
- 中文反馈和“已登录／未登录”在 Lua 中使用实际 UTF-8 字符，不能写成字面的 `\u672a\u767b\u5f55`。JSON 工具传输的正常 Unicode 转义由 JSON 解码处理，不等于给 Lua 再加一层反斜杠。

## 分批、脚本和账号

1. 新页面及控件先创建并提交，再从返回或定向读取获得真实 ID，随后配置控件间引用。不能把 `tempRef` 当运行期控件 ID。
2. 需要 Lua 反馈/刷新函数时，先用 `hmi_script_read` 读当前页并保留原始 hash，提交增量脚本；同计划内，引用新函数的 `page.configure` / `script.execute` 必须依赖相应 `script.patch`。已存在页面内容和函数保留。
3. 只要求登录页面时，复用运行端已有账号，不顺带新增用户、角色或权限声明。工程的 `users` 声明不等于已启用的运行期账号；账号由原生用户管理激活。当前连接模式允许读取 `security`，但 `project.set.section` 不发布 `security/users/roles` 写入，不能把读取的 section 名照搬到写入，也不能绕过 MCP 改文件。明确要求管理账号时先核对实际工具能力，不能以无效声明冒充可登录账号。源码、提示、日志不得放实际密码或密码比较逻辑。测试账号仅放隔离运行副本。
4. 验收覆盖空账号、空密码、错误密码、正确登录、身份/等级显示、清空和退出。确认页面列表和画布刷新、显式保存后再编译运行。源码提交、静态图与真实按钮执行分别报告。

本机互动验收可在输入步骤断言当前 `pageId`，在后续点击和只读检查中断言实际登录结果、用户级别及控件权限。掩码输入可核对 `echoMode:2`。长度断言应来自确定的合成样本长度。若长度断言失败但原生回执表明已派发输入，先读取实际状态，再继续尚未派发的步骤。

脚本编辑或单控件 AI 事件入口使用 `hmi_code_propose` 交付候选，由用户应用和保存；不要用工程级工具绕过该入口的候选边界。
