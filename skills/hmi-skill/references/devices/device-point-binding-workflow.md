# 设备、批量点位与控件绑定：联动修改入口

本页记录外部DSH文件模式的ID/引用规则和可选批量助手，使用现有原生文件；任务计划不是新的工程格式。优先按[直接文件快路径](direct-file-authoring.md)处理，已有助手适用时可复用，不强制每次走规划器。设备、点位、成员、控件绑定和Lua引用共同成链；配置任务不改成Lua协议客户端。

`add-device-and-points`、`modify-device-and-points`、`manage-device-point-bindings`、`batch-edit-points` 和 `delete-device-or-points` 是同一工具流程的任务分类，不是不同写法。按需取得其中一个上下文即可，不把同一请求再换名字重复查询。

连接设计器时，设备选型和端点需要审核可先用 `hmi_device_add` 的 `previewOnly:true`。核对返回的驱动、型号、连接和新增或复用结果。确认配置后对同一 `operationId` 提交原参数，保存后使用返回的 `deviceId`。批量点位可先用 `hmi_external_plc_apply` 的 `previewOnly:true` 核对地址、跨度、类型、权限及冲突。修改已有点时可用 `hmi_project_review` 的设备和点位 ID 查保存的引用。`addressImpactVerified` 表示原生 Modbus 地址扫描已完成。`indexedAddressCoverage` 表示同时查了本地 HMI 位区间或驱动目录支持的控件地址范围。核对精确绑定与部分重叠，动态 Lua、索引外的地址别名和读写倍率需要结合工艺回环验证。

连接设计器的 `hmi_external_plc_apply` 一次可接收同一设备的 1–256 行。先校验整张表，再把新增项按最多 64 行保存到原生批次。原 `operationId` 对应整张有序点表，按原参数重提可对账并复用已保存 ID。需要核对某次提交时，用 `batchOperations[].statusQuery` 查该原生批次。独立读回用 `hmi_project_data_query` 指定设备与所需 `pointIds`。改设备、换行、重排行或新增行属于另一张表，使用新的操作 ID。

`bind-control` 先区分：绑定已登记点位时使用本页批量工具；用户只要直接地址、常量/表达式或图表系列等专属嵌套绑定时，先精确读取目标控件，沿用[绑定契约](bindings-and-value-sources.md)与 `page_builder`，不额外创建采集点。后者不是当前 `binding.set` 已支持的能力。

信息完整的新建设备由 `device-plan` 内部加载精确 typed 草稿，不再额外查一次同样的默认值。只有驱动/型号/接口未知、缺必填值或 readiness 有冲突时才打开对应专题和元数据。工具拒绝不支持的结构或引用时，不换用标量 `plan/apply` 绕过保护，也不把手工改文件计为批量工具成功。

## 按改动选最短路径

| 请求 | 本轮必做 | 不应顺带做 |
|---|---|---|
| 新增dev | 精确驱动/型号/接口typed默认草稿；分配唯一deviceId、文件名、业务名、位置和启停；补实际连接参数 | 猜厂家、地址段、端口；从已有设备复制ID；用默认凭据声称通信可用 |
| 修改IP/端口、显示名 | 读取该设备当前JSON及hash，只改请求字段；按驱动契约处理已有别名 | 重建设备、重分配pointId、重绑所有控件；重新查询不变的全套默认 |
| 启停整台dev | 同步enabled/featureFlags，禁用为false/0；保留点位、成员和绑定 | 用删点、禁点上报或清空绑定冒充设备禁用；为显示有值擅自启用设备 |
| 批量新增点 | 一次冻结规格、分配ID、生成地址、核对跨度/边界，再写目标设备一次 | 每点一轮模型调用；只把length当地址步长；复用现有或本批待删ID |
| 批量修改点 | 先按稳定pointId确定目标集合与旧值；保留未请求字段，处理受影响引用 | 根据旧数组下标或显示名称盲改；重建points丢掉高级配置 |
| 绑定一组控件 | 一次建立“widgetId→来源点→实际读/写载荷”对照表；按控件原生结构批量写同页 | 只改说明文字；凭IP/名称匹配；添加未发布的pointId字段假装自动跟随 |
| 删除dev或点 | 先做影响清单，明确引用删除、解除或迁移的本轮范围；写后核对目标确实移除 | 仅设置enabled=false算删除；留下悬空引用；默认级联删除页面或业务 |

