# 文本、字体和页面多语言

## 文字样式

多数文字控件使用 `props.text` 或自己的内容字段；样式放在 `props.textStyle`：

```json
{
  "text": "压力 MPa",
  "textAlign": "right",
  "textStyle": {
    "family": "Microsoft YaHei UI",
    "size": 12,
    "bold": false,
    "italic": false,
    "underline": false,
    "strikeOut": false,
    "color": "#1F2329"
  }
}
```

这段结构适用于 label 的常见外观。不同控件的对齐字段可能在 `textStyle.textAlign/verticalAlign` 或表格 `bodyTextStyle/headerTextStyle`，应读对应类型资料。不要全局递归替换所有叫 `size` 的字段。

`displayName` 不等于控件显示文字。修改画面文案时要改真正的 text/title/placeholder 或业务字段；修改设备值显示时要保留值源与数值格式。字体 family 是目标机器字体名称，技能包不会自动安装字体。中文、多语言、斜体和右对齐需用实际渲染检查裁切。

`catalogs/config` 默认配置里的 `@trs:`、`@today:` 是设计器默认值解析标记。离线写页面时优先落真实文字/日期值；不要假设任意字段都会在运行期自动执行这些标记。

## 页面翻译表

### 设计器连接模式：直接翻译页面／工程

用户要求“把这页翻译成英文”或“整个工程增加英语和法语”时，先用 `hmi_context` 确认目标工程；目标语言不明确时询问用户。使用 `hmi_translate`，不用读取所有页面正文、逐控件改文案或手写 Base64：

```json
{"operationId":"translate-home-en-01","scope":"page","pageId":"home","languageIds":["en"]}
```

```json
{"operationId":"translate-project-en-fr-01","scope":"project","languageIds":["en","fr"]}
```

`scope:"page"` 不传 pageId 时，插件读取设计器实际当前页；不能沿用另一会话的页面。目标语言 ID 使用 `hmi_translate` 实际 schema 的枚举。默认只补缺失译文，保留已有人工译文、语言别名和其它语言；用户明确要求重译时才加 `overwriteExisting:true`。

工具复用原生“页面翻译”窗口的独立翻译模型配置，**不跟随聊天会话的模型选择**。后端自动提取、分页及分批请求，校验占位符、格式标记、URL 和换行，再由原生编码器合并 `lang_tr`、保存并刷新设计器。它不会改源文案、控件/页面 ID、脚本、PLC 值、软件 `sys_lan` 或运行端当前语言。当前页／工程翻译表示增加目标语言翻译表，不能把成功回执说成已切换显示语言。原生翻译设置禁止发送文字时会返回 `translation_consent_required`，不能改用聊天或文件通道绕过。

内置翻译默认使用 `qwen`，公司模型地址可使用已配置的 `TN_HMI_COMPANY_QWEN_KEY`。使用独立的本地或兼容服务时，由设计器启动环境提供 `TN_HMI_TRANSLATION_BASE_URL`、`TN_HMI_TRANSLATION_MODEL_ID` 和服务需要的 `TN_HMI_TRANSLATION_API_KEY`。凭据只发送至其配置匹配的翻译接口。若返回 HTTP 401，查看独立翻译模型的地址和凭据配置。凭据由用户环境维护，避免把它写入工程、提示词或工具参数。

覆盖页面标题、控件静态文案、下拉选项、表头、树节点、菜单及工具栏文本，以及显式 `ui:trs("文字")` 的 Lua 字面量；不翻译 PLC／数据库运行数据、未标记的任意 Lua 字符串。图片中烧录的文字不属于文本翻译。源文案修改后重新提取，不能猜测旧 source 到新 source 的映射。

工程翻译**按页保存**，不是全工程原子事务：`completedPageIds` 是实际保存的页；后续页失败时返回 `status:"partial"`。保留同一个 operationId 和参数重试可续做未完成页；结果不确定先调用 `hmi_operation_get` 查询该 ID，不改 ID 盲目重复。新任务／修改参数使用新 ID。`completed:true` 才表示本次范围全部完成。占位符丢失、模型响应不完整或版本不匹配时不保存当前页，已完成页保留。

部分保存后工程又被修改时，同 ID 续做返回 `translation_resume_stale`；重新取得当前工程，使用新 ID 只补缺失译文，不能把旧页面回执当成当前页已经翻译完整。

通常直接调用 `hmi_translate`。要检查待翻译文字，用 `hmi_translation_read` 的默认 `mode:"pending"`；返回零条表示当前语言没有待补条目。要核对已保存译文，用 `mode:"saved"`，例如 `{"mode":"saved","pageIds":["home"],"languageIds":["en","fr"]}`。返回的 `translations` 保留实际存储的语言键，查询 `en` 时也会返回已有的 `en-US` 等同义键。通过 `offset/limit` 分页，续页同时保留模式、过滤条件和工作区版本。两种模式均不发送文字、不写文件。

### 存储契约与外部文件模式

页面根字段 `lang_tr` 是 **UTF-8 JSON 字节的标准 Base64 字符串**，不是直接 JSON 对象，也不是全局软件 `sys_lan` 文件。解码后格式：

```json
{
  "version": 1,
  "items": [
    {"source": "启动", "desc": "主操作按钮", "translations": {"en": "Start", "cn": "启动"}},
    {"source": "压力", "desc": "数值标题", "translations": {"en": "Pressure", "cn": "压力"}}
  ]
}
```

生成步骤：创建对象 → JSON 编码为 UTF-8 → 标准 Base64 编码（带正常填充，无换行）→ 写入 `lang_tr`。编辑已有翻译时先解码再合并，只修改相关 source；不能把旧翻译整体覆盖为空。每项 source 必须是字符串，desc 若存在为字符串，translations 是语言 ID 到字符串的对象。

