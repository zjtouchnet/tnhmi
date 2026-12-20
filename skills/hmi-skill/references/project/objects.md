# 按工程对象查询和批量修改

适用于已保存的工程，直接使用本地文件，命令从技能目录执行。一次查明目标和可写字段，避免逐页扫描、凭数组下标写控件。命令不会自动启动模型、连接设备或取得发布权限。

## 从点位追到二维和三维对象

先用 `impact` 或 `objects --impact` 检查同一点对页面、业务配置和三维对象的影响。查看
`sceneTarget` 中的实例状态、属性名或联动输入名。输入下的 `consumers` 区分直接动作、规则触发、
等待与条件，最多展示 12 条。若有 `consumersTruncated`，按输入名回查该控件的完整联动配置。
实例的设备编号仅标识场景里的物体，采集设备要看数据源里的 deviceId。
先检查状态属性是否覆盖了旧状态源，再检查页面绑定是否覆盖了同名读取。
已覆盖、停用、地址重叠及动态脚本单列复核。设计器 `hmi_project_review` 的 `sceneBinding`
给出配置地址和覆盖标记，仅用于定位。实际播放还取决于规则、条件、优先级和运行数据。

## 检查动作读写

查点位或控件时，在 `objects --impact` 中同时查看动作来源。HTTP 请求参数和数据库筛选条件会读值，返回值可以写入点位、表格、曲线或普通控件。按 `pathComponents` 定位保存的配置，结合 `read`、`write` 和复核标记判断方向。三维实例也可能单独配置动作。
复制一组控件时保留关联的输入和输出。换点先核对目标的读写权限，停用的输出、条件分支和脚本单独复核。查询引用不执行外部请求，工程中的映射不能证明接口已响应或设备已写入。

## 从名称查到确定的目标

```text
python scripts/hmi.py objects <工程.tnp> --search 压力
python scripts/hmi.py objects <工程.tnp> --kind widget --page overview --id title
python scripts/hmi.py objects <工程.tnp> --kind point --device 0 --id 1001
python scripts/hmi.py objects <工程.tnp> --targets-file <目标.json> --revision <revision>
```

不带筛选时 counts 为全工程各类数量，items 为目标摘要。--search 匹配名称、ID、种类和可公开的控件静态文案预览，不搜索输入值、凭据和脚本正文。用途、关联和自然语言候选请用 [focus](file-mode-retrieval.md)。默认返回 12 条，--limit 最多 32。用 nextOffset 续查时带相同筛选、--offset 和原 --revision。换工程、版本改变或有手工修改都要重新查询。

明细使用返回的 target，原样保留大小写，ID、pageId 和 deviceId 都是字符串。不能凭显示名称、忽略大小写或猜测作用域直接写入。同名、定位不唯一或没有对应对象时先处理歧义。多个目标合并成一个 JSON 数组，一次最多 16 项，适合一次读取跨页和跨文件对象。

```json
[
  {"kind":"widget","pageId":"overview","id":"title"},
  {"kind":"point","deviceId":"0","id":"1001"},
  {"kind":"alarm","id":"alarm_pressure_high"}
]
```

以明细的 writable 和 fields 为准。value 是原生类型，长文本带 truncated 时只供预览，不要用它回填全文。links.sample 最多列出 8 条直接关系。review 为真需复核，不能当成确认绑定。脚本按配对页面 ID 查询，列出配对路径和脚本来源的引用，不展开源码。权限关系只代表配置声明，不能当成运行账号或登录验证结果。

| kind | 标识 | 可处理的范围 |
|---|---|---|
| project、page | projectId、ui_code | 已有显示名称、页面尺寸和背景等属性 |
| widget | widgetId 和 pageId | 位置、尺寸、显示名称及支持的静态标题 |
| device、point | deviceId，或 pointId 加所属 deviceId | 已有显示名称和点位说明，本地设备固定名称只读 |
| alarm、history | eventId、groupId | 名称及报警消息 |
| pid、recipe | id、recipeId | 已有说明字段 |
| script、template、simulation | 页面 ID、模板实例页面 ID、simulation | 定位与关系查询 |
| role、permission | roleId、permissionId | 查声明，不读取账户和凭据 |