新增或换型号时读[驱动与连接](drivers-and-connections.md)、[地址段](segments-and-addresses.md)；新增点或改变采集语义时读[点位与成员](points-and-members.md)；计算批量地址时读[跨度规则](bitfields-byte-order-and-batch.md)；绑定载荷读[读写绑定](bindings-and-value-sources.md)。不为单个已知连接标量改动加载全部专题。

## 修改前先建立小而完整的清单

1. 确认当前TNP及其paths；设备文件名与内部deviceId对应。显示名、deviceCode、IP不是内部ID。保留本地0设备和local_hmi.json，不将其当普通外部dev删除或换驱动。
2. 新点pointId按全工程范围分配，成员memberId/name按实际契约分配；同一改动中预留现有及待删除ID，避免旧引用落到另一物理点。改名、改地址、改采样不换ID。
3. 一次记录每个目标的旧/新段、地址、类型、length、位域，以及改采样/上报时的实际fields。同步原生镜像与摘要，保留字节序、转换脚本、只读模式、锁名成员及未知字段。不要凭名称中的Seconds猜运行单位。
4. 修改设备型号、点类型、地址或删除对象时，列出直接地址引用、pointId/variableId引用和memberId引用，三者分开。只改连接通常不需要迁移地址；不能因同一地址出现多次就认定它们都属于同一个业务点。

摘要应只返回目标ID、数量、相关地址、影响路径和hash；不把整套驱动、所有页面或连接凭据重复送给模型。输出截断、未选页面或Lua动态计算的ID都要标为未覆盖，不能据此判定“无引用”。

## 点位改变不代表控件自动跟随

| 使用方 | 真正保存/消费的身份 | 点位改地址后的处理 |
|---|---|---|
| 常见props.readDevice/writeDevice | deviceId＋segment＋address＋type＋length＋bitStart | 独立载荷；经本轮确认需要跟随的使用方须同步更新 |
| sourceType=deviceVariable | deviceVariable中的地址载荷 | 按实际对象路径更新，不能仅看名称以为按点ID关联 |
| 页面BindingRecord等ID引用 | 其原生variableId等字段 | 保留稳定点ID并核对存在性，不强行改成地址载荷 |
| ui:readByID/writeByID | 已登记pointId | ID不变时不替换成新地址，也不改Lua中的无关数字 |
| ui:read/write等直接调用 | 明确设备/段/地址/类型/长度参数 | 仅按已确认的完整上下文改对应字面量；动态值列为待解析 |
| members | 同设备pointId映射及成员身份 | 改类型同步dataType；自动且未锁名成员可跟随点名，手动锁名保留 |

常见属性面板选中点位后仍生成地址载荷，不是保存一个永久自动追踪的pointId链接。源点的dataType映射为绑定的type；读绑定与source的类型、长度、位域需一致。写入目标单独判断：只读段不能写，同地址复用与不同写地址按该控件的useDiffAddress契约处理，不能为方便而关闭读取或打开原先未授权的写入。

同页多个控件绑定用一份 `binding.batch`；其它控件属性继续用 `page_builder`，不要逐控件抄默认值。控件 ID、几何、图片 preset、事件、权限和 Lua 保持。成员、历史、事件、配方、动作、图表系列中的已知嵌套载荷也纳入影响清单，不能只查顶层 readDevice。

## 删除和迁移规则

- 无依赖对象可按已授权范围直接删除；有依赖时先区分保留业务并迁移、明确解除绑定、以及同时删除业务对象。授权已明确时不反复确认；意图未覆盖的级联影响不能自行决定。
- 设备删除须移除对应源设备文件/记录；点删除须移除指定points条目。不能用“禁用”替代。不要同时删除同设备其它点、整页、配方记录或原始采集数据。
- 保留缺失成员时按原生契约置空pointId并设missing，不伪造mapped；若迁移则核对新目标同设备、类型和写权限。只读绑定与写目标分别处理，不能留下写向旧地址的按钮。
- Lua、动作中的动态ID或地址不能靠全文数字替换处理；影响不确定就如实列出。删除后同名对象或旧缓存值仍可见，不代表引用已经修复。

