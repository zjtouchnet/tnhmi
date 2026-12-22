# 界面创建与修改：小上下文、统一视觉、真实操作

本页用于组态界面生成、布局和配色，不要求先验收历史存储/PLC等无关功能。已有正常保护和业务不删除；无法验证的功能如实列出，不拿空图、静态文字或工具成功冒充功能完成。

## 一次规划，再批量落盘

确认目标页/分辨率和本轮需要的操作。先区分普通控件增改与明确的视觉设计：只说“右边加个标签、写某文字”等，不代表授权重设字体、字号、单位或配色；此时沿用原生 `defaultProperties`，仅传本轮必要差量。用户明确要求设计界面、重做视觉或提供参考画面时，才应用下述布局/配色建议，已有工程规范及用户固定值仍优先。

视觉设计沿用已有工程规范，未指定时选包内 [配色角色](../../assets/ui-style/palettes.json) 的 light 或 dark，不混搭两套。它是生成输入，不是原生 theme/props 格式。建议外边距24、间隔16，先分标题、工艺区、读数/参数区、操作区，再算完整控件矩形。新页面可调整这些建议；用户固定尺寸、已有布局和现场颜色标准优先。

连接模式分批建页时，给每个新页面显式保存配色。用 `hmi_change_apply` 的 `page.configure` 给实际 `pageId` 保存 `properties:{backgroundFillType:"color",backgroundColor:"#141E28"}` 这类目标配色，随后组合匹配的文字和面板颜色。模板的默认白底会保留，批次中只设置控件前景无法替换页底。逐页看真实渲染，尤其检查浅文字是否清楚。

向已有页追加导航入口时，先定向读取同层操作控件的`x/y/width/height`，只为本轮新增/移动的矩形检查画布边界和与旧控件的相交；不能复用旧按钮坐标、也不能为了腾位重排未请求内容。`visible:true`和完整text观察值不能排除遮挡或文字裁切，实际看图后才报告布局通过。

已有页面的局部显示修复以当前`pageWidth/pageHeight`为约束；没有分辨率调整要求时，不通过扩大画布或更换HMI型号腾位置。可在本轮授权的区域重新排布、使用真实支持的换行和可读字号，保留按钮身份与动作；最终按原设计尺寸看实际画面，增高窗口后的截图不能替代原尺寸验收。

以少数角色复用颜色：background页面、surface面板、border分隔、text正文、muted辅助、primary主操作。运行/警告/故障用小面积状态色及文字/符号，不把整页铺成饱和红绿。禁用、停止、未确认、故障不是同一状态；颜色由实际状态驱动，不由“按钮正被按下”代替。避免仅靠颜色区分含义。

“卡片/面板”是布局角色，不是名为`card`的原生控件。需要这种背景时，使用已查询到的真实控件及其已发布背景/边框属性（例如label背景面板，置于前景控件后方）；需要分组行为才使用准确的group契约。不要为了画一张卡片编造类型或层级，也不把液位container当布局容器。

嵌入tab的子页按父容器客户区规划内容，控件坐标相对子页原点；父页已有侧栏、顶栏时，子页不再为它们预留一遍左/上空白。tab会适配既有布局，但自动缩放不能消除重复留白或保证字号可读。保留工程根页设计尺寸，先读取真实父容器区域，再批量重排本轮子页；同时看独立预览和实际嵌入画面，不能只看独立大画布便称布局通过。详见[页面容器](property-page-containers.md)。

每个可操作开关必须有明确的可见对象名称，例如“转料泵”“源罐出口阀”；“开/关”“运行/停止”只表示状态，不能代替对象名称，displayName也不等于可见标签。操作区保留名称、单位、当前值、条件及失败反馈；实现细节如“写点位/唯一推进器/快照表”留在工程说明或报告，不占据业务页的大块区域。新增界面按本轮视觉规范安排可读字号，不以开发说明代替缺失的业务布局。