运行器将 `zh-cn/cn` 归一为 `cn`，`en-us/en` 归一为 `en`，其他 ID 会小写并把下划线换成连字符。采用工程已有语言 ID，避免同时维护大小写不同的重复项。

翻译以源文字精确匹配；修改源文案时同步更新 source 键。当前通用递归翻译键包括 `text/title/placeholder/content/items/columns/nodes/toolbarButtons/tabs/menus`。不是所有字符串都会翻译，例如 ID、地址、资源路径不得当翻译文字；复杂列表内 `name` 是否由专用控件翻译需检查对应资料或预览，不凭嵌套位置推定。

### 使用 `translations.py` 安全合并

不要让模型手抄 Base64，也不要用 shell here-string 拼接长 JSON。把本轮新增或修改的翻译写成一个 UTF-8 JSON 输入文件；脚本会实际解码现有 `lang_tr`、按 source 精确合并、再编码 UTF-8 JSON 与标准 Base64，并以 `json_delta.py` 的 SHA-256 前置/保存前检查只更新页面根字段 `lang_tr`。

输入只包含需要写入的 source 与语言，不要复制整张旧表：

```json
{
  "items": [
    {
      "source": "启动",
      "desc": "主操作按钮",
      "translations": {
        "tr": "Başlat"
      }
    },
    {
      "source": "压力 MPa",
      "translations": {
        "tr": "Basınç MPa"
      }
    }
  ]
}
```

在项目的 `.tn-ai/translations/` 下保存输入文件后，先读取页面并对这份准确文件计算 SHA-256，再运行：

```powershell
$pagePath = 'E:\projects\pump\pages\home.tui'
$translationsPath = 'E:\projects\pump\.tn-ai\translations\home-tr.json'
$skillRoot = 'C:\path\to\hmi-skill'
$pageHash = (Get-FileHash -LiteralPath $pagePath -Algorithm SHA256).Hash
python "$skillRoot\scripts\translations.py" "$pagePath" --expected-sha256 $pageHash --input "$translationsPath"
```

页面和输入 JSON 都必须在只读技能目录外；页面必须是现有 `.tui`，`--expected-sha256` 必填。输入 source 按完整字符串精确匹配，不裁剪空格；同一输入内重复 source、归一后相同的语言 ID（例如同时给 `en` 和 `en-US`）以及冲突的现有 desc 都会拒绝且不写文件。已有表中的未知根字段、未知条目字段、未请求的语言及其值保留；已存在的 source 只合并输入列出的语言，新 source 追加。输入语言 ID 会按运行器规则归一为小写和连字符形式。

有效的旧 `lang_tr` 会被解码和校验后合并。旧值损坏、重复 source/语言或结构不合法时，默认停止并保留页面不变。只有用户已授权替换无效翻译表时才加 `--replace-invalid`；脚本会先把完整原始 `.tui` 和 `backup.json` 写入项目 `.tn-ai/translation-backups/`，记录路径及原文件 SHA-256，再替换无效 `lang_tr`。先检查备份记录；必要时可从归档恢复原 `.tui`。备份失败或页面哈希并发变化时不会报告写入成功。工具输出只含变更计数、哈希和（发生替换时）备份路径，不回显 Base64。

该工具只编辑 `lang_tr`，不会翻译/改写控件当前的 `props.text`，也不会自动修正页面源文案。若源文案已经改变，应显式提供新的 source；不要猜测旧 source 到新 source 的映射。

Lua 动态文本可以通过现有 `ui:trs` 使用页翻译表，调用参数以包内 Lua API 文档为准。只加翻译表不会自动把每段业务拼接字符串变为多语言。

需要在画面中提供语言切换按钮时，执行 `command.execute`，例如 Lua 调用 `ui:executeAction("command.execute", {commandId="system.switchLanguage", language="en"})`。简体中文的语言 ID 为 `cn`。切换动作刷新页面后，分别读回静态控件文字和 `ui:trs` 更新的动态文字。新工程的页面脚本按 UTF-8 保存，由设计器编译保留编码。

母页包含配置好的 `tab` 时，先用正常入口切到非默认子页，再点击真实语言按钮。语言刷新会重建母页，并按实际页面 ID 恢复仍可见、可访问的直接子页。使用 `hmi_runtime_status` 核对母页、子页和各自译文，必要时检查新页面实例的 token。目标已不存在或无权访问时沿用标签页的默认选择规则。按该次页面实例处理 Lua 初始化和临时界面状态。

## 检查

- Base64 解码后必须是合法 UTF-8 JSON 对象，version 为正整数，items 为有效条目数组。
- 保持换行、占位内容和数量单位，避免翻译后改变脚本/绑定表达式。
- 至少渲染最长语言文本及正常业务数值；JSON 合法不能证明不会溢出。

## 源码依据

- `assets/config/widget_default_props.json`：`baseSurfaceProps.textStyle`、label/grid/lcd 等类型样式。
- `src/editor/WidgetDefaults.cpp`：默认值合并和标记解析。
- `src/document/PageTranslationStorage.cpp`：`pageTranslationTableToJson`、`pageTranslationTableFromJson`、`encodePageTranslationTable`、`decodePageTranslationTable`、`writePageLangTrToJson`。
- `tn_ai_app/src/runtime/runtime_page_translation.cpp`：`normalizeLanguageId`、`translateValue`、`translateWidgetProps`。
- `tn_ai_app/src/runtime/runtime_page_translation_smoke_test.cpp`：`ui:trs` 与页面文本转换的验证样例。
