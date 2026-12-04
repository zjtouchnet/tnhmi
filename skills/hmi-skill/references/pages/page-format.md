# 页面文件结构与编辑

控件/页面增删复制与身份调整的批量步骤见[直接文件编辑](structural-file-editing.md)，使用已有原生文件能力，不额外设计Lua批量执行器。

## 文件与身份

页面放在工程清单所指定的 pages 目录，可按业务使用子目录。一个页面使用 `<ui_code>.tui`；脚本使用相邻同名 `<ui_code>.lua`。新建时可创建空 `.lua`，现有纯静态页缺少 `.lua` 不等于损坏。不要生成 `.ui` 或把 `.xui` 当作当前保存格式。

源工程加载时以 `.tui` 的文件基本名归一化 `ui_code`；不同目录中的页面仍应使用工程内唯一的页面代码。为避免加载后身份变化，文件名与 `ui_code` 一致。页面目录身份由磁盘路径导出，源 `.tui` 不写 `pageFolderId`；设计器内部序列化有该字段，但源保存会删除它。

改页面代码时，配套修改 `.tui/.lua` 文件名、启动页、页面顺序、跳转目标、列表模板页引用以及其他指向旧代码的字段。不要只改显示标题。`displayName` 是显示名称，控件 `widgetId` 是稳定引用，两个概念分开。

## 最小可编辑页面

```json
{
  "ui_code": "home",
  "displayName": "生产总览",
  "pageWidth": 1280,
  "pageHeight": 720,
  "windowTitleText": "生产总览",
  "showTitle": false,
  "titleAlign": "center",
  "topMost": false,
  "rightLevel": 0,
  "backgroundFillType": "color",
  "backgroundColor": "#F2F4F7",
  "backgroundImage": "",
  "backgroundImageMode": "contain",
  "backgroundOpacity": 1,
  "launcherVisible": true,
  "launcherIcon": "",
  "launcherOrder": 0,
  "lang_tr": "",
  "lifecycle": {
    "enable_init_script": false,
    "enable_end_script": false,
    "enable_user_timer": false,
    "user_timer_interval_ms": 1000,
    "initScriptBase64": "",
    "closeScriptBase64": "",
    "userTimerScriptBase64": ""
  },
  "bindings": [],
  "widgets": [
    {
      "widgetId": "title",
      "widgetType": "label",
      "displayName": "页面标题",
      "x": 24,
      "y": 20,
      "z": 1,
      "width": 420,
      "height": 44,
      "group_id": 0,
      "locked": false,
      "enabled": true,
      "visible": true,
      "readOnly": false,
      "props": {
        "text": "生产总览",
        "backgroundColor": "transparent",
        "borderColor": "transparent",
        "textAlign": "left",
        "textStyle": {"size": 20, "bold": true, "color": "#1F2329"}
      }
    }
  ]
}
```

页面背景 `backgroundFillType` 使用 `color/image/none`；旧值 `solid` 会归一为 `color`。透明度为 0～1。使用图片时，`backgroundImage` 必须是 Common Pic 已登记的短文件名（含扩展名），例如 `000_centrifugal_pump_0.svg`，不能是 `assets/...`、本机路径、URL 或技能包预览路径。保留既有页面的标题、启动器、权限等设置；编辑控件不应重置页面设置。

## 顶层与 props

每个 widget 的 `widgetId/widgetType/displayName/x/y/z/width/height/group_id/locked/enabled/visible/readOnly` 在顶层。样式、值源、动作、图片和特定控件选项放在 `props` 对象。不要把 `width` 写成 `props.width`，也不要把 `widgetId` 写成 `id`。

属性名中带点的键通常是原样字符串键，例如 `"target.ref"`、`"pipe.type"`。不能未经资料确认改成嵌套对象 `{"target":{"ref":...}}`。相反，`textStyle`、`readDevice`、`imageStates` 等必须保持对应对象/数组类型。

页面 `bindings` 元素实际结构：

```json
{"controlId": "pressure_value", "propertyName": "value", "variableId": "global.pressure"}
```

`controlId` 必须指向该页面控件，变量必须在工程定义中存在。此处不是 `widgetId`。直接设备地址绑定在 `props.readDevice` 等结构，不能只用上述变量绑定代替；详见技能的绑定分类文档。

## 约束与修改策略

- `widgetId` 使用 `^[A-Za-z_][A-Za-z0-9_]*$`，同页大小写不重复。既有 ID 不因改文案而变更。
- 页面宽高是有限数，设计器替换入口接受 40～20000；控件宽高为正有限数且不超过 16384，`x/y/z` 也必须有限。
- `widgets` 必须是数组；`bindings` 若存在必须是数组；`props` 若存在必须是对象。
- 页面替换入口上限为 10000 个控件；Lua 不超过 4 MiB 字符长度且不含 NUL。不要把这些上限当推荐规模。
- 未知 `widgetType` 可能被设计器以通用占位打开；能打开不证明运行支持，必须采用产品实际类型目录。
- 删除控件时删除或调整指向它的页面绑定、动作、Lua 和管道连接。克隆时生成新 ID 并重映射内部引用。
- 保留未理解的有效字段及类型，不用白名单重建整页而丢掉业务配置。

## 依据与验证范围

- `src/document/ProjectStorage.cpp`：`bindingToJson`、`widgetRecordToJson`、`pageDocumentToJson`、`applyImportedWidgets`、`replacePageDocumentContent`。
- `src/document/SourceProjectStorage.cpp`：`normalizePageIdentityForSourceFile`、源保存中 `pageJson.remove("pageFolderId")`、配对 Lua 保存逻辑。
- `src/document/PageDocument.cpp`：背景、尺寸与页面属性归一化。
- `tn_ai_app/src/database/project_db.cpp`：`loadReadDeviceBindingsFromWidgets`、编译页的 widget/binding 加载。

上述格式经双端源码核对。具体页面的视觉、交互和 PLC 行为仍由生成后的验证结果证明。