批量换主题前把可见控件按角色列成ID集合，例如primary同时包含“启动”和“应用”；核对本轮inspect/update确实包含全部这些ID，不能以精简查询没有返回某按钮就忽略它。修改后对照角色检查各按钮背景/边框/前景，以及开关on/off两态，不只检查冷启动截图。已有不同业务语义的颜色不盲目统一；仅按用户本轮指定的视觉角色修改。

选定所需类型后，设计器连接模式用一次 `hmi_context_prepare` 取必要类型和当前页，再批量 `hmi_change_prepare/commit`；只有明确授权的外部文件模式才用page_builder一次create/update。不要逐控件读全目录，不把所有默认属性重复填进每个控件。字段和API有缺口才读相应语义专题。图库走hmi_picture限量查询；新自绘素材按[设计与入库](ai-image-authoring.md)一次入库后用picture复用，不直接创建svg控件。切换式开关用内置 `switch-gauge`。机械开关、实体按钮按[多状态 SVG 选型](control-choices.md)匹配图组并配置原生交互与读回。管道只用pipe，不生成pipeh/pipev。

设备图库的黑色线稿放在深色背景上可能几乎不可见。实际看组合页，不只看原图：必要时使用已发布的配色参数、在图片前创建浅色承托底板，或选另一个可读的登记素材；保留原短名和完整状态组，不改SVG文件或伪造参数。渲染成功、设备标题可读，都不能替代设备轮廓本身清楚可辨。

用户要求实体图片按钮时，让原图库的完整机构占操作区主体。普通 `button` 可用 `hideText:true` 与足够的 `imageWidth/imageHeight` 展示完整状态图，旁边安排独立可见名称并保留按钮同名文案。核对运行图中图片尺寸、标题是否截断及点击命中区。设备图与仪表图仅用于示意时要标明，实时读数另接实际点位或运行端的动态仪表。

深色页面还要检查树节点、列表/下拉项目、表头和未选中行的真实文字颜色；只改背景而保留默认深色文字，会出现“控件存在但内容不可读”。按各控件正式字体/前景属性配套设置，并看运行图的普通项和选中项，不只看标题或当前选中高亮。

用一次 `catalog.py controls show-many label button edit switch-gauge pipe` 取得这些类型的原生默认值和语义路由。查询单个字段时，例如 `catalog.py controls show switch-gauge --property style`，直接读取默认值、`pathComponents` 和语义路由。需要完整字段表时加 `--full`，需要批量保存完整 JSON 时用 `show-many ... --output <技能目录外的新JSON文件>`。`page_builder.py` 会自动读取原生默认值。

目录标准输出默认限 8192 个 UTF-8 字节。结果含 `nextCursor` 时，保留已读的 `parts`，用原命令的相同参数加 `--cursor <nextCursor>` 继续。每个 `part.path` 指向原始 JSON 中的位置。`nextCursor` 为 `null` 表示已读完。保存完整结果的命令已有文件回执，无需继续分页。

新增只读开关和直管可参考 [两控件生成输入](../../assets/ui-style/control-snippets.json)，合入自己的布局，不照抄其ID/坐标到已有页。它不是完整工程；已有完整学习工程仍在下文的包内示例。

## 图库、表格、趋势与导航的短路线

组合界面先一次 `catalog.py controls show-many picture grid line-chart` 取得所需默认；图表保留精确变体与带点字面键，不用generic chart代替line-chart。图片按 [图库快路径](picture-search-fast-path.md) 做小批查询，复制原短名与完整preset，不复制预览PNG到工程assets。表格先读 [grid语义](property-grid.md)，核算表头、3行或目标行数、边框/滚动条的真实预算；趋势先读 [图表语义](property-charts-gauges.md)，同量纲两系列用x/y/y2，名字不等于字段名。

