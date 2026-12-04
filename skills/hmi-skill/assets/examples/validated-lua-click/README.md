# 外部 AI 生成与修改的 Lua 按钮案例

此目录包含完整原生工程，不依赖其它目录或外部图片。
Space Bunny 实际生成，再仅修改配对 Lua 的返回文案。

- 首页 640×360；按钮 ID `ack_button`、标签 ID `ack_status`。
- 初值 WAITING；全局函数 `onClickack_button()` 通过
  `ui:set("ack_status", "ACKNOWLEDGED_V2")` 修改标签。
- 自动命名约定是前缀直接拼接已有 ID，不能多插入一个下划线。

该工程通过离线检查、设计器重载/编译/静态渲染，以及配对运行器
无窗口 Lua 加载。独立评估副本仅加原有 `replicaTest` 测量配置后，
实际触发按钮，读回 ACKNOWLEDGED_V2，前后图片改变；评估专用配置
**没有放入本工程**。不是模拟回答，也不是只检查 Lua 语法。

这里只证明这个无硬件回调。普通桌面点击、全部 Lua 方法、PLC 和
其它平台仍需各自验证；不要扩张通过范围。
