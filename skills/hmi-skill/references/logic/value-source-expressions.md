# 值源表达式：Lua chunk、返回值与条件门禁

适用于 `valueSource.sourceType=expression/function`、`flow.condition`、输入完整性判断和空串/布尔转换。代码在源控件所在页面的 Lua 环境执行，使用该页的 `ui` 实例；不另建 JavaScript 表达式环境。

## 必须返回值

`expression.code` 与 `function.code` 是**完整 Lua chunk**。运行端直接加载执行，不自动添加 `return`。因此：

```lua
return true
```

可作为自包含的布尔值源。`ui:get('实际控件ID') ~= ''` 是裸比较式，不是合法 Lua 语句；需要写成：

```lua
return ui:get('实际控件ID') ~= ''
```

其中 ID 必须来自本页实际读取。多条件同样显式返回结果，`and/or/~=` 使用 Lua 语法。合法脚本未返回值时得到空值；不能把“执行成功但结果为空”当成 true。

运行端把返回结果交给值源：Lua 布尔 true/false 转成字符串 `1/0`；其它非 nil 结果转换成字符串。`flow.condition` 再按原生布尔转换求值。裸比较式会在加载时失败，产生执行错误；它与正常条件为假的行为不同。

## 输入校验不是程序异常

用户漏填时正常更新页面提示，不使用 `error()`、故意调用不存在的方法或制造语法错误来控制流程。Lua 异常会被运行端报告为“运行时错误”，即使后面配置了错误分支也可能留下全局提示。

一种简单流程是：正常设置空值提示 → `flow.condition` 判断完整输入 → 原生业务动作。无 thenSteps/elseSteps 时，条件为假静默结束当前事件，条件为真继续后续动作；分支步骤存在时的语义以本轮精确动作契约为准。登录还需保留原生认证失败反馈，不能在 Lua 中比较密码。

修改现有步骤按真实稳定 ID upsert，不能在 steps 数组塞入字符串说明或 null 占位；遗漏不会删除旧步骤。先检查实际合并结果的步骤顺序，未确认前不要提交。这里的语言/返回值规则也适用于其它返回值源，不是只有登录使用。

依据：配套运行端 `runtime_action_executor.cpp::resolveV2Value`、`runtime_lua_engine.cpp::CRuntimeLuaEngine::executeChunk`。页面初始化/按钮脚本、值源、动作条件、真实按钮执行是不同证据；编译或静态检查不代替运行端结果。
