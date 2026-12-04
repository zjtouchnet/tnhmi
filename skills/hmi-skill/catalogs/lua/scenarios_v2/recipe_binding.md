# 配方字段绑定、原生操作和 PLC 映射边界

使用 recipe_view 和项目配方地址显示、编辑或切换记录；写入 PLC 的配方命令必须由已核对的原生配方流程触发。

## 适用条件与选择建议

需要显示或编辑当前配方记录，并按项目配置把记录应用到 PLC 时使用。配方地址、配方持久化和普通采集变量属于不同数据层。

## 设计器准备

在工程配方配置中确认 recipeId、字段数据类型/长度、数据记录和每个 PLC 目标映射。recipe_view 的 recipeId 必须与该配方一致；showModifyButton、showSwitchButton 和按钮位置由控件属性控制。字段绑定使用 RECIPE.<recipeId>.current.<field>。

## 完整脚本

> 本场景在设计器中完成配置，不需要 Lua 轮询脚本。

## 事件挂接

用 recipe_view 的原生修改/切换操作管理记录；用设计器系统变量选择器建立当前字段绑定。RECIPE.<recipeId>.sys.Selection 是零基选中记录索引，sys.Count 是记录数，sys.Result 是上次命令结果；sys.Command 是写命令地址。

## 正常、空结果和错误结果

recipe_view 显示所选 recipeId 的记录字段；字段绑定跟随当前记录。通过已配置的原生配方流程执行修改、切换或 PLC 传输。

## 常见错误与排查

sys.Command 的命令 1–6 分别为新增、更新、删除、删除全部、写入 PLC、从 PLC 读取；删除类命令和 PLC 传输具有实际副作用。不要用普通页面定时器或复制粘贴的 Lua 直接触发这些命令。执行前核对配方、记录、字段类型、设备目标和操作者权限；用隔离测试项目验证。

## 相关 API

原生 sync_plc 控件
