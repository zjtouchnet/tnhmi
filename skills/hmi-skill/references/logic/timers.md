# 定时器与全局计时逻辑

本页介绍地址驱动的timer控件和工程全局计时逻辑，不是页面周期Lua回调。需要周期刷新界面时看[页面生命周期](../pages/lifecycle.md#隐藏子页与周期回调)；它用 `enable_user_timer/user_timer_interval_ms/userTimerScriptBase64`，不要把这些字段放进 `props.timer` 或 `settings.globalTimers`。两种机制都不能用点击事件中的 `while true` 等待替代。

页面 timer 控件的结构在 `widgets[].props.timer`。编辑器写入：

```json
{
  "schemaVersion":1,"description":"运行延时","mode":"onDelay","timeBaseMs":100,
  "input":{"deviceId":"PLC1","segment":"0x","address":"0","type":"BOOL","length":1},
  "output":{"deviceId":"PLC1","segment":"0x","address":"1","type":"BOOL","length":1},
  "measurement":{"deviceId":"PLC1","segment":"0x","address":"2","type":"BOOL","length":1},
  "elapsed":{"enabled":false,"address":{}},
  "preset":{"constant":true,"value":10,"address":{}},
  "reset":{}
}
```

示例中的位/字地址必须与实际设备元数据一致。input/output 是位输入/输出，measurement 是计时中标记位 TI（可写），不是已过去的数值；preset 是预设时间 PT，elapsed 是已过去的数值 ET。`preset.constant:true` 用 value，否则使用 address。计时基准 `timeBaseMs` 与 preset 数值共同决定延时，不把 preset 当毫秒直接填写。

模式包括 `onDelay/offDelay/pulse/accumulatedOnDelay/accumulatedOffDelay`。累计模式需要有效 R 位 `reset` 地址；普通延时不强制 reset。elapsed enabled 时需写入地址。精确地址结构、允许基准值和 scope 见包内 `catalogs/source-contracts/designer/src/workspace/TimerPropertyPage.cpp.txt`、控件默认值源契约。

页面 timer 不绘制计时面板；另用读绑定或真实 `ui:read` 将 Q/TI/ET 显示到标签。不要在 Lua 中模拟等待来替代原生 worker。当前 worker 在创建时缓存 `props.timer`；`ui:setProp(id,"timer",JSON)` 的属性 getter 改变不代表正在运行的计时逻辑重载。修改模式/地址/PT 后保存并重新加载页面，再验证计时。累计模式的 R 被 worker 消费后会自动清零；TI 是布尔计时中标志，不是 ET 数值。合法时间基准为100/1000/60000毫秒，PT 是基准个数。

全局定时器在 `.tnp.settings.globalTimers`：每项 `id/name/enabled/timer`，timer 配置携带同类模式/地址/预设参数，运行时会强制 `scope:"global"`。例如把上述 timer 对象放进 `{"id":"timer_run_delay","name":"运行延时","enabled":true,"timer":{...}}`，不是直接把 timer 放到数组，也不是只放 intervalMs。若仅在页面需要计时，保留页面控件方式；全局计时不应随页面关闭而丢失业务归属。

通过 AI 配置页面定时器时，用 `hmi_capability_query` 查 `timer` 控件。传入 IN、Q、TI、ET、PT、R 的完整地址对象，例如 `timer.elapsed.address`，并使用各自的实际设备 ID、段、地址、类型和长度。ET 启用时提供其写入地址，PT 使用点位时提供其读取地址，累计模式提供 R。普通页面 `readDevice` 和 `writeDevice` 绑定也显式填写 `type`、`length`。

写全局定时器时，先用 `hmi_project_data_query` 读 `settings`。通过 `project.set` 提交 `section:"settings", path:["globalTimers"]`，用已读到的数组保留其它定义，再执行工程检查和回读。验收可在到达 PT 前切到另一页，确认计时完成后两页绑定的同一 Q 点有一致反馈。

运行端优先使用显式 `settings.globalTimers`，只有该设置缺失时才扫描页面 timer 的 `scope:"global"` 兼容配置。空数组也是显式配置，会阻止兼容扫描，因此编辑已有工程不能随手新增空数组而使旧全局计时器失效。

当前源工程编译器会把 `loadGlobalTimers` 得到的数组（包括缺省空数组）写入XDP。新编译工程需要实际全局计时器时，应在 `settings.globalTimers` 写入完整非空定义，不能只给页面timer追加scope后期待兼容扫描。它由运行端项目级manager持有，根页replace后仍计时，但只执行上述五种地址计时模式，**没有任意Lua回调/阶段脚本字段**；ET内部状态在卸载后不保证跨进程恢复，不把它当业务持久层。

需要跨页面持续的Lua业务流程时，使用既有持久父页/标签子页架构，让唯一父页周期回调推进共享真实状态，子页发命令和刷新；见[页面容器](../pages/property-page-containers.md)。根页replace会销毁旧页Lua VM，页面userTimer和ui:run不能冒充项目级后台控制器，返回页时补算也不能证明离页期间真正运行。普通公共函数只是每个调用页中的共享代码，不是共享VM/调度器。控制器架构和DSH当前是否能观察/真实操作子页应分别确认，不把根页按钮验收外推到嵌套实例。

源码依据：`src/workspace/TimerPropertyPage.cpp::applyToState/validate`；`SiteSettingsRepository.cpp::loadGlobalTimers/save`；`src/tests/SiteSettingsRepositoryTest.cpp` 中 globalTimers 往返样本；运行端 `../tn_ai_app/src/widget_factory/controls/timer_control.cpp::RuntimeGlobalTimerManager/RuntimeTimerWorker`、`src/runtime/runtime_timer_smoke_test.cpp`。独立生成时直接写结构，真实计时精度和通信表现留给运行端验证。
