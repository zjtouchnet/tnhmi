# Lua 推理与播放器输出接口

`CTNLuaInfer`、`CTNLuaPlayer` 是当前发布目录中的真实 Lua 类型。完整签名用 `lua_api.py <类型>.<方法>` 查询；示例在技能内 `catalogs/lua/api_examples_v2_src/`。本文依据随包 `source-contracts/runtime/src/runtime/runtime_lua_media.inc.txt`，不是任意 C++ 内部函数开放给 Lua。旧安装程序未必已有新增绑定；在可选媒体功能的局部函数中先检查 `type(CTNLuaInfer/CTNLuaPlayer)`，不要因此中断页面的其它业务注册或假定所有运行包一致。

## 创建、绑定与生命周期

- `CTNLuaInfer()` / `CTNLuaPlayer()` 创建辅助 userdata，**不创建页面控件**；`new/new_local/.call` 同样有 GC 回收。普通脚本让 GC 管理，不手工 delete。公开 `delete()` 只销毁辅助对象，不销毁控件；删除后继续调用会抛 Lua 参数错误。
- `setWnd(dialogName, cid) -> boolean` 绑定已有的 `inference` / `video` 控件；页面名可用 `ui:getDialogName()`，空串表示当前宿主。播放器及 Linux 推理访问必须在 GUI 脚本线程。
- Linux 推理和播放器绑定采用弱引用。错误类型/不存在的 ID 会绑定失败，并清空此前绑定；页面关闭后 `isValid()` 为 false，不能保留包装器继续操作已销毁控件。
- `lastError() -> string` 是最近调用/异步控件错误；不是返回值成功就不需要核查异步工作状态。

## 推理的跨平台限制与输出

Windows 等非 Linux 分支是同名空实现：`isSupported()` 返回 false；`setWnd/isValid/start/stop/setEnabled` 可以返回 true，但没有真实推理工作；`isEnabled/isRunning` false，`getResult()` 是字符串 `"{}"`，`getCount()` 为 0，`getClasses` 成功且空表。不要把这些 true 当成识别成功。Linux 的 `isSupported=true` 只表示存在实现，不证明模型、运行库、设备或输入就绪。

| 方法 | 参数与返回 | 关键含义 |
|---|---|---|
| `start()` / `stop()` | boolean | 开始请求 / 停止并清结果；开始成功不等于产生了有效结果 |
| `setEnabled(enabled)` | boolean 参数，boolean 返回 | 必须是 Lua true/false；数字 0/1 或字符串不是该接口的参数类型 |
| `isEnabled()` / `isRunning()` | boolean | 启用标志与工作线程状态不是同一件事 |
| `getResult()` | string | 当前 JSON 快照，Linux 有效结果包含 type/frameId/count/classes；无有效快照可为 `{}` |
| `getCount()` | number | 快照 classes 项数，不是启动次数 |
| `getClasses(help)` | CSelectHelp 输出对象，boolean 返回 | 重置原表，字段固定为 id/label/confidence/x/y/width/height；分类无框时坐标字段为空 |

`getClasses` 要求真实 CSelectHelp userdata，普通 Lua table 会产生参数错误。调用会重置旧数据，不要误传需要保留的结果容器。返回 false 时先检查绑定及错误，不继续发布旧结果为新结果。

```lua
local infer = CTNLuaInfer()
if not infer:isSupported() then
    if not ui:set("inference_status", "此运行平台不执行真实推理") then
        print("inference_status 控件不可用")
    end
else
    if infer:setWnd(ui:getDialogName(), "infer1") then
        local resultRows = CSelectHelp()
        if infer:getClasses(resultRows) then
            -- 此时才按0基行索引访问输出字段；空表不是错误，也不是识别到目标。
            for row = 0, resultRows:rows() - 1 do
                print(resultRows:valueString(row, "label"), resultRows:valueString(row, "confidence"))
            end
        else
            print(infer:lastError())
        end
    else
        print(infer:lastError())
    end
end
```

上例要求工程中确有相应控件，不能在缺控件时报告 UI 输出成功；也没有启动模型或执行摄像头/PLC 操作。Grid 输出继续依照 [对象和表格](lua-objects-and-tables.md)，不把输出对象当 JSON 字符串或普通 table。

## 播放器接口

| 方法 | 参数与返回 | 关键含义 |
|---|---|---|
| `play()` / `pause()` / `stop()` | boolean | 对已绑定 video 操作；需要有效源与可用播放后端 |
| `seek(seconds)` | number 秒，boolean 返回 | 允许小数；必须有限且在0..2147483647，负数/NaN/超范围会抛参数错误 |
| `fastForward(seconds=10)` | number 秒，boolean 返回 | 默认10秒；参数边界同seek，不要把毫秒直接传入 |
| `setFile(filePath)` | string，boolean 返回 | 切换到文件模式并立即请求播放；不是只保存一个配置值，不要作为无副作用能力探针 |
| `getPosition()` / `getDuration()` | number 秒 | 绑定失效返回-1；有效但未知/未开始时可为0，0不证明已经有视频帧 |
| `isPlaying()` / `isPaused()` | boolean | 不能替代真实图像帧/声音验收 |

由 `video` 控件的文件模式显式引用、已随当前 XDP 打包的相对视频可以直接打开。同一个相对路径也可传给 `setFile()`。其它文件以运行端工程所在目录解析，需随交付提供。实时流继续播放可回到实时位置，不保证保持文件式的暂停位置。错误处理区分：参数类型/范围错用 `pcall` 捕获；正常调用返回 false 用 `lastError`；异步管线错误也需后续状态核对。不要给 CTNLuaPlayer 编造 `isSupported`（仅推理类型发布了该方法）。

## 证据边界

源码核对和本机隔离的原生 media smoke 已覆盖绑定、错误类型、销毁后的弱引用、数值参数拒绝、Windows 推理空实现与 CSelectHelp 输出形状。未使用真实视频文件、流、模型、摄像头或目标 Linux 硬件；这不是播放和识别的实机验收。