## 当前工具能力：不能夸大

| 已有能力 | 明确边界 |
|---|---|
| catalog.py devices show … --draft-mode | 提供精确typed草稿；不创建设备、不分配业务ID、不证明通信 |
| hmi_tasks.py device-inspect | 按设备/点 ID 返回有限摘要、成员、已知 JSON/显式 Lua 引用及工程快照；分别分页，不输出凭据；自定义封装和动态 API 仍未证明无引用 |
| hmi_tasks.py device-plan/device-apply | Lua 规划设备结构、点数组、成员与绑定；文件适配层核对 hash、重新计算计划、暂存和失败恢复；不保证崩溃原子性，不是文件系统事务 |
| hmi_tasks.py summary/plan/apply | 原页面摘要、标量和精确 Lua 补丁仍保留；不拿这些标量命令冒充结构增删 |
| page_builder.py inspect/update | 已知同页控件读取与批量修改；完整数组替换必须先保留原项，不会自动追踪点位引用 |
| hmi.py check | 结构、部分设备/段/成员/绑定及跨设备重复 pointId 校验；不证明通信或完整 Lua 动态引用；产品原生校验范围另计 |

## 一次查询、一份计划、一次提交

```text
python scripts/hmi_tasks.py device-inspect --project <工程> --device-ids 1001 --limit 40
python scripts/hmi_tasks.py device-plan --project <同一工程> --spec <任务.json> --output <新计划.json>
python scripts/hmi_tasks.py device-apply --project <同一工程> --plan <计划.json> --plan-sha256 <返回的sha256> --receipt <工程外私有目录>/device.receipt.json
```

`device-inspect` 默认每页40项，上限200；点位用 `--offset`、引用用 `--reference-offset` 分页。
只查指定点可加 `--point-ids`，`--fields name address dataType` 缩小摘要；ID始终保留。

### 先分清反馈与命令

用 `--fields name segment address bitStart dataType length nativeAccess readable writable change cycleMs` 读点。属性 `fields.read_write_type` 存在时优先于 `accessMode`，对照设计器的 `DevicePoint` 语义。查询结果中的 `accessMode` 表示可使用的方向，`nativeAccess` 保留原始模式。设备是否启用与点位权限分开确认。

| 原生值 | 可用于反馈 | 可用于命令 |
| --- | --- | --- |
| 0 只读、2 虚拟、3 监听、4 触发读 | 是 | 否 |
| 1 只写、5 触发写 | 否 | 是 |
| 6 读写 | 是 | 是 |
| 无法识别 | 待确认 | 待确认 |

变化上报读 `change`，周期上报读 `cycleMs`。两者按原生开关计算。离线规划中的 `reporting.cycleSeconds` 沿用设备文件命名，实际填 0 到 86400000 毫秒，0 表示关闭周期。禁止把写命令点当作采样反馈。

当 `writeDevice.enabled` 为真且 `writeDevice.useDiffAddress` 为假，运行端写入会跟随读取目标。只要求换显示值时，保留原有独立写入地址。遇到共用写入地址先核对命令用途，不能让写入跟着换机。用户明确两者都要换时，在同一计划里先绑定读，再对同一个可读写点显式绑定写。遇到 `explicit_binding_requires_review` 先核对页面 `bindings` 中的 `controlId`，以免改了属性却被另一条绑定覆盖。

读取 `pointsComplete/referencesComplete/membersTruncated`，截断不代表无更多引用。
规划器内部读取完整有界快照，不依赖模型看完所有分页。当前最多256个原生源文件、合计8 MiB，超过则拒绝，不静默漏扫；更大工程需另行扩展分区能力。
`device-plan --output` 可写入工程外的私有目录或工程内已有的 `.tn-ai/`。计划可能含完整设备配置和删除前的原文，优先放在工程外。
`device-apply --receipt` 必须写到工程和技能目录之外的私有目录，不能放在 `.tn-ai/`。计划和回执都需要已有父目录和新文件名。保留实际回执路径供中断检查。普通计划和回执也遵循[相同规则](../project/lua-tasks.md)。

