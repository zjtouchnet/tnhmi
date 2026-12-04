# 用户、角色与权限

设计器连接模式中，`hmi_project_data_query(section="security")` 是只读查询；当前 `project.set.section` 不包含 `security/users/roles`，不能照搬读取 section 去提交，也不能改用文件工具绕过边界。只做登录页面时复用已有运行期账号，不顺带添加账号/角色声明。下面的源码结构用于独立文件模式与理解已存在配置；账号管理能力仍以本轮实际工具为准。

`.tnp.security` 保存**待激活用户声明及权限结构**，不是运行端密码数据库。源校验会递归拒绝安全区中的密码、密钥、token 等凭据字段；新用户必须 `locked:true/pendingActivation:true`。

```json
{
  "schemaVersion":1,
  "roles":[{"roleId":"operator","rightLevel":3}],
  "users":[{
    "userId":"operator_1","userName":"operator","displayName":"操作员","roleId":"operator",
    "rightLevel":3,"deliveryRequired":true,"locked":true,"pendingActivation":true,"remark":"交付时激活"
  }],
  "permissions":[{
    "permissionId":"manual_start","targetKind":"control","pageId":"manual","controlId":"start",
    "roleId":"operator","rightLevel":3
  }]
}
```

数值权限 `rightLevel` 为 0–9；role ID 唯一，userName 不区分大小写唯一。带 `roleId` 的用户/权限必须引用存在角色且 rightLevel 与角色一致。权限 ID 唯一；`targetKind` 为 `page/control`，必须有 pageId，control 类型还必须有 controlId。

**直接编辑工程时同步源字段**：页面权限声明在 `.tui` 根级 `rightLevel`；控件权限在 `widgets[].props.rightLevel`。`security.permissions` 声明不应被当作自动注入这些字段的保证。生成上述手动启动权限时，还需把 `manual` 页的 `start` 控件 `props.rightLevel` 设为 3；如要求整个页面受限，同时保存页面级声明，并明确下面的运行端边界。引用 pageId 使用真实 uiCode，controlId 使用实际控件 ID。

用户明确要求“角色、用户、权限声明、页面、按钮同步为 4”时，逐项核对这五处真实字段；不能只把按钮或权限说明文字写成 4，却保留 `.tui.rightLevel:0`。字段一致不证明所有层级已执行授权。仅改权限数值时不要顺带修改未请求的说明文案或其他页面。

**运行端能力不能混算**：普通控件的 `props.rightLevel` 由控件安全门控处理；当前核对的
`page.navigate`/页面加载链未见目标页根级 `rightLevel` 授权检查，页面级拒绝应保留为程序缺口，
不能用隐藏导航、控件被禁用或源校验通过来证明页面受保护。Toolbar/Dock 的 `buttons[].rightLevel`
用于条目显示过滤，不是通用动作执行授权；父控件权限与具体系统动作自己的鉴权是另外两层。
验收须看真实登录身份和操作/数据结果，不能仅凭菜单项是否显示判定越权或已授权。

`deliveryRequired` 声明交付所需账号，但不自动激活账号；能完整生成待激活工程，不代表可以预先登录。实际账号激活/密码配置遵循运行端交付过程。编辑既有工程不删除用户声明、不降低控件权限、不移除确认步骤。

源 `users:[]` 也不能单独推出“运行端没有任何账号”或“当前会话无法达到某一级”：源声明、已部署账号、登录身份与鉴权设置是不同层。没有实际运行端证据时，把准入结果标为未验证；不要因此擅自创建账号、填凭据或降低页面/控件权限。

源码依据：`src/document/SourceProjectManifest.cpp::validate`（security 校验）；`SourceProjectStorage.cpp::load/save`（用户载入锁定和保存待激活状态）；`ProjectStorage.cpp` 的页面 `rightLevel` 序列化；包内 [控件权限属性](../../catalogs/controls/common/security-common.json)。