## 跨模块目标一次保存

当后一步依赖本次新增的点、页面或控件，或多组操作必须一起成功时，优先用 `sequence`。它在工程外预演，逐步重读对象，再把所有变更合成一次工程事务。只使用现有原生对象操作，不需要 MCP。普通单轮工作继续使用 workflow。只读查询不生成步骤文件。

大型工程尽量把同一目标的相关步骤放在一次 sequence 中，避免逐页重复发起全工程检查。工具在隔离副本中复用内容相同的解析和校验结果，每次新命令仍从磁盘读取。无需为每一步另跑 prepare、plan、apply。涉及批量或写入风险时仍按下文先预演再保存。

1. 从 objects 获取当前 revision、页面和设备归属。检查目标是否存在、地址是否空闲、类型和权限是否匹配。先收集用户已确定的目标，缺失地址或意图单列确认，不得编造。请勿将未知步骤塞进必须整体成功的序列。
2. 在工程和技能目录外新建本次私有工作目录。另写 UTF-8 JSON 文件，使用下方任一种格式。每轮操作继续遵循本页各模块规则。设备、页面和绑定之间的刷新由工具在隔离副本中处理。
3. 小范围授权修改可直接 advance；跨设备、批量变更或有写入影响时先 plan，核对每步和总计的 changeImpact、写入变化及提示，再把同一文件和输出的 planHash 交给 advance。原工程版本、请求文件字节或计划产物变化都会使旧计划失效。已有人工修改时先读取新版本并重新规划。

```text
python scripts/hmi.py sequence <工程.tnp> plan --steps-file <请求.json> --work-dir <私有目录>
python scripts/hmi.py sequence <工程.tnp> advance --steps-file <请求.json> --work-dir <私有目录> --plan-hash <planHash>
python scripts/hmi.py sequence <工程.tnp> status --work-dir <私有目录>
python scripts/hmi.py sequence <工程.tnp> undo --work-dir <私有目录> --plan-hash <planHash>
```

**简写** 使用同一份 `{"revision":"…","operations":[…]}`。按实际执行顺序排列，使用确定的目标 ID。工具会把连续兼容操作分步，保留轮内依赖。跨组依赖应指向之前的操作。需要临时引用、显式控制顺序或隔离同类步骤时改用 steps。

**显式步骤** 适用于新增目标。下面以本地设备 0 为例，点号、地址和页面名仅在未占用且配置匹配时可用。

```json
{
  "revision": "<objects 返回的 revision>",
  "steps": [
    {
      "id": "device",
      "operations": [
        {
          "id": "sensor",
          "op": "points.add",
          "deviceId": "0",
          "points": [
            {
              "pointId": "2009",
              "name": "SparePV",
              "segment": "LW",
              "address": "8",
              "dataType": "UINT16",
              "accessMode": "read"
            }
          ]
        }
      ]
    },
    {
      "id": "screen",
      "operations": [
        {
          "id": "panel",
          "op": "createPage",
          "target": {
            "kind": "page",
            "id": "shift"
          },
          "widgets": [
            {
              "type": "lcd",
              "x": 40,
              "y": 40,
              "tempRef": "pv"
            }
          ],
          "lua": "-- {{cid:pv}}\n"
        }
      ]
    },
    {
      "id": "wire",
      "dependsOn": [
        "device",
        "screen"
      ],
      "operations": [
        {
          "id": "display",
          "op": "bindRead",
          "target": {
            "kind": "widget",
            "pageId": "shift",
            "fromStep": "screen",
            "tempRef": "pv"
          },
          "point": {
            "kind": "point",
            "deviceId": "0",
            "id": "2009"
          }
        }
      ]
    }
  ]
}
```

