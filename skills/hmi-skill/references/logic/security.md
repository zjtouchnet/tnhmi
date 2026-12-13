# 组态本地用户、角色与权限

本地用户是当前 HMI 运行端的 SQLite 账号。由原生用户管理维护账号、改密和权限，通过 `system.user.management` 打开原生界面，通过 `session.login.silent` 做本地认证。用原生接口维护账户，不直接编写 SQL 修改账号表或复制凭据。

TouchNet（ICE）中心 MES 用户属于独立的账号、角色和认证体系。给 HMI 做登录页、账号管理或控件权限时，默认使用本地用户。只在明确要求对接中心且工程已配置实际中心地址时，另按[中心 MES 接入条件](database-actions.md)处理。中心会话和本地 `session.user.*` 独立验收。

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

数值权限 `rightLevel` 为 0–9 的整数。`roleId` 和 `permissionId` 分别区分大小写且唯一，`userName` 不区分大小写唯一。带 `roleId` 的用户和权限必须引用存在的角色且 `rightLevel` 与角色一致。每个用户都需要布尔值 `deliveryRequired`。保留设计器已有的内置账号声明，新用户不得复制 `initialAccountPreset`。`targetKind` 取 `page` 或 `control`，必须有 `pageId`，控件权限还要有 `controlId`。

独立编辑文件后，在技能目录执行 `python scripts/hmi.py check <工程目录>`。先按 `security.users[i]`、`security.roles[i]`、`security.permissions[i]` 定位声明错误。页面或控件不存在、实际权限与声明不一致会另列为警告。按用户要求核对对应 `.tui`，不能为消除警告自动降低权限。检查只读取工程文件，不验证运行端账号或中心会话。

**同步工程字段**。页面权限设在 `.tui` 根级 `rightLevel`，控件权限设在 `widgets[].props.rightLevel`。`security.permissions` 中的权限声明需要与工程实际字段分别保存。生成上述手动启动权限时，将 `manual` 页的 `start` 控件 `props.rightLevel` 设为 3。用户要求整个页面受限时，同时设置该页根级 `rightLevel`。引用 pageId 使用真实 uiCode，controlId 使用实际控件 ID。

用户明确要求“角色、用户、权限声明、页面、按钮同步为 4”时，逐项核对这五处真实字段；不能只把按钮或权限说明文字写成 4，却保留 `.tui.rightLevel:0`。字段一致不证明所有层级已执行授权。仅改权限数值时不要顺带修改未请求的说明文案或其他页面。

**页面准入**。当前配套运行端在载入页面前比较本地会话权限与页面根级 `rightLevel`。访客权限为 0。普通导航和窗口动作目标权限不足时返回 `page_permission_denied`，留在可访问页面。退出或切换到较低权限后，正在显示的受限页面隐藏并停止页面生命周期。让自定义登录页保持公开，回调分别处理身份认证和目标页导航结果。项目部署前用低权限和足够权限的本地账号分别尝试打开目标页，再从已进入的受限页退出，核对画面与回调。

控件 `props.rightLevel`、Toolbar/Dock 条目显示过滤和系统动作的授权各自独立。单独验收动作是否真正执行、数据是否改变。

需要追踪登录、退出及受限操作时，按[操作记录](operation-records.md)加上系统 `__system__/userSession` 和受限控件目标。实际验证错误口令、低权限和足够权限的测试会话，核对日志内的账号、等级和结果。密码只从掩码输入控件临时读取。

`deliveryRequired` 声明交付所需账号，但不自动激活账号；能完整生成待激活工程，不代表可以预先登录。实际账号激活/密码配置遵循运行端交付过程。编辑既有工程不删除用户声明、不降低控件权限、不移除确认步骤。

源 `users:[]` 也不能单独推出“运行端没有任何账号”或“当前会话无法达到某一级”：源声明、已部署账号、登录身份与鉴权设置是不同层。没有实际运行端证据时，把准入结果标为未验证；不要因此擅自创建账号、填凭据或降低页面/控件权限。

运行端本地账号依据 `tn_ai_app/src/database/project_db.cpp::CProjectDb::loadUsers` 和 `src/runtime/runtime_user_manage_dialog.cpp::reloadUsers`。设计器声明依据 `src/document/SourceProjectManifest.cpp::validate`、`SourceProjectStorage.cpp::load/save`、`ProjectStorage.cpp` 的页面 `rightLevel` 序列化和[控件权限属性](../../catalogs/controls/common/security-common.json)。
