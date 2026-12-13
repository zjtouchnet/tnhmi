# 配方定义、记录与 PLC 目标

`.tnp.recipes` 是数组。一个配方同时定义字段、预置记录和传输目标；运行时当前编辑值、数据库已保存记录、PLC 当前值是三个状态，必须分别处理。

在设计器中用 `hmi_project_data_query({"queries":[{"section":"recipes"}]})` 查已保存的配方定义、字段和预置记录。界面工具范围内也可直接调用，包括绑定前和保存后回读。`hmi_project_review` 返回工程审查发现，配方内容用 `hmi_project_data_query` 读取，运行中编辑或保存的记录用实际仿真读回。

内部 MCP 编辑记录值使用 `project.set` 的 section-relative 路径：例如 `section:"recipes", path:[0,"records",0,"values","temperature"]`。下标是本轮实际数组位置的 JSON 数字，不能重复 `"recipes"` 前缀，不能用 recipeId/recordName 或字符串 `"0"` 代替；完整差量及查错规则见 [工程级字段路径](../mcp/typed-changes.md#工程级字段路径section-relative)。这条规则只适用于 MCP 参数；外部文件模式仍编辑真实 `.tnp.recipes` 数组。

```json
{
  "recipeId":"batch_recipe","description":"批次参数",
  "parameters":[{"fieldName":"temperature","dataType":"UINT16","dataLength":1,"displayWidth":100,"decimalPlaces":0,"alignment":"left","description":"目标温度","sortIndex":0}],
  "records":[{"recordName":"标准批次","values":{"temperature":60},"sortIndex":0,"selected":true}],
  "plcTargets":[{
    "deviceId":"PLC1","addressMode":"continuous","startSegment":"4x","startAddress":"100","addressUnitBytes":2,
    "transferMode":"direct","allowCondition":"",
    "requestSegment":"","requestAddress":"","completeSegment":"","completeAddress":"","errorSegment":"","errorAddress":"",
    "timeoutSeconds":10,"verifyAfterWrite":true,
    "mappings":[{"fieldName":"temperature","segment":"4x","address":"100","dataLength":1,"direction":"both","scale":1.0}]
  }]
}
```

直接编辑 `project.tnp` 后，在技能目录执行 `python scripts/hmi.py check <工程目录>`。按返回的 `recipes[i].records[j].values.<字段名>` 定位错误。记录的键须与字段定义大小写完全一致。字段允许缺省，编辑器的空单元格可保留 `""`，不要擅自填零。非空值按字段类型校验，例如 `UINT16` 只能取 0 至 65535 的整数，64 位整数绝对值超过 9007199254740991 时使用十进制字符串。离线通过仅表示文件检查通过，尚未执行配方传输。

字段/记录/目标规则：

- `recipeId` 不区分大小写唯一；配方内 `fieldName` 唯一且非空，`dataType` 非空，`dataLength>=1`。`values` 是真正 JSON object，键与字段名一致，不是序列化 JSON 字符串。
- 记录 `recordName` 在配方内唯一且非空，最多一个记录 `selected:true`。它也是记录查找键，不是可随意翻译的独立显示名：用户指定 `standard` 时保留该精确文本，不自动改成“标准”；修改已有记录值时不顺带改名。定义、记录可有 `createdAt/updatedAt` 时间字符串；不要把更新配方定义当作更新现场实时记录。
- 每个配方内同一 `deviceId` 仅一个 PLC 目标。`addressUnitBytes>=1`、`timeoutSeconds>=1`。连续地址布局按字段类型宽度和地址单位计算，不能简单地每个字段地址加 1。
- `mappings[]` 由 `fieldName` 关联字段；包含 `segment/address/dataLength/direction/scale`。字段改名需同时更新记录值键及所有目标映射。
- `addressMode` 为 `continuous/individual`；`transferMode` 为 `direct/coordinated/coordinated_sequence`。按驱动能力和配方编辑器支持值生成，示例是连续直传。协调/顺序确认模式需要真实 PLC 约定的请求/完成/错误地址及允许条件，不凭模板猜这些地址。
- `individual` 是逐字段地址的实际保存值。历史参考 schema 的 `mapping` 是错误枚举，不能用它生成逐字段目标；设计器界面和运行器均只把 `individual` 识别为逐字段方式，其它字符串会走连续模式。离线检查会拒绝 `mapping`。

配方由运行时虚拟 PLC/配方服务执行，不要求先把每个目标地址注册成采集点。地址必须仍满足指定设备、型号、段范围、类型和写权限；读取/写入块需遵守插件限制。`verifyAfterWrite` 检验传输结果，不等同于记录已经保存。

交互 `recipe.manage`：`recipeId` 指向定义；`command` 为字符串 `"1"` 新增、`"2"` 更新选中、`"3"` 删除选中、`"4"` 删除全部、`"5"` 选中记录写 PLC、`"6"` 从 PLC 更新选中记录。`selectionMode:"current"` 使用当前记录；`"specified"` 需配置 `selection` valueSource。配方视图的编辑、保存、下装按钮不能全部绑定为同一个操作。

`current` 跟随原生 `RECIPE.<recipeId>.sys.Selection` 的0基运行记录索引，不跟随任意grid的当前行、Lua的`cur_rec`字符串或页面标签。自建编辑页选择记录后，先按稳定记录身份映射到真实运行记录顺序，写入并回读Selection，再读写current字段；不能到保存时才换选择，否则草稿可能已写进另一记录的镜像。排序/筛选后的可见行号不能直接当运行索引。

只要求选择已有记录时，在按钮的 `properties.interactions` 中写入 `schemaVersion:2` 和 `events`。在 `click` 事件的 `steps` 中配置 `variable.write`，将记录索引写入 Selection。用 `hmi_capability_query({"actionIds":["variable.write"]})` 查动作参数和 `interactionAuthoring`，按[控件事件配置](../mcp/typed-changes.md#控件事件配置)核对触发器和步骤，再保存并读回。该步骤的 `parameters.target` 是完整的原生设备地址：

```json
{"deviceId":"0","segment":"RECIPE","address":"RECIPE.batch_recipe.sys.Selection","type":"UINT16","length":1,"bitStart":-1}
```

实际recipeId替换示例中的`batch_recipe`，写算法和typed valueSource按`variable.write`目录查询。发送的0基索引必须先由稳定`recordName`映射到当前真实记录顺序，再核对Selection和current字段值；记录增删/重排后不能继续硬编码旧索引。配对源码通过`selectRecordIndex`处理此公开写入；其它内置统计字段不能据此推断也可写。目标运行器仍需实际点击/读回确认，不能只凭当前源码认证旧二进制。

`recipe.manage`的`selectionMode:"specified"`在设置选择后还会执行该命令，不是纯选择动作；不能为了选择记录就无请求地执行command 2保存。recipe-backed grid的候选行可以在实际artifact scope允许时真实选中，但候选不等于活动Selection。`recipe_view`的Switch可能进入系统模态窗口；尚未开放该窗口操作时保留这条路径未验，可选择需求允许的上述公开页面按钮路径，不用SQL或私有接口设置状态。

command 1/2直接执行原生命令，不等于打开系统配方管理模态窗口。command 1从当前选中镜像复制并自动生成唯一`dataN`名称；无选中记录时用字段默认值，不能声称参数中的任意recordName会给它命名。command 2要求有效Selection。新增/删除后从实际运行配方数据刷新列表并核对`sys.Count/Selection/Result`；固定两个预置记录名的数组不能展示新增记录。名称、内容、运行选择和数据库提交分别验证，尤其测试非首条记录修改后其它记录保持不变。

实际记录浏览可直接用原生recipe-backed grid（`gridRecipeId`、`gridRecipeSelectedOnly:false`），
不要为了取记录名字先写SQL或扫描工程/宿主文件。其自动刷新、候选行与Selection的区别，以及
`recipe_view`的Modify/Switch模态流程见[配方表格](../pages/property-grid.md#原生配方记录表不是静态行)。
运行切换只改变当前选择，不代表数据库`is_selected`已保存或重启仍选同一记录。

`recordName`是记录元数据，不是一个可凭名字拼出的`RECIPE.<id>.current.recordName`数值地址。
其它页面也不能借用已销毁页面的grid对象。需要在批次页浏览或选择真实记录时，在该页放自己的
recipe-backed grid并读取其实际recordName/运行索引，再同步Selection；不要凭预置名字数组或
`"data"..(index+1)`推导运行记录身份。新增命名会避让既有名字，增删/导入后顺序与名字更不能等同。

## 使用原生配方管理窗口

在按钮的点击事件中使用 `window.open`。查询动作目录，采用 `targetKind: "system"`、`target: "system.recipe.management"` 和模态打开方式。先保存配方定义与预置记录，再定向读回按钮动作和系统目标。

选中候选记录会显示它的字段。确认“切换到系统”才更新当前记录和 `sys.Selection`。取消切换或取消修改保留现有状态。确认修改只保存选中记录的字段。用配方表格和系统字段分别核对记录数、当前记录和保存值。

新增和修改按字段的数据类型校验输入。`UINT16` 的有效范围是 0 到 65535。越界时运行端显示警告并拒绝保存该次编辑。验收需要核对编辑记录、其它记录和重新读取的保存值。

## 导入导出配方 JSON

设计器的配方导出使用 `tn.recipe.database.v3`，包含 `definitions`、`parameters` 和 `dataRecords` 三个数组。记录字段值写在 `dataRecords[].fieldValues`。需要同时交付设备和 PLC 传输目标时，使用完整的可编辑工程交付流程。

同一文件内的配方 ID 和每条记录的字段键按不区分大小写检查重复。更新已有配方时保留工程里原有的配方 ID 拼写，并把记录字段键统一到声明中的字段名。保留导出的 `sortIndex`，包括 0。导入按原生字段类型检查 JSON 值及范围。所有校验通过后再保存整个导入批次，保存后用配方数据查询按原 ID 读回字段、记录和实际排序。

## 当前字段的读写地址与保存

配方字段也有原生内部地址，不需要为此新增 PLC 或伪造 LW 点位。当前选中记录的字段地址是 `RECIPE.<实际recipeId>.current.<实际fieldName>`；`current` 是运行端别名，不是记录名。指定记录地址为 `RECIPE.<实际recipeId>.<实际recordName>.<实际fieldName>`，不要用数组下标或显示说明代替这些实际键。

例如上面的 `batch_recipe.temperature` 为 UINT16/length 1，`variable.write.parameters.target` 使用完整的 deviceAddress：

```json
{"deviceId":"0","segment":"RECIPE","address":"RECIPE.batch_recipe.current.temperature","type":"UINT16","length":1,"bitStart":-1}
```

配方字段不是 `{recipeId,fieldName}` 形状的独立写动作目标；`recipeId` 作为参数只属于 `recipe.manage` 等明确声明它的动作。读绑定也可使用上述内部地址及实际字段类型/长度，不能把它套到数值型 LW 地址中。

写当前字段只更新运行端配方编辑值/镜像，不证明数据库已保存。需要保存当前记录时，依次执行标准 `variable.write`（`write.algorithm` 使用完整的 typed valueSource）→ `recipe.manage`（该实际 recipeId、`command:"2"`、`selectionMode:"current"`）→ 成功提示；每步失败停止，不能在保存失败后显示成功。只修改 `.tnp.records[].values` 则是改变源预置值，不等于用户运行时点击后保存，也不应冒充这个流程。记录持久化仍需实际运行并独立核对数据库、重开结果。

依据：设计器 `RecipeAddressDialog.cpp` / `ControlDcValueSelectDialog.cpp` 生成 `RECIPE.<recipeId>.current.<field>`；配对运行端 `CRecipeRuntimeService::rebuildFields` 建立当前记录别名，`CVirtualPlcService::writeValueInternal` 的 RECIPE 分支更新镜像，`executeRecipeCommand` 的 command 2 保存记录。未加载配方服务、没有选中记录或字段不存在时仍可能失败；地址结构正确不等于已执行成功。

源码依据：`src/document/RecipeModels.h`、`SourceProjectDataDocument.cpp::loadJson/validate/toJson`、`src/workspace/RecipeManagementDialog.cpp`；运行端 `../tn_ai_app/src/database/project_db.cpp` 配方装载、`src/service/recipe_runtime_service.cpp`、`src/runtime/runtime_action_executor.cpp` 的 `recipe.manage`。完整结构可对照 `catalogs/project-schemas/tnp-project-data.schema.json`。
