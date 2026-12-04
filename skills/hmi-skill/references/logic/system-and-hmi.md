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