### 核对设备启停和连接参数

- `device-inspect` 中的设备 `enabled` 表示设计器从文件加载的有效启停状态。外部设备先读整数 `featureFlags`（非零为启用），缺失时才用 `enabled`，两者都缺失时默认启用。若 `enableStateConflict` 为真，先核对意图，再用 `device.update` 明确传入布尔 `patch.enabled`。保留已有非零特征位。固定的本地 HMI 设备 0 不走外部设备的启停流程。
- 查看 `endpointIssue` 指向的首个缺项或不一致字段。尚无地址时可以先创建禁用草稿。启用 Modbus TCP 前，在 `patch.connection` 中提供实际的 `ipAddress` 和整数 `port`（1 到 65535）。不要写 `host`、`station` 等兼容读取名。改动地址或端口会同步已有的 `tcp_ip`、`tcp_port`，保留原类型。基础 `stationNumber` 与驱动参数 `dev_addr` 独立，详见[连接规则](drivers-and-connections.md)。
- 保存后重新查询设备和点位。离线结果的 `connectionTested` 为 `false`，不能据此报告通信成功。

以下是在已存在通用 Modbus TCP 设备1001上新增3个 REAL32点，再分别绑定已有label的示例；ID、控件和地址须换成本轮真实目标。模板的 `step=2` 表示每个浮点跨2个寄存器；单元素 `length=1` 不表示只占1个寄存器。

```json
{
  "expectedProjectSha256": "device-inspect返回的sourceSnapshotSha256",
  "operations": [
    {"kind":"points.add","deviceId":"1001","createMembers":true,
     "range":{"count":3,"startAddress":"10","step":2,"namePrefix":"Temp",
              "template":{"segment":"4x","dataType":"REAL32","length":1,"accessMode":"readWrite"}}},
    {"kind":"binding.batch","fromOperation":1,"targets":[
      {"page":"pages/home.tui","widgetId":"temp1","direction":"read"},
      {"page":"pages/home.tui","widgetId":"temp2","direction":"read"},
      {"page":"pages/home.tui","widgetId":"temp3","direction":"read"}
    ]}
  ]
}
```

`fromOperation` 从1计数，引用同计划的 `points.add`，目标数量必须匹配；生成ID由工具分配，不让模型猜。
不生成成员可省略 `createMembers`；本地设备不支持持久化成员，不要请求创建。
也可用显式 `points:[{name,segment,address,dataType,...}]`；同批保留现有及待删ID，拒绝跨设备重复ID和新增地址重叠。

| 操作 kind | 必须明确的输入/处理 |
|---|---|
| device.create | driverId/model/interface，默认 enabled=false；可指定未使用的数字 deviceId，否则分配；displayName/deviceCode/location可选，values目前只接受typed connection覆盖；默认草稿含冲突或缺必填值时不能启用 |
| device.update | deviceId、patch；只改connection/displayName/deviceCode/location/enabled。启停同步featureFlags；同步已有TCP端口/IP别名，不将站号混同dev_addr；不支持驱动/型号/身份迁移 |
| points.add | deviceId及points或range；数字标量/位域，单批最多1000点，range需显式startAddress/step/count/template |
| points.update | deviceId、pointIds或selector、patch；selector为all:true或segment/dataType/namePrefix的AND筛选。patch只接受name/displayName/description/segment/address/dataType/length/accessMode/sampling/reporting；改地址需要migrateBindings:true或先明确处理引用 |
| binding.set / binding.batch | 已有page/widgetId、pointId和direction(read/write)；batch可引用fromOperation或显式targets各自pointId；写入必须指定useDiffAddress布尔值，复用写地址需匹配实际读地址；只读点/不支持写入的控件拒绝 |
| binding.detach | page/widgetId、direction(read/write/both)；解绑读地址时一并明确处理复用该地址的写目标 |
| points.delete | deviceId和明确pointIds；成员保留为pointId空/status=missing，残留引用拒绝 |
| device.delete | deviceId；实际删除设备文件，残留引用拒绝，保护本地0 |

