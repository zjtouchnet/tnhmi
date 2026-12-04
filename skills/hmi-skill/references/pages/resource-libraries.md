# 设计资产库与复用

可复用的页面配置、图片状态、组件函数和设计器本地库记录是不同资产。离线 AI 可以完整展开目标页面和函数配置；不能把引用本机图库数据库记录当作已经交付对应内容。

## 图片库

图片文件记录包含 fileId/fileName/displayName/dirId/fileSize/fileExt/info/fileContent；文件夹包含 dirId/dirName/parentDirId。fileContent 是真实字节，不是本机路径。源 `.tui` 的 `backgroundImage`/`imageSource` 只写图库登记后的短文件名，不携带图片文件，也不写工程 `assets/` 路径。Common Pic 使用包内真实短文件名；自定义图片必须先导入数据库，跨机器时连同可移植自定义库迁移。

图片导入请求可具有 resourceKey/sourceFilePath/dirId/stableFileName/info/reuseExisting；这里 sourceFilePath 是导入来源，不代表源项目便携引用。修改图像后应确认与原库文件的身份和复用规则，避免不同内容使用同名资源造成覆盖。

设计器提供 exportPortableCustomDatabase、verifyPortableCustomDatabaseInCleanRoom、mergePortableCustomDatabase，用于携带自定义库和状态图片组。可移植库是实物数据库与图片字节，schema 为 `tn-hmi-custom-portability-v1` 的 manifest 只是说明。没有程序时不必建立本机设计器库即可生成工程，但若交付要求包括可再次导入的自定义库，应按包内该库契约准备实物并在设计器验证。

## 状态图片组

HmiStateImageGroup 字段：groupId、dirId、name、dataType、fallbackValue、description、defaultImageSource、fallbackImageSource、states。states 保存各状态的值和图片设置，具体最终控件 imageStates 结构见 [pictures](pictures.md)。至少保持默认状态一致，fallbackValue 与失败回退图片对应，引用图片字节齐全。

状态图片组由库的 bs_state_image_group 保存；它不是页面 `group_id`，也不是通用嵌套控件。将模板用到离线页面时展开真实状态数组和图片引用，不能仅写 groupId 并期望另一台机器自动拥有模板。若要更新复用模板的多个页面，逐项修改对应控件并检查引用与状态值，不假设所有拷贝会自动同步。

## 组件函数库

ComponentLibraryRepository 管理函数分类与函数记录，并非 React/JSX 组件包。根分类为 comFuncType/name，子分类为 subType/name/comFuncType/parentSubType/sortOrder。函数记录为 functionKey/info/param/subType/defaultValue/comFuncType/fromType/returnType/script/failPolicy/returnMultiple/tipMessage。

离线工程采用包内实际公开函数定义和参数协议，必要脚本放到工程正确 Lua 位置并连接动作。组件函数参数 codec、返回类型、多返回值和失败处理不能由显示名称推断。需要复用一套视觉组件时，复用页面控件记录并重新映射 widgetId/绑定/内部动作引用；需要复用业务函数时复用脚本和明确的参数定义。

函数库含旧编码转换；编辑导出的脚本应核对 UTF-8/GBK 边界。只创建一份组件说明 Markdown 不会使运行器获得该函数，也不要把本机组件库表名当作源 `.tnp` 新增字段。

## 来源和查找

- `src/resource/HmiPictureRepository.h/.cpp`：图片记录、状态组、可移植库导出/校验/合并。
- `src/workspace/HmiPictureLibraryDialog.cpp`、`StateImageGroupManagerDialog.cpp`、`StateImageGroupEditorDialog.cpp`：分类、状态修改与使用界面。
- `src/resource/ComponentLibraryRepository.h/.cpp`：分类及函数记录、库编码与保存。
- `src/workspace/ComponentLibraryDialog.cpp`：函数编辑字段。
- `src/common/ComponentParamCodec.h/.cpp`：组件参数编码。

对应包内 field-evidence 查索引的 source 项，再读 source-contracts 的完整快照。完整资产交付以目标工程/资产包实际包含文件和可重载为准。
