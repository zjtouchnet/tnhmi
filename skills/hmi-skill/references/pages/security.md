# 控件安全、许可和操作反馈

控件顶层 enabled/visible/readOnly 表示初始状态；`props.rightLevel` 是用户操作权限分类；`props.security` 是附加操作规则。页面根 rightLevel、用户角色和控件规则必须协调配置，详见技能的用户权限分类。

## security 字段

| 功能 | props.security 字段 | 类型/含义 |
|---|---|---|
| 最小按下时长 | minimumPressTime、minimumPressTimeSeconds | 布尔；秒数，默认 0.1 |
| 操作前确认 | confirmBeforeOperation、confirmTimeoutSeconds | 布尔；秒数，默认 10 |
| 地址使能 | enableByValue | 布尔 |
| 使能来源 | enableDeviceId、enableSegment、enableAddress、enableType、enableLength、enableBitStart | 真实读地址；BOOL 默认，长度至少 1，未取位为 -1 |
| 使能状态 | enableState | 布尔，默认 true |
| 失能行为 | disabledBehavior | `ignore` 或 `disable` |
| 操作后权限状态 | cancelRestrictionAfterOperation | 布尔 |
| 无权限反馈 | promptPermissionDenied、hidePermissionDenied | 布尔 |
| 声音反馈 | soundEnabled、sound | 布尔；当前 UI 声音项 `beep` |

编辑器将最短按下与确认对话设置为互斥：加载时最短按下启用会抑制确认项。因此离线新配置只选一种，避免设两个 true 后期待两者同时执行。

enableByValue 为 true 时，设备、段、地址不能留空；该条件是附加使能，不是设备数据写目标。不要把安全地址强行复用为控制输出地址。隐藏无权限控件只是界面反馈，真正操作行为仍由运行器权限规则决定。

`rightLevel` 从工程/包内权限目录选择，不能把用户名、角色显示名称写入该整数。复制控件时保持预期安全规则；批量美化不应清空 security。

## 源码依据

- `src/workspace/CommonSecurityPropertiesPage.cpp`：构造、`loadFromItem`、`applyToState`、`validate`。
- `src/workspace/ControlPropertiesDialog.cpp`：`buildSecurityTab`，某些位操作模式隐藏安全页的逻辑。
- `src/common/RightLevelCatalog.h`：权限分类。

离线检查可确认字段和地址引用；按下时长、确认超时、拒绝操作及声音效果需要实际运行验证。
