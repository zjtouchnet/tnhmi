# 验证摘要

结论：离线工程检查、设计器原生静态渲染和 `.xdp` 编译均通过。验证针对该目录内的可编辑源工程；`.xdp` 是本次验证产物，不随示例交付。

## 已完成

- `hmi.py check`：`offline-deep` 通过；1 页、6 个控件、1 个禁用本地设备、0 个设备点位；0 errors、0 warnings。
- `hmi.py verify --build`：退出码 0；source validation、clean-room restore、source reload、layout bounds、render all pages 和 release build 均通过。未运行 HMI runtime（质量门记录 `headlessRuntime.required=false`）。
- 原生预览为 `1280×800`。实际检查 `preview.png`：三通西/东/北支口与三段直管均连续衔接，未见接缝空隙、控件越界或遮挡。
- 最终打包的 `.tui` 与 `preview.png` SHA-256 分别为：
  - `home.tui`: `8c10190273a0c814e2a08f0c67085269969c35a687418eec5853358b98f626e4`
  - `preview.png`: `e0fdcd304f7df6c969ed1fbde79f18677d1f403ba3b8ff848e093253253f61ff`
- 使用的设计器 SHA-256：`ace59ce2477b442bcc5103daaf895c1fdb59996a20b7a38211a6797cc4f4d75d`。`.xdp` 编译产物 SHA-256：`26bf95576f331830491cbf24d283b9702136ef8fc19faefcdfc061299124997f`。

## 验证边界

这是设计器原生静态渲染及工程编译证据，不是 runtime、PLC、设备或流动画面验收。预览中可见静态箭头/粒子纹样；虽然所有 `pipe.enable_flow=false`，本次没有运行时间序列来验证动画行为，也不据此声称实际介质流动。