- 最多 16 步，每步最多 64 个操作，总计最多 256 个。步骤名和操作名分别唯一，使用小写字母或数字开头，后续可加下划线和短横线。步骤级 dependsOn 排定先后，操作级 dependsOn 留在同一步内。循环、未解析引用、后续操作破坏先前验收或模板只完成一部分时，停止并检查 stepId 等定位信息。
- 绑定新控件时，用 fromStep 指定先前的结构步骤，pageId 和 tempRef 必须同时匹配。不要再给 id。控件默认值、样式、初始脚本在创建时给出。临时引用仅在本次请求内有效，不猜生成的 CID。已有控件用普通目标。动态 Lua 和带事件的非确定性复制需要单独处理。
- advance 可带 --designer 指向可信设计器以预览并构建。saved 为真时，文件已经提交，即便后续原生验证失败也不能重写。相同请求在原目录重试不会追加变更。status 的影响摘要属于原回执，projectChanged 为真时需重新查询。保留私有目录用于整轮撤销，它可能含原始工程数据，不要随工程发布。
- 撤销核对整套工程源文件及撤销包，出现后续手改则停止。若事务中断，先执行 `sequence <工程.tnp> recover --work-dir <私有目录>`，审阅恢复记录后按需追加 --repair。禁止删除锁或回执来绕过恢复。

## 从目标生成一轮变更

以下示例针对 assets/examples/local-monitoring 的副本。核实 fields 后将查询返回的 revision 和操作数组写入工程外的 UTF-8 JSON。每项 id 为唯一任务名，可以用 dependsOn 引用其他任务名。直接填写希望得到的 set，不写路径、旧值、数组下标、散列或验收脚本。

```json
{
  "revision":"<查询返回的revision>",
  "operations":[
    {"id":"title","target":{"kind":"widget","pageId":"overview","id":"title"},"set":{"text":"供水站总览","x":48}},
    {"id":"alarm","target":{"kind":"alarm","id":"alarm_pressure_high"},"set":{"name":"管路压力高限"}}
  ]
}
```

```text
python scripts/hmi.py workflow <工程.tnp> prepare --operations-file <变更.json> --work-dir <空目录>
python scripts/hmi.py workflow <工程.tnp> plan --work-dir <同一目录>
python scripts/hmi.py workflow <工程.tnp> advance --work-dir <同一目录> --work-hash <prepare返回的workHash>
```

prepare 和 plan 不写工程。用户授权修改后才用 advance，它会提交并读回，按需带 --designer 构建预览。工作目录用工程和技能之外的新私有目录。状态、失败恢复和撤销见 [工作流](workflow.md)。一轮最多 64 项任务、512 条检查、32 个文件，每个文件不超过 256 个变更。

- 收到 revise_operations 时按 affected 和 failure 核对源操作，在新空目录重新准备。对象变更已内嵌，不用分片覆盖。
- 返回 operationIndex 时按从 0 开始的序号检查对应任务。全部字段已经满足会提示 unchanged_operation，核实后移除该项再准备。部分已满足的字段仍会参加验收。
- 页面控件、设备点组和标量读取绑定见下文。独立脚本和权限仍走专用流程。点位整体改绑先用 [relink](file-mode-retrieval.md) 预检。不要将运行开关、地址、脚本、账号或嵌套对象塞进 set。
- 保存成功只代表声明落盘。检查控件布局、动作、数据反馈和权限行为时仍需相应的设计器或隔离运行端验证。

## 全工程影响与批量改绑

先确认范围。只改一个显示控件用 bindRead，修改点位自身用 points.update。用户明确要把已有点位的引用在全工程中换到兼容的新点位，才使用本节的批量改绑。保留点位定义和其它无关内容。

```text
python scripts/hmi.py objects <工程.tnp> --kind point --device 0 --id 1001 --impact --limit 8
python scripts/hmi.py objects <工程.tnp> --targets-file <目标数组.json> --impact --revision <revision> --offset <nextOffset>
```