`sampling.periodMilliseconds` 必须为正ms；`reporting.cycleSeconds` 虽名称如此，现有持久化契约按ms，例如5秒写5000。
批量修改保留字段类型、字节序、点脚本、未知字段、完整64位整数及锁名成员；不重建旧points数组。
目前地址生成、类型宽度和完整跨度边界验证限 LOCAL的LB/LW/RW及通用modbus_tcp；遵从其address_base和段读写权限。
不推断其它驱动地址语法、数值数组、STRING/RAW布局；这些操作返回未支持，不能降级伪造成功。

## 引用和错误边界

- 可自动迁移的是明确授权、唯一来源的完整canonical JSON地址元组，包含已禁用声明；已知嵌套引用也检查。旧别名、地址共享、多次改同一点及地址交换/串联一律要求先明确处理，避免误改。
- 保留点位 ID。页面变量中的 `LW000` 等显式本地地址和 `EXTERNAL:0|LW|0|UINT16|1` 这类完整外部地址，只有在唯一匹配原点、完整地址一致且该操作设置 `migrateBindings: true` 时才可迁移。用 `refs --point` 复核页面、报警、历史和 `simulation.json`。标准仿真记录保留 `dataType` 和原取值范围。记录重复、目标已有仿真或类型、长度变化时，先核对冲突。
- 保留 `ui:readByID/writeByID` 的稳定 ID。对 `ui:read/write`、`ui:executeAction("variable.write", …)` 里的显式地址或可能指向原点的动态写入，按文件和行号复核，不自动替换 Lua。已确认目标无关的写入不阻塞迁址。词法扫描忽略注释和字符串，支持多行调用。自定义包装、变量别名和动态代码需另行核对。
- 收紧点位读写权限时检查已知使用方；原写绑定不能继续指向改成只读的点。缺类型的同地址载荷也不能静默漏过迁移或删除；需要先补齐或明确解除。未知使用方向要求核对，不猜成读值。
- `device-apply` 核对计划摘要、源快照和元数据能力，重新计算内容。暂存后再次检查引用文件和目录成员。设备任务与普通任务共用写入保护，遇到设计器正在保存或其他写入任务持锁时，保留锁并等写入结束后重读。
- `commit_rolled_back` 表示本次已写入的文件已回退，先查 `cause`。`partial_commit` 时读取 `hmi-device-recovery` 回执的 `restored`、`retained` 和 `retainedDeletionBackups`。如果回执写入也失败，查看错误中的 `recovery`。保留人工改动和删除备份，逐项核对，禁止自动重放。
- 若写入进程中断，确认原进程已退出，再运行 `python scripts/hmi.py recover <工程> --receipt <实际输出回执>`。即使回执尚未生成，也传原 `device-apply --receipt` 的目标路径。仅在核对结果且 `repairable=true` 后给同一命令加 `--repair`。详见[保存或撤销中断](../project/external-file-mode.md#保存或撤销中断)。`hmi_tasks.py recovery` 只做历史摘要，不能修复设备文件。
- 所有工具只修改源文件，不执行PLC读写、不启用模型、不证明运行效果。禁用设备仍须在真实运行中确认不采集；工具检查不能替代通信验收。

## 写入与验收一次成链

本轮清单/目标hash → 精确元数据（仅必要时）→ 一份跨文件改动计划 → 差异核对和有保护的写入 → 一次受影响检查。并发hash不符只重算冲突部分，不覆盖未保存内容；已有授权不要求用户逐点批准。

至少交付设备新增/修改/删除数、点新增/修改/删除数、绑定读/写更新数、ID保持情况和未解决引用。离线检查通过只表示其覆盖的结构合法；用户要求运行验证时，另核真实请求的新地址/类型、控件读取、按钮写入与读回，旧地址未被误写。设备禁用要看无连接/无采集/读写被拒，不能以旧缓存值当通过。

本轮仅分析/维护技能时只做文档、路由、文件一致性检查；不启动模型或PLC、不生成案例、不编译产品。不能把本页规则或计划器建议标成实际dev/点位/绑定全功能已验收。
