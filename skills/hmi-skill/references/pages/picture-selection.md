# 图库选择：查询当前库，保留完整预设

当前库存、名称、含义与状态配置均来自实际 `hmi_picture.db`，技能不另存图库清单、分组或语义索引。设计器连接模式用 `hmi_picture_query`；明确授权的文件模式用已有原生查询工具。步骤和批量参数见[选图快路径](picture-search-fast-path.md)及[文件模式查询](picture-search-file-mode.md)。查询不可用时明确报告，不读取历史快照或按文件名猜用途。

## 状态和引用的契约

- `picture.props.value` 是当前选择值；`imageStates[].value` 是每态匹配值；`pic_options.state` 是图库内部参数。保留本次完整 preset 的真实值和 JSON 类型，三者不混写。
- 状态项的 `imageSource` 是登记原短名，`useImage/isDefault` 是布尔，`value/color` 按当前 schema。参数和 `pic_options` 直接复用完整查询结果，不根据摘要或状态数量重建。
- 单图也可带一项 imageStates；多态可没有顶层 imageSource。只改某态时保留其余状态，更换整组时按目标完整 preset 替换，并清理真实互斥来源字段，不能用 null 冒充删键。
- 命中某个状态只证明其外观匹配，不能推定 0=停止、1=运行或某个 PLC 地址；过程含义与外观核实分别处理。未登记的状态不能按文件后缀补造。
- 控件 ID、几何、绑定、动作和 Lua 不随换图重建。`insertDefaultSize` 是插入提示，不用于重排既有控件；保留既有 fitMode 及未涉及参数。

## 先选配置，必要时看图

用途和已知原名合并查询；完整 preset 已返回就直接复用。需要外观比较时，只预览少数候选/所需状态。连接模式使用返回的 previewRequest；文件模式按原生工具的 preview 参数导图，不加载技能目录或整库预览。

确认 previewImageDelivered 或实际读取 PNG 后才说明看过图片。预览 URI、PNG 路径、目录和 URL 不能写成运行时资源引用。技能中的案例截图及示例名称仅用于解释流程，不证明该资源现在仍在目标库中。

## 页面和运行核对

页面背景使用 `backgroundFillType:"image"` 和已查到的 `backgroundImage` 原短名，不为普通背景生成全屏 picture 或工程 assets 图片。用户新资源使用导入回执的精确引用（可含 @ 前缀），AI 用途搜索仍排除用户库和 Material。

初始状态可由公开的 `ui:get(实际控件ID)` 读取。按钮切换后既要读回值，也要核对图片区域实际切换及复位；标签变了、setter成功或默认图回退均不是目标状态已显示的证明。参数含义见[图库参数](picture-options.md)，素材预览不替代最终页面显示和运行验收。

旧 `pictures.py`、`picture_lookup.py`、`picture_db.py` 命令仅兼容转发到同一实时 C++ 查询，不再提供静态图库兜底。缺工具或库时应返回明确失败。