单个目标用稳定 ID 以及所属设备或页面。多个目标在工程外写 1 至 16 个精确选择器组成的数组。翻页必须保留相同目标和 revision。先看 impact.byDomain、byStatus、writeRisk 和 total，再按 items 定位文件、字段或行。通过 targetIndexes 对应输入目标。direct 是直接关联，indirect 只追踪最多三条已确认语义边，unknown 可能无法精确归属。区分 confirmed、review 和 unknown。动态 Lua、未确定引用和潜在写入需单独核对。静态查询无法证明现场动作。

明确全工程范围和数字 ID 时可直接执行 `workflow <工程.tnp> prepare --goal "把全工程点位 1001 改绑到 2009；把全工程点位 1002 改绑到 2010" --work-dir <工程外空目录>`。确认每项 generated 和 writeAddressChanged、writeReferenceCount。带局部范围、限制或例外的请求不得简化为全工程改绑。其它情况可用 focus --request 返回的 plan.suggestedOperations，或按下列格式写入工程外文件。

```json
{
  "revision": "<查询得到的 revision>",
  "operations": [
    {"id":"pressure","op":"points.relink","target":{"kind":"point","deviceId":"0","id":"1001"},"replacement":{"kind":"point","deviceId":"0","id":"2009"}},
    {"id":"run","op":"points.relink","target":{"kind":"point","deviceId":"0","id":"1002"},"replacement":{"kind":"point","deviceId":"0","id":"2010"}}
  ]
}
```

用 [workflow prepare --operations-file](workflow.md) 单独准备这一组操作。逐项确认用途、单位、类型、可写性和写地址影响。禁止重复源、链式、循环、自指和混入其它编辑。无引用、需要复核或无法独立验证的映射不写入，按 code、reasons 集中列出待确认项。不得通过直接替换全文绕过。plan 预演，advance 带原 workHash 保存并读回。核对 changeImpact 和各任务验收，必要时对同一工作目录执行 undo。

如果出现 captionReview，按 targets 复核改绑页面中仍提及原地址的静态标题或提示。只检查可编辑文案控件的 props.text 和常见段名加数字地址，每个任务最多列出 8 个控件。提示可能是在讲另一台设备或历史地址，默认保留。确认用途后按新 revision 单独修改文字并预览，不能用全局查找替换。

## 共享页与单机差异

精确查 page、widget 或 template 时读取 inheritance。变更多台同类设备时，用 [template.sync](shared-page-templates.md) 一次更新公共页属性、实例和继承记录。只改一台时直接针对它的页面和控件操作，后续同步保留单独修改。

## 从对象生成页面、设备和读取绑定

`objects` 返回的 operations 列出工具支持的操作种类。具体目标仍须通过 prepare 和 plan。下列每个 JSON 数组分别作为上文的 operations，每轮重新取 revision 并新建工作目录。先处理能确定的内容，集中列出缺少的驱动、型号、地址和目标点位供确认。不要替用户启用采集或添加写动作。

### 设备与点位单独成轮

仪器自定义协议使用 [device.customLua.create](../devices/custom-lua.md)，按脚本静态头一次新增一台停用设备和只读点表。此操作不依赖固定驱动快照，不执行脚本。

使用配套 Lua 工具，必要时由环境指定 TN_HMI_LUA_PATH。先按设备目录查询真实 driverId、model、interface 和地址格式。新设备禁用，连接信息只从本次明确提供的原生连接字段设置。禁用设备不能直接做 bindRead。下例仅在对应 ID 空闲时使用。

```json
[
  {"id":"plc","op":"device.create","driverId":"modbus_tcp","model":"Modbus TCP","interface":"Ethernet","deviceId":"1007","deviceCode":"PLC_A"},
  {"id":"pv","op":"points.add","dependsOn":["plc"],"deviceId":"1007","points":[{"pointId":"2007","name":"PressureA","segment":"4x","address":"0","dataType":"UINT16","accessMode":"read"}]}
]
```

