# 多代理并行修改一个工程

适合把一轮自然语言需求拆成多个可独立检查的结果。协调者负责拆分需求、分发、解决歧义和唯一一次保存。workflow 使用已保存的原生工程文件，无需 MCP，不会调用模型或自动启动子代理。私有工作目录含工程片段和撤销数据，应放在工程和技能目录外，每轮单独建立一个空目录，保留至验收与撤销期结束。

## 何时用跨模块步骤

如果能将一个目标拆为现有对象操作，且后一步依赖新建的点位或控件，优先使用 [sequence](objects.md#跨模块目标一次保存)。它可串行预演多步并整轮保存。仍需多个代理分别编写变更片段、处理未决问题或自由修改脚本时用下方 workflow。

## 从目标推进到结果

用户已授权修改时，协调者可以用 advance。它会实际保存工程。仅分析或等待确认时停在 plan。以下命令从技能根目录运行，工作目录须预先建立，位于工程与技能目录外。

```text
python scripts/hmi.py workflow <工程.tnp> prepare --work-dir <空目录> --goal "将页面 home 的控件 title_label 的文本改为“生产总览”"
python scripts/hmi.py workflow <工程.tnp> advance --work-dir <同一目录> --work-hash <prepare返回的workHash>
```

prepare 可拆分明确独立的编号列表、换行和分号，“先…，再…”形成依赖。遇到限定条件、指代或脚本时保留完整需求，先核对上下文。只有示例句式且页面与控件 ID 精确唯一、原文本存在且有变化时，才直接生成替换和检查。其他目标由当前 AI 拆解或处理。已经满足的需求先核实，无需重复写入。

对象属性、页面与控件结构、设备点组及只读绑定可用 [objects 和 --operations-file](objects.md) 自动生成变更和验收条件。复杂目标优先由协调者使用 --requests-file，给每项增加独立的 acceptance 数组，格式与下文 checks 相同。验收条件应来自用户需求。比如要求改标题，可预先写入以下任务。

```json
[{"id":"title","request":"查找页面 home","acceptance":[{"kind":"widget","pageId":"home","widgetId":"title_label","pathComponents":["props","text"],"equals":"生产总览"}]}]
```

保留 prepare 返回的 workHash，供每次 advance 核对主清单。代理只写任务分片，不能改主清单或把验收目标改成实际输出。分片可以补充 checks，已有 acceptance 时也可只给变更。未提供独立条件时靠分片检查，协调者需额外对照原需求。自动修正仅针对有独立控件断言、文件散列匹配、原值与目标值均能唯一核实的控件索引，见 fixes。它不修改代理原稿。

| advance 状态 | 协调者下一步 |
|---|---|
| dispatch | 将外层 revision 和每个 dispatch 条目分别交给对应代理，或自行完成。一次最多 8 项，remaining 是其余就绪数，waiting 还需等待依赖。按 resultFile 写入后继续 advance。 |
| clarify | 汇总 questions，一次询问确实缺失的信息。核实后在相应分片写 resolved 和变更，保留原主清单。 |
| needs_correction | 查看 failure、affected 和 dispatch。只修改责任分片，复核受影响的下游。先修依赖，再次推进时会重验所有结果。 |
| blocked | 同一失败输入不重放，最多记录三次不同失败并分派修正。遇到次数上限需人工审查，修正后仍可验收。工程或主清单改变时重新准备。 |
| applied | 已离线保存并读回。written 为假表示沿用原回执。核对下方 changeImpact。 |
| partial | [模板同步](shared-page-templates.md)有未解决实例。按 written、saved 和 templateRound 分开报告已处理与待补充范围，补齐后重查 revision 并用原清单新开一轮。 |
| unchanged | 对比后无需写文件，不生成保存回执或撤销包。 |
| verified | 指定 --designer 或 TN_HMI_DESIGNER_PATH 后原生构建和渲染通过。preview 展示最多 8 张，详细结果见 report，build 指向 XDP。 |
| verification_failed | saved 为真表示已保存。核对报告并解决验证环境问题后，在获授权的设计器宿主执行下方 verify-saved。需要修正工程时另起一轮，或先核对并撤销。 |

构建和渲染仅证明设计器检查结果。需要验证交互、报警和历史时，在授权的隔离环境继续运行测试，核对实际行为。未运行时明确说明。涉及设备写入、发布、删除和权限的操作仍按原授权边界处理。

## 保存后单独验收

有 saved=true、verification_failed 时，保留原工程路径和同一工作目录。交接失败回执的 workHash、planHash、nativeCode 和 report。不要重放 advance、改工程、删除锁或提权。agent_quality_clean_room_failed 表示隔离复制失败，无法单凭此码认定源文件有错或锁被占用。遇到正在保存或恢复中的工程，先等待原持有方处理。若当前工具没有权限完成验收，交给有正常访问权限的正式设计器宿主处理。

```text
python -B scripts/hmi.py workflow <原工程> verify-saved --work-dir <原工作目录> --work-hash <原workHash> --plan-hash <原planHash> --designer <已确认的设计器可执行文件> --brief
```

对 sequence 多步骤变更，换用 `python -B scripts/hmi.py sequence <原工程> verify-saved --work-dir <原工作目录> --steps-file <原步骤文件> --plan-hash <原planHash> --designer <已确认的设计器可执行文件> --brief`。步骤文件内容须与回执绑定的 workHash 一致。

只在用户已授权本机原生验收时执行。旧回执缺少标识时可用 `hmi.py resume <原工程> --work-dir <原工作目录>` 读回两个哈希，核对原任务和版本。verify-saved 只在工作目录生成新的验收报告、页面 PNG 和 XDP，不补写工程。原回执丢失、工程已变、已撤销、任务或计划不一致时停止。不要把历史成功当作当前验收。只有本次 verified、written=false 及产物一致才能报告原生验收通过。业务动作和设备通信仍需独立验证。

## 准备和分工

以下命令从技能目录运行，替换尖括号中的参数。小任务也可用多个 `--request "查找页面 home"` 代替 --requests-file，自动编号 task1、task2。任务文件是 UTF-8 JSON 数组，允许 1 到 64 项，每项 request 最多 2048 字符。用小写英文、数字、下划线或连字符命名，首位为字母或数字，避开保留名称。

```json
[
  {"id":"title","request":"查找页面 home"},
  {"id":"logic","request":"查找页面 home","dependsOn":["title"]}
]
```

```text
python scripts/hmi.py workflow <工程.tnp> prepare --work-dir <目录> --requests-file <任务.json>
python scripts/hmi.py workflow <工程.tnp> status --work-dir <目录>
```

按 workflow.json 的 waves 分组，同组可并行。status.ready 列出当前可处理的待办，pending 列出所有待办，unresolved 列出定位未确认的任务。每个代理只读分给自己的任务、相关原文及必要的上游结果。context 最多展示 6 个候选和 12 条引用，缺项用 [focus 与 impact](file-mode-retrieval.md) 补查。所有任务都基于同一磁盘版本，依赖描述工作顺序，上游结果不会预先写入工程。先完成确定的片段，集中确认歧义或缺失的地址。只有核实对象后才在片段填写 `"resolved":true`，不要猜测。

## 返回变更和验收条件

每个代理只写自己的 `<id>.task.json`，完成后通知协调者。单人操作也可在 workflow.json 的对应任务内直接填 files 和 checks，两种途径互斥。以下 title.task.json 适用于起步工程，替换 revision 和文件原始字节 SHA-256，实际旧值和控件位置须从目标工程读取。

```json
{
  "id":"title",
  "revision":"<workflow.json 的 revision>",
  "files":[{
    "path":"pages/home.tui",
    "expectedSha256":"<context.sourceHashes 中对应散列>",
    "changes":[{"op":"replace","pathComponents":["widgets",0,"props","text"],"oldValue":"离线工程示例","newValue":"生产总览"}]
  }],
  "checks":[{"kind":"widget","pageId":"home","widgetId":"title_label","pathComponents":["props","text"],"equals":"生产总览"}]
}
```

files 沿用[原生文件编辑](external-file-mode.md)操作。每项都要检查用户要求的实际结果，整轮最多 512 条。checks 可组合下列条件。

- widget 用 pageId 和 widgetId 查唯一控件，属性路径从该控件开始，省略路径与 equals 可查存在性。删除后用 present 为 false，要求页面唯一且仍有有效的 widgets 数组，不能同时指定 equals 或属性路径。
- json 用 path、pathComponents、equals 严格比较原生 JSON 字段和值类型。
- lua 用 path、contains 检查文本，可加 present 为 false 检查旧内容已去除。词法与文本检查不能证明脚本运行成功。
- link 验证明确的引用，例 `{"kind":"link","source":{"kind":"widget","pageId":"home","id":"pressure"},"target":{"kind":"point","deviceId":"0","id":"1001"},"relation":"read"}`。歧义或待复核的引用无法通过。

同文件允许互不重叠的标量替换，相同修改可去重。控件结构、绑定、事件与配对 Lua 交给同一人。movePage 单独执行。普通轮最多 32 个文件，每文件最多 256 项变更。需要全工程改绑时，各任务用 `"pointRelink":{"1001":"2009"}` 代替 files，核实 context.suggestedMapping 和实际目标，单独一轮执行，最多 256 个文件。单个输入或合并计划最多 8 MiB，工作清单和分片合计最多 16 MiB。

## 保存前后的工程影响

每轮 plan 与成功保存均返回 changeImpact。advance 先锁定计划和影响指纹，再提交。保存后重新读文件复算，差异不符触发事务失败与恢复。对象改绑的操作格式和查询见[工程影响](objects.md)。

- objects 统计对象增删及点位端点、设备关键字段、控件类型等变化。references 统计关系增删。writeImpact 指出写入引用或写入目标变化。reviews 显示静态复核项增减。按 modules 和 byCategory 查看影响范围。
- samples 是有限样本，omitted 提示省略量。fingerprint 覆盖被省略的差异。changed 为假仍可能有文字、位置、样式或脚本正文变动，需结合 files、checks、integrity 和实际预览判断。
- status 中 changeImpact 对应原保存回执的 changeImpactRevision。projectChanged 为真时，重新查询现工程。历史回执无法证明当前工程仍然相同。

## 预检、保存和恢复

```text
python scripts/hmi.py workflow <工程.tnp> plan --work-dir <目录>
python scripts/hmi.py workflow <工程.tnp> apply --work-dir <目录> --plan-hash <planHash>
python scripts/hmi.py workflow <工程.tnp> status --work-dir <目录>
python scripts/hmi.py workflow <工程.tnp> undo --work-dir <目录>
```

plan 不写工程。任务未齐时不提交。冲突按 taskIds、path 协调修改，验收失败按 failures 的 taskId 和从 0 开始的 index 定位，再次 plan。工程已变化时用新目录重新准备，保留手改。apply 会重新计算计划、校验暂存结果、保存并读回，再生成回执。可配 --designer 或 TN_HMI_DESIGNER_PATH 请求预览，单独核对 preview 状态。离线通过后仍须按需求验证界面和运行行为。

同一回执再次提交不会重放，status 对已保存工程重新检查。undo 仅按原回执撤销本轮，有冲突时先核对后续修改。若进程意外退出，先确认没有写入者，再用 `python scripts/hmi.py workflow <工程.tnp> recover --work-dir <目录>` 只读检查。核对日志与备份后，确需恢复时追加 --repair，未提交的恢复原内容，已提交的完成清理。无法判定时保留日志，不强制覆盖。

## 断点续作

输出超限、会话中断或保存进程退出后，先使用相同的工程与私有工作目录运行只读检查。已保留原 `workHash` 时一并传入，便于识别主清单或步骤文件变化。sequence 首次保存前的计划只在当时的输出中，续作需传入原步骤文件并重新预演。

```text
python scripts/hmi.py resume <工程.tnp> --work-dir <原目录> --work-hash <原workHash>
python scripts/hmi.py resume <工程.tnp> --work-dir <原目录> --steps-file <原步骤.json> --work-hash <原workHash>
```

| state | 下一步 |
|---|---|
| waiting | 按 `pending.ready` / `pending.unresolved` 核对待办，完整列表用 `workflow status` 查询。 |
| ready | 用原输入运行 `workflow plan` 或 `sequence plan`。核对工程版本、计划与影响范围后，再按原授权决定是否保存。 |
| applied / undone | 核对原保存或撤销回执。`saved: true` 表示当前工程仍匹配已保存版本。运行、现场或设计器验证另看各自回执。 |
| write_pending | 确认写入者是否仍在运行。`journalState` 为 `pendingRollback` 表示回执尚未发布，为 `committed` 表示回执已发布、清理待完成。按 `kind` 使用原目录运行 `workflow recover` 或 `sequence recover` 检查详情，核实后才使用 `--repair`。 |
| stale | 核对当前 `revision`、`checkpointRevision` 与本轮输入。工程有人工改动时先保留现状，再按当前版本重新准备。 |
| blocked | 按 `code` 与 `nextAction` 检查。`same_failed_input` 可从 `correction` 定位失败回执，先纠正受影响的片段。缺少 `checkpoint_missing` 对应证据时先找回原工作目录或步骤文件。 |

生成器共享 Lua 更新的私有目录单独使用如下入口。只在原文件名为 spec.json、before.lua、after.lua、plan.json、receipt.json 时使用，最后一项可尚未生成。已有 planHash 时传给 --work-hash。自定义路径按[共享 Lua 增量更新](bounded-io.md#共享-lua-分片与增量更新)查原回执。不要改名、复制或补造回执。

```sh
python -B scripts/hmi.py resume <工程.tnp> --work-dir <原目录> --shared-lua
```

applied 和 undone 均校验工程版本和脚本替换。ready 是原计划待核对，不能自动执行。write_pending 看 journalAction、journalState，保存和撤销日志分开处理。stale 要核对现有工程改动，blocked 要核对输入证据。只读任务直接报告结果，不能自行修复或重放。静态查证不覆盖业务与运行效果。

只问保存状态时可加 `--brief`，适用于共享脚本、工作流和多步操作。原始返回和退出码由宿主保留。宿主直接按 saveVerdict 呈现结论，finding 说明原因，notAssessed 列出未验证事项。verified_saved 为已保存且与工程一致，verified_undone 为已撤销，plan_only 为原计划待核对，work_pending 为有任务待完成，unknown 为无法确认。不得将 unknown 解释成未保存或失败。written=false 仅表示本次查询没有写文件。stale 即使附带旧的 saved 也不能代表当前工程一致，write_pending 即使 journalState 为 committed 也要等恢复流程核实。

需要模型解释时，先由宿主指定原工作目录、工程和已知计划摘要，运行上述只读命令。独立回答会话只接收 saveVerdict、finding 和 notAssessed 三个字段，按用户语言解释保存状态和未验项。不要把 saved、written 或进程退出码作为模型判断依据。不要转发原私有目录、工程正文、错误全文或原始执行指令。回答不能发起新动作，不得用模型叙述覆盖查证结果。需要工程调整或仿真时使用正常授权工作流。

`resume` 只读取工程与检查点。`saved: null` 表示当前保存结果尚未确认。`write_pending`、`stale` 和 `blocked` 的退出码是 3，供调用端暂停后续写入。
