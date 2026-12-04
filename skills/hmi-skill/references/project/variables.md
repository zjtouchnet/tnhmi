# 工程命名变量

页面身份改名/删除时直接编辑文件不会触发设计器变量仓库的自动联动，按[结构编辑检查表](../pages/structural-file-editing.md)同步local前缀和所有实际引用。现有离线检查不完整覆盖变量前缀/页面对应关系，需明确核对；不是只改owner。

`.tnp` 顶层 `variables` 保存工程的 local/global 命名变量定义，不是 `devices[].points`，也不是本地设备寄存器地址空间的替代品。PLC 点位、直接地址绑定、本地 LB/LW/RW 分别见 [设备与点位](../devices/index.md)、[绑定和值来源](../devices/bindings-and-value-sources.md)。

## 完整字段

`variables` 可省略或为数组；存在时每项必须是对象。

| 字段 | JSON 类型 | 约束/含义 |
|---|---|---|
| id | string | 非空、全项目不区分大小写唯一的稳定引用 ID |
| name | string | 非空显示名称，不替代引用 ID |
| scope | string | `local` 或 `global`；不要写 system/device |
| address | string | 地址/信息文本；允许空，不会据此创建 PLC 点位 |
| type | string | 变量类型名称元数据；不是 scope；保留现有值 |
| description | string | 说明 |
| owner | string | 所属对象显示元数据；单独填写不会建立页面作用域 |
| value | JSON value | 保存的变量值；保持 bool/number/string/list/object/null 的原始类型；不要统一 stringify |

```json
{
  "variables":[
    {"id":"global.batchName","name":"批次名称","scope":"global","address":"","type":"STRING","description":"当前批次名称","owner":"","value":"A"},
    {"id":"local.home.operatorNote","name":"操作备注","scope":"local","address":"","type":"STRING","description":"首页备注","owner":"home","value":""}
  ]
}
```

这是并入 `.tnp` 的片段，不是完整工程。local 变量与页面相关的现有约定为 `local.<page.documentId>.<suffix>`；PageDocument 的 documentId 使用页面 uiCode，因此例子要求存在 uiCode=`home` 的页面。变量仓库按这个前缀执行页面重命名/删除处理，不是按 `owner` 判断。全局变量 id 不应带 local 前缀。改 ID 时同时更新绑定中 `variableId` 和所有 Lua/动作引用；改 name 不自动等于改 ID。

## 不要混入派生变量

源工程加载器只接受 local/global；保存也只输出这两类。设备成员变量由设备和点位同步，系统变量由系统目录提供，配方系统/当前记录变量由配方同步，不手工塞入顶层 `variables`。

- 设备成员变量身份通常来自 memberId/memberName，地址和类型来自真实点位；应修改设备点位定义。
- 配方变量由 `RECIPE.<recipeId>.sys.<field>` 与 `RECIPE.<recipeId>.current.<field>` 派生，见 [配方](../logic/recipes.md)。
- 系统寄存器/系统 ValueSource 走相应系统目录，不能把 `SYS.TIME` 名称当数字寄存器地址。
- 若需求是运行中读写的内部寄存器、掉电保持或参与采集/历史，上述命名变量声明本身不足，应按本地设备地址、初始化/保持设置及绑定契约建立完整链路。

## 值、编译与验证

源工程 `value` 通过 `QJsonValue::toVariant/fromVariant` 导入导出。它是工程保存时的值，不是自动同步真实 PLC 当前值的机制，也不意味着运行期间修改会回写 `.tnp`。编译到既有 XDP 存储时，`t_var` 写 `v_id/v_name/info/init_value/data_type`；`init_value` 经过 normalizeValue（null→空字符串、bool→`"1"/"0"`、其他→toString），`data_type` 存作用域名称。因此不能把 XDP 的 `data_type` 误当源 `.tnp` 的 `type`，也不要用旧数据库行直接替代源变量对象。源 JSON 能保留对象/数组并不代表编译后的 t_var 可以保持这种复合值；需要运行消费的变量优先使用明确的标量类型。

页面 `bindings[].propertyName` 是运行绑定目标属性，不是 `.tnp.variables` 的字段路径或控件保存字段路径。label 的当前值绑定优先沿用已确认例子的 `propertyName:"value"`；`props.text`是初始显示文本。兼容名称如`text`要按实际运行器验证，不由某一次空白观测判定所有版本都不支持，也不凭控件文本字段名猜绑定目标。

保存/改名检查通过、`t_var.init_value`有值、`pageBindingCount`非零都不证明运行器已消费该声明。验收绑定时让已授权测试变量值与标签默认文本不同，例如源值11、默认文本7；实际仍7就保留失败，分查源、编译投影与运行读取，不修改默认文本或改成设备点来制造通过。当前命名变量运行消费有未通过实例，不能把声明/原生保存能力说成完整实时读写能力。

现有原生 `variable.write` 的公开目标是`deviceAddress`，不能自行加入`namedVariable`枚举；Lua `ui:writeByID`面向已登记点位，也不能仅因参数是字符串就认定它能写这里的命名ID。用户指定命名变量运行读写而现有接口缺证据时，明确缺口；只有用户允许使用本地寄存器的实现方案时，才按LOCAL点位另建链路，不能静默替换需求。

离线检查：变量 ID 唯一、local 前缀与页面一致、binding.variableId 引用存在、所有 value 保留类型，且没有把 derived device/system/recipe 项复制进数组。需要设备实时读写时，再单独验证地址、读写类型与运行接口。

源码依据：`src/document/SourceProjectDataDocument.cpp::validate`（数组/对象/身份/作用域约束）；`SourceProjectStorage.cpp`（variables 加载及序列化）；`VariableRepository.cpp::ensureDefaultVariablesForPage/renameVariablesForPage/removeVariablesForPage/syncDeviceMembers/syncRecipeVariables`；`PageDocument.cpp::PageDocument/setUiCode`（documentId 与 uiCode）；`ProjectStorage.cpp`（写入 `t_var`）。这些函数名以包内源契约快照为准；不要求离线消费者安装 Qt 或执行设计器。
