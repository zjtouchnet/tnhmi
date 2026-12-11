# 系统、HMI、时间与语言

字段位置是 `settings.site`，值为字符串。全量枚举/范围查 [SiteSettingsTypes.h](../../catalogs/source-contracts/designer/src/workspace/SiteSettingsTypes.h.txt) 的 `siteSettingDefinitions()` 和相应 helper；下述给出生成时必须理解的关联。

- 工程版本 `project_version` 与设计器程序版本分离；现场标识 `dc_loc_id` 不替代设备 ID。`sys_name` 是运行系统名；`sys_logo/sys_logo_icon` 应引用工程可交付图片。
- `current_lang` 用支持语言 ID（如 `cn/en`），不是任意语言名称。语言目录为 `projectLanguageCatalog()`；页面文案翻译、字体资源仍按页面/资源文档配置。
- `sys_runtime_home_mode` 支持 `empty/single/pad/flow`。它是运行主界面呈现方式，不是页面类型，也不能替代主页面 uiCode 配置。
- `sys_log_level` 为 `none/error/warning/info/debug`，控制运行日志；不创建操作审计或报警历史。
- `sys_alarm_backlight_enabled` 控制报警背光；`sys_backlight_timeout_enabled` 与 `sys_screensaver_*` 控制超时/屏保。`sys_screensaver_window` 必须匹配可打开页面/系统窗口。`sys_startup_macro_enabled/command` 使用产品的宏命令语法，保留已有命令，不把任意 Lua 函数名直接填入。
- `sys_auto_logout_enabled/timeout_minutes` 控制空闲登出；权限仍由 [security](security.md) 决定。`sys_hide_mouse_cursor/sys_cursor_size/sys_hide_settings_toolbar` 是运行外观。`sys_show_comm_failure_broken_link` 控制通信失败显示，不改变采集重试。
- `hmi_model` 是实际硬件型号，不是页面分辨率的别名。新建只使用 `catalog.py settings search hmi_model` 返回的型号值；不能按 1024 像素宽编造 `TS1024`，也不能沿用旧表中的型号来推断当前选项。`hmi_orientation` 与型号决定新建页面的默认尺寸。用户指定的单页尺寸另写 `.tui.pageWidth/pageHeight`，可以不同于硬件默认尺寸；交付时核实显示适配，不为凑尺寸改变型号。修改既有工程保留其型号，未知/旧型号需报告待核实，不能自动改成当前首项。`hmi_station_id` 与采集设备站号、Modbus 服务站号分别配置。
- `hmi_communication_delay_seconds` 为启动采集前等待。`ntp_enabled/server_address/interval_sec` 都带 `ntp_` 前缀；`timezone_name` 为目标时区，不能把开发机时区写死当业务要求。
- `auth_mode` 使用定义表中 `siteSettingAuthModeCard/Password()` 返回值，`rfid_type` 支持 `default/keyboard_input/keyboard_hex/virtual_keyboard/com_dk25_st/com_DK16CD`，区分读卡输入形式与用户权限。

新增工程仅填用户需要改变的值，其余可由产品默认值加载；修改工程保留既有设置。源码的默认启动宏/屏保名称可能来自模板，目标工程没有相应页面时不能把默认名称当已实现业务。

依据：`src/workspace/SiteSettingsTypes.h`、`SiteSettingsRepository.cpp::loadSiteValuesFromJson/siteValuesToJson`；运行端按 `site_sys_setting_l` 读取站点值。该配置可直接生成，硬件背光/RTC/读卡等行为要在对应设备上验证。

## 系统动作

用 `hmi_capability_query` 查询确切的 `actionIds`，例如 `["system.action","action.alarm.export"]`。对 `action.*` 条目，返回的 `interactionAction` 指定应写入步骤的动作类型。目录映射到 `window.open`、`control.update`、`command.execute` 等专用动作时，再查询所返回动作的参数。

当返回 `system.action` 时，`parameters.config.actionId` 使用原始 `action.*` ID。目录 `parameters[].name` 对应 `config.arguments` 的键名，`target.bindingKey` 对应 `config.target` 的键名。`value_source` 参数使用原生值来源对象，设备目标使用已保存的真实设备 ID 字符串。按目录填写要求的目标和参数。

```json
{
  "actionId":"action.alarm.export",
  "arguments":{"destination_path":{"sourceType":"constant","constant":{"value":"<授权测试输出路径>"}}}
}
```

按组确认报警用 `action.alarm.acknowledge_group` 与 `target.alarmGroupId`，值来源指向实际报警组的运行时编号。取消打印任务用 `action.print.cancel` 与 `target.printJobId`，值来源指向当前排队任务的 ID。验收时分别核对按钮保存后的动作、实际输出文件或任务状态。