- 连续地址可将 points 换成 `"range":{"startAddress":"0","step":1,"count":3,"namePrefix":"Flow_","template":{"segment":"4x","dataType":"UINT16","accessMode":"read"}}`。每次最多 1000 项，仍受工程规则限制。按实际回执和 objects 复查生成的 ID、地址及类型。
- 复用点组时可在新一轮用 `{"id":"group","op":"points.copy","sourceDeviceId":"1007","deviceId":"1007","points":[{"sourceId":"2007","pointId":"2008","name":"PressureB","address":"1"}]}`。可换成新建的同驱动目标并加 dependsOn。仅复制本机或通用 Modbus TCP 可直接读取的标量点布局，指定新 ID、名称和地址。生成只读点，不克隆原连接、脚本、写权限、上报和业务逻辑。源点须已保存。
- 设备改名用 `{"id":"name","op":"device.update","deviceId":"1007","patch":{"displayName":"二号站"}}`。点名用 `{"id":"tag","op":"points.update","deviceId":"1007","pointIds":["2007"],"patch":{"name":"FeedPressure"}}`。保留稳定 ID。涉及名称引用、冲突或不能解析的 Lua 时，按 device_rename_requires_review 复核，勿用普通字段覆盖绕过检查。

### 页面、控件与配对 Lua

```json
[
  {"id":"shift","op":"createPage","target":{"kind":"page","id":"shift"},"page":{"displayName":"交接","pageWidth":1280,"pageHeight":720},"widgets":[{"type":"lcd","tempRef":"reading","x":40,"y":80}],"lua":"-- {{cid:reading}}\n"}
]
```

新页可给相对 pages 的已有 folder，初始控件和 Lua 一次传入。已有页用 addWidget 加 widgets。给控件起本轮唯一的 tempRef，脚本用 `{{cid:名称}}`。prepare 返回 tempRefMap，保存后重新定位。已有页的 lua 为原生 appendText 或 replaceText 数组。不要把控件 ID 当成业务点位 ID。

```json
[
  {"id":"copy","op":"copyWidgets","target":{"kind":"page","id":"shift"},"sources":[{"target":{"kind":"widget","pageId":"overview","id":"pressure_label"},"tempRef":"caption"}],"dx":300,"dy":100},
  {"id":"add","op":"addWidget","target":{"kind":"page","id":"shift"},"widgets":[{"type":"label","tempRef":"note","x":40,"y":400,"props":{"text":"交接记录"}}]}
]
```

同一次复制的源控件须来自同一页，允许跨页复制。检查偏移后的位置、引用和配对 Lua。按 `{"id":"remove","op":"removeWidget","target":{"kind":"widget","pageId":"overview","id":"title"}}` 删除前先查权限、控件关联与 Lua。保留被引用控件，待引用处理完再删除。同页结构操作共享 CID 分配，设备轮共享设备计划，合并结果见 operationIds。跨组依赖互相等待时分轮。

### 给已有显示控件绑定一个可读点

```json
[
  {"id":"pv","op":"bindRead","target":{"kind":"widget","pageId":"overview","id":"pressure_label"},"point":{"kind":"point","deviceId":"0","id":"1001"}}
]
```

同页可绑定多个不同控件。此轮同一文件只放 bindRead，不能同时修改该页结构和属性。仅处理已启用的本地 HMI 和可核验的通用 Modbus TCP 直接读取。支持 label、lcd、bit_lamp、word_lamp、pro_h、pro_v，按标量类型匹配。拒绝写联动、冲突表达式和显式页面覆盖。检查原生 readDevice、已有镜像和指向目标点的 read 关系。图表和 SVG 多列数据沿用图库专用规则。

设备与读取绑定撤销要求原目标文件仍与回执一致。撤销多轮从最后一轮开始，发现后续修改先保留并复核。工作目录含操作、脚本及私有恢复数据，不随工程发布。