脚本只查实际方法，不在整个Lua目录递归grep，也不猜 `catalogs/lua/CLuaChartUtil.json` 或 `CUILuaUtil.json`（不存在）。用 `scripts/lua_api.py CLuaChartUtil.appendPoint --max-examples 1`、`scripts/lua_api.py CLuaChartUtil.clearData --max-examples 1` 查询真实已发布方法；尚不知道方法才 `--search CLuaChartUtil --limit 8`。不存在的 `CLuaChartUtil.setData` 不能靠名称猜造。示例文件在 `catalogs/lua/api_examples_v2_src/<owner>.json`，其根部是examples数组，签名全集由lua_api查询。

表格对象/批量填表只读 [对象与表格](../logic/lua-objects-and-tables.md)；导航直接读 [宿主API的页面导航段](../logic/lua-host-api.md#lua-直接调用控件动作与页面导航)。`ui:executeAction("page.navigate", {target="实际ui_code", navigationMode="replace"})` 的接受结果不等于目标页已出现；验收看实际目标页、返回路径和失败反馈。样本追加/恢复要核对真实表行与图表两系列值，不只看“已刷新”标签；演示数据和现场实时采集分开标识。

## 视觉角色落到真实字段

| 对象 | 原生字段与注意事项 |
|---|---|
| 页面底色 | 页面 `backgroundFillType:"color"`、`backgroundColor`；不插自造CSS/theme对象 |
| 面板/标题/说明 | label或group的真实props；布局是平面widgets，不造children；工业container不是布局框 |
| 文本 | `props.text`、`props.textStyle`；普通新增保留原生默认字号及单位，未要求不传textStyle；明确视觉设计可设 `unit:"px"`，例如size16；已有pt单位不静默改为px |
| 按钮 | `props.text/backgroundColor/borderColor/textStyle.color`；themeType不覆盖已有显式颜色，displayName不等于显示文本 |
| 输入 | edit的真实 `contentType/dataFormat/value/readOnly/spinEnabled/spinStep`；“数值步进”不是旋转；数值与单位分开 |
| 工艺容器 | 新建优先选 `03_容器` 中液面可见的金属或剖面 SVG。图中百分比在深色底上辨识度低时，用同源文字 LCD 显示清晰读数。见[液位选型](picture-data-binding.md#容器液位选型) |
| 仪表盘 | 优先系统图库 `00_常用/06_仪表盘` 的动态 SVG，用 `picture` 保留完整预设。核对表内单位、量程和 `value`，与精确读数共用来源。见[机组仪表盘](../../assets/examples/svg-gauge-panel/README.md) |
| 数值显示 | 新增只读读数默认 `lcd`，设 `displayStyle:"text"`。把 `textStyle.backgroundColor`、控件背景和边框设为底板色。深色底板如 `#102438` 配 `#65DEFF` 读数、`#F2F7FF` 标题，避免银底分格、补零和深底深字。运行、报警位用状态灯配文字。名称和单位使用相邻 `label`，文案沿用工程语言。根据控件使用专属字段处理显示精度，存储值保留原精度 |
| 只读状态 | 指示灯、信号塔、限位与门磁、急停反馈只绑定实际反馈值，默认禁用写入、点击和导航 |
| 标准状态开关 | switch-gauge的style/onLabel/offLabel和字面 `switch.*`；仅显示时root和props只读；操作时必须有真实写入契约 |
| 管道 | `pipe.type`等字面键、真实端点和几何；装饰直段不能声称已连接/有实际流量 |

仅在用户授权视觉设计时，新增label/button可参考16px正文、20px区标题、26px页标题；这不是普通新增控件的默认值，不要把16写成缺省pt单位。给长中文、负号、小数位和单位留余量。表格/图表使用完整矩形，不能在其“空白下半部”覆盖另一控件。面板背景可与内容包含重叠，两个可操作控件不得互相遮挡。修改布局合批处理标题、数值、单位、按钮；只换配色不要顺便改地址、Lua、ID或数据。

背景底板应在平面 `widgets` 数组中位于被承托的图片/内容之前。Qt 6.12原生运行验收发现：末尾追加底板会遮住先创建的图片，即使图片的z更大、设计器预览也正常。不能只用z或静态PNG承诺运行端层次；优先保持背景先创建、内容后创建的顺序，再看实际运行图。不改变图片短名或状态组来绕过遮挡。

## 每个按钮有可检查的结果

除非用户要求教学或诊断画面，CLI命令、图库文件名、源码接口和验收状态写在交付报告，不占据正常业务页的大块区域。仿真可用简洁标识，具体未完成项另列；操作失败、未绑定或坏质量仍应在业务界面如实反馈，不能为简洁而隐藏。已验证后的画面应呈现实际工艺/配方/批次信息，不保留整块“未运行验证项”充当业务功能。

先写一张小表：按钮ID → 触发器 → 实际操作 → 反馈 → 失败/禁用分支。导航指向存在的页面；参数应用检查输入后写正确目标并回读；仅演示的UI状态变化明确是UI演示，不称设备已启动。不能只改按钮颜色/标题，或用未注册的函数声称可操作。

命令、许可、状态和累计量分清读写者。启动前核对有效读值及所需状态/阶段/联锁；读失败不等于“关闭”，不能用`nil or 0`后切换为启动。只冻结累计量或显示“联锁”不等于已拒绝启动命令，验收要核对命令点的真实读回。安全关停不因保存失败而继续推进；需要恢复累计量/计时的流程，缺失或恢复失败的快照不得当作有效默认值继续运行，应明确阻止恢复并反馈原因。

用一种连接方式：[Lua事件](../logic/lua-events.md)的全局 `onClick`直接拼ID，或显式注册，或Interaction V2，不能重复接三遍。回调没有自动位置参数，用 `ui:get` 读取输入。以下例子只演示真实UI反馈，不写硬件：

```lua
function onClickbtn_preview()
    local value = tonumber(ui:get("input_value"))
    if not value or value ~= value or value < 0 or value > 100 then
        ui:set("status_text", "请输入0到100的数值")
        return
    end
    ui:set("status_text", "已应用: " .. tostring(value))
end
```

按钮/输入/标签须实际存在，配对Lua必须保存。更复杂返回值/错误立即按 [宿主契约](../logic/lua-host-api.md) 处理。已有按钮调整文案/配色时保留事件和写目标；只改外观的轮次不重新创建脚本。完整可运行学习工程见包内 [界面操作台](../../assets/examples/ui-authoring-workbench/README.md) 和 [脚本示例](../../assets/examples/script-workflows/README.md)，布局/原生默认批量生成见 [page_builder](page-builder.md)；不要求外部例子目录。

## 仅验证新增或受影响部分

一次离线检查，导出目标页并实际看PNG：字形、对齐、留白、裁切、数字格式、状态可辨和点击区域。不把几何检测或导出success当看图证据。只测本轮新增/改变的按钮与必要前置步骤，至少检查成功和非法输入/取消等相关分支；原通过证据在源与行为未变时复用。不为界面配色改动重跑设备、历史或全部控件矩阵。

字符数估算像素宽度、搜索源码是否包含某个片段，只能作编辑提示，不是视觉/语法/行为验收。如果本轮安排由审核者原生看图，完成必要结构检查后交付需复核项，不为几条文案反复创建、调试这些自检脚本，或根据自检器自身的转义/截取错误继续修改业务。数据图的滚动横轴应覆盖本批实际x范围，不能仅稀疏刻度却将持续增长的序号固定裁在1..缓存容量；仍保留所有系列和数据。

手写原生 TUI 的部分 `props` 不能假定已合入 `authoritative.defaultProperties`。
本轮真实导图发现：只写白色 `textStyle.color`、省略按钮背景时，设计器采用浅色回退，运行端可能显示成白底白字。
新增用 page_builder 补完整原生默认；视觉定制时将背景、边框和前景作为一组显式设置，并分别查看设计图和运行图。
浅底使用深色文字，白字按钮要有已验证的深色背景；不要仅凭 JSON 的文字颜色或按钮可点击，就宣告按钮呈现通过。
