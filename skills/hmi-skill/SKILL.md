---
name: hmi-skill
description: 为 TouchNet HMI 组态工程制作或调整画面、图库控件、PLC 设备与点位、Lua 事件、仿真、报警和报表。适用于设计器 AI 工程会话，也用于外部 AI 客户端准备可交给设计器执行的修改方案。
---

# TouchNet HMI 工程技能

本公开入口从 TouchNet 的 `hmi-skill` v242 整理。按当前任务选用工作流和参考，工具参数以当前安装版实际发布的 schema 为准。

## 连接方式

- 在 TouchNet HMI Designer 中打开目标工程，从该工程打开 AI 助手。需要确认当前入口、工程或页面时用 `hmi_context`，以绑定的项目和编辑目标为准。地址与类型已明确的本地建点直接走点位工具。
- 外部 AI 客户端先看当前是否已接入 TouchNet 并发布所需工具。只加载技能时，提供可审核方案或 Lua 片段，把提交交给设计器 AI 会话。用户明确授权文件编辑时，才在指定副本处理源文件，并在设计器重开检查。见 [接入指南](references/connection.md)。

## 按需求选择入口

| 任务 | 操作 |
|---|---|
| 修改已有行为 | 复用现有控件与挂接。通过 `hmi_lua_edit_context` 一次获取脚本、控件、必要点位和签名，再用 `hmi_lua_apply` 保存局部修改。常见场景按需传 `query` 查表格追加、回填、树联动或整数校验模板。 |
| 创建空工程 | 设计器提供待创建目标后，用一次 `hmi_project_create` 保存，在回执的 `initialPage.pageId` 继续。仅预览时用 `prepareOnly:true`。详见 [接入指南](references/connection.md#新建工程)。 |
| 新增明确的 Local HMI 点位 | 用 `hmi_local_plc_apply` 一次提交点位和原始单位仿真量程。续写页面 Lua 时，用返回的点位 ID 和实际事件定向读取。 |
| 增加外部设备或点位 | 用 `hmi_device_add` 按已知条件选设备，用 `hmi_external_plc_apply` 批量保存点表，再用保存的 ID 绑定。详见 [外部设备与点位](references/external-plc.md)。 |
| 设计器脚本或单控件事件 | 通过 `hmi_context` 读取当前草稿，以 `hmi_code_propose` 提交候选，确认用户应用和保存的实际结果。 |
| 页面与控件 | 小修改用 `hmi_widget_edit` 提交属性差量。新页面或重复布局用 `hmi_ui_context` 查所需字段，再成组保存。连续数值优先用绑定点位的原生 LCD。复制页面时沿用真实 `sourcePageId`。 |
| 图库 | 先按设备、实体按钮和仪表的用途批量查系统图库，再从候选的预览和放置回执复用已登记的原图与完整状态。纯选图可直接查。详见 [按用途查系统图库](references/project-authoring.md#按用途查系统图库)。 |
| 报警、历史、配方、翻译 | 按需求读取绑定工程数据与对应工具，保留真实设备和点位身份。查询、原生趋势和 CSV 可复用 `hmi_history_csv_install` 返回的契约。 |

Lua 与点位参数见 [Lua 和 PLC 工作流](references/local-plc-lua.md)。页面、资源和运行验证见 [工程编写与验收](references/project-authoring.md)。

## 保存和验证

- 以请求与当前绑定为准，复用原有布局和事件，保留无关字段、稳定 ID 与 JSON 类型。页面源文件是 `.tui` 和配对的 `.lua`，`.xdp` 由构建生成。
- 复用完整回执和当前上下文，只读缺少的契约。写入状态待确认时用原 `operationId` 查结果。Lua 保存回执为 `saveReadback:"passed"` 后继续后续工作。`finishAfterSave` 的模板与回执条件见 [Lua 保存](references/local-plc-lua.md#改已有页面脚本)。
- 大工程按页面或模块保存并验收。用实际回执续做未完成部分。运行验收按需使用 `hmi_run_project` 和 `hmi_runtime_verify`，核对具体页面状态、按钮结果或实际导出内容。
- [试用请求](assets/examples/prompts.md) 提供可以直接放入设计器 AI 助手的示例需求。
