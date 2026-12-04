# 按采集变量读写 PLC

当项目已经配置采集变量时，优先使用变量编号，避免脚本重复保存设备地址。

- `ui:readByID(variableId)` 返回字符串。
- `ui:writeByID(variableId, value)` 返回布尔值。
- 失败后立即读取 `ui:luaError()`。

不要把变量编号和控件编号混为一谈。
