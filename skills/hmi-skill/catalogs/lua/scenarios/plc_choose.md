# 绑定、Lua 读写和 sync_plc 如何选择

| 需求 | 推荐方式 |
|---|---|
| 控件持续显示 PLC 值 | 控件绑定 |
| 用户点击后读写一个值 | `ui:read` / `ui:write` |
| 已配置采集变量 | `ui:readByID` / `ui:writeByID` |
| PLC 到 PLC 连续块传输 | 原生 `sync_plc` 控件 |

周期显示优先使用绑定。Lua 只承担按需逻辑，写入失败后读取 `ui:luaError()`。
