---
name: hmi-skill
description: 创建和修改 TN HMI 组态工程。直接编辑 .tnp、.tui、设备 JSON 和 Lua，支持按钮、PLC 点表、绑定、图库图片与 value、SVG 多列图表、报警、趋势、配方及权限。按通讯手册优先配置内置协议，未覆盖时编写 custom_lua 脚本并配置。普通文件编辑无需 MCP。
---

# TN HMI 工程技能

先确定可写范围。只读请求不写入。遵守宿主权限、用户指定的阶段和语言。已有工程、设计器草稿、只读目标和外设不得当成新目录。被拒后禁止换通道绕过。同一文件每轮只走一个写入通道。

## 已保存，继续验收

workflow 或 sequence 回执 saved=true 但 verification_failed 时，禁止重做保存。报告原生错误码和未验项，保留工作目录。只有原生验收已获授权且宿主具备权限时，按[保存后单独验收](references/project/workflow.md#保存后单独验收)核对原回执并用 verify-saved。仅问进度时只读 resume。

## 中断后只问是否保存、还缺什么验收

共享脚本原工作目录中有 spec.json、before.lua、after.lua、plan.json，原回执路径为 receipt.json（可能还未生成）时，**只调用一次**。原工作目录是当前目录时用以下命令，工程不在直属子目录时将 resume 后的点换为 .tnp 路径。

```sh
python -B "<技能目录>/scripts/hmi.py" resume . --work-dir . --shared-lua --brief
```

按 saveVerdict、finding 和 notAssessed 直接答复。unknown 表示无法确认，绝不能说未保存。written 只表示本次检查是否写入。结束只读任务。applied 已保存，undone 已撤销，ready 尚未保存。stale、blocked、write_pending 说明待核对，报告 code 或 journalState。不能逐页扫描、用脚本一致替代工程验证或重放写入。自定义文件名按[共享脚本](references/project/bounded-io.md#共享-lua-分片与增量更新)，其它断点按[工作流](references/project/workflow.md)。

## 首次只改已生成工程的共享 Lua

若已确定只改一个顶层 Lua 函数，优先按[单函数更新](references/project/bounded-io.md#单函数更新)提取它。after.lua 只写替换函数，下方命令加 `--function 函数名`。冲突停下，不覆盖手改。其余情况按原稿完整写好 after.lua。工程指含 .tnp 的目录。

```sh
python -B "<技能目录>/scripts/shared_lua_plan.py" 工程 --spec spec.json --before before.lua --after after.lua --output plan.json
```

有 cycle.localPoints 时给计划命令加 `--check-local`。核对目标且获授权才用 `python "<技能目录>/scripts/hmi.py" apply 工程 --changes-file plan.json --receipt receipt.json --brief` 保存一次，再用上方 resume 命令查证。

## 从本地生成草稿继续

任务明确要求从已有 spec.json、logic.lua 修复后生成到新目录时，只读两份草稿、指定需求和验收差异。目录中已有可编辑工程且用户要原地修改时，改走下方“其他任务”，避免丢失手改。局部业务反馈问题直接修正涉及的函数，不查底层控件、脚本生成器、测试和图库。只有缺少输入格式时再看[本地联动](references/pages/local-cycle.md)。已有明确要求的参数、字段、独立动作必须保留。用指定的全新子目录运行一次 `python "技能目录/scripts/project_builder.py" ./新目录 --spec spec.json --shared-lua logic.lua --receipt`，补上原有校验参数。回执完整就报告结果与待验项，不复读已有数据。

## 三维设备建模

专用工业设备、机械总成、复杂配管或曲面要求自主精建时，先读[工业 Blender 建模](references/project/blender-industrial.md)，用 kit 做参数化零件与多角度复核。图库已有合适整机时优先复用。场景编排、照片与设备清单见[三维场景生成](references/project/scene-generation.md)。

## 新目录 · 本地多页工程

有文件写入权限、从空目录创建本地演示或培训工程，先选一条路径。

- **按测量阈值切换工序、分段处理物料、控制工艺参数**。即使带联锁和故障演练也优先本条。要求工艺设备图时只执行一次 `python -B "技能目录/scripts/local_draft.py" guide --process --equipment "设备种类"`，按设备重复 --equipment，传入短名称和可用通称。先理解操作目的。流程、操作和处置页优先用 design.canvas 自主构图，按现场关系就近排设备、反馈和动作，构成分析可单独用 share。用同系列图库图，避免每页铺相同卡片。结果已含完整说明和图库候选。无需设备图或命令不可用时只读[分段工艺](references/pages/local-process.md)。
- **共用异常停机**。2–3 台分别启停、同一异常全部停机、恢复且确认后手动复位，无论计时计件、饼图、并行或互斥，优先本条。独立报警或其他复位条件走通用路径。
  - 逐台配图库图只用这一条命令获取完整说明与图库候选，**跳过文档读取**。运行 `python -B "技能目录/scripts/local_draft.py" guide --interlock --equipment "设备种类"`。不同种类重复 --equipment。只传名称（汉字或字母开头，限中英文、数字、空格、下划线、连字符），不拼用户原话。按结果末尾命令生成。
  - 不配图或命令不可用时只读[共用报警闭锁](references/pages/local-interlock.md)。
- **无共用全停报警的多台独立启停、分别计时计件**，即使含三维监控、切页和饼图，也用[本地联动](references/pages/local-cycle.md)。用户给出三维图库名称时原样写入 design.scene，生成器会解析和打包，禁止用二维图片搜索工具查模型。本条适用于本地未指定地址的独立计时，不用于分段工艺或到量自动停机。
- **多段计时、每周期一件、按目标自动停机**，含周期分类与饼图，只读[定量培训](references/pages/timed-batch.md)，接着写 spec.json 和 logic.lua。无需另读多页生成、示例或实现源码。
- **其他连续运行、启停互锁、报警确认、累计量或分项占比**，以读数、状态灯、操作按钮和构成图为主，且未指定地址时，只读[本地联动](references/pages/local-cycle.md)。多台分别启停且单独停只需清本机运行位，使用 design.pairs。按需求写 spec.json 和 logic.lua，生成器处理跨页联动。
- 其他新建任务直接读[多页生成](references/pages/project-builder.md)。以下任务已含完整契约：本地点表、读数和状态灯、按钮、工序计时和计件、跨页联动、导航、BCG 构成分析、图库设备和三维组合。

- 如果宿主要求只返回本地联动草稿，使用上述匹配的联动或闭锁说明中生成命令之前的部分，仅按约定输出完整 JSON 和 Lua，不能写入或执行。宿主已有完整回答时走[只读草稿交接](references/pages/project-builder.md#可选的只读草稿交接)，无需重新生成。普通创建仍按下文执行。
- 需求在上述范围内，拿到说明后直接写 ./spec.json 和所需的 ./logic.lua，执行生成命令。先落地可验证的工程。无需另查控件、图库索引、Lua API、定时器、文件格式或通用指南。只有实际缺少的能力才按该页的链接补查。不要把相关文档当作待办列表。
- 根据用户的工艺、空间、风格独立布局，例子只借用法。优先原生控件，动态素材使用真实图库引用。保持命令与反馈分离。禁止虚构现场点位或把培训逻辑当成现场控制。
- 输出用工作目录下尚不存在的子目录，如 `./NewPanel01`。命令明确报参数或校验错误时，依据错误和已写的 spec.json / logic.lua 直接修正。不要反复列目录、翻生成器源码或扫描技能库。只有结果不明时才核实原批次和已保存文件，不重放写入。禁止覆盖已有目录、删除锁或自动发布。
- 生成时加 `--receipt`。成功后直接按 staticReceipt 和 Review 核对首页、各页按钮、回调、导航目标、点位、图表，说明交付路径和未实跑项，完成本次创建。不要再次逐页读文件或启动命令重复确认。回执省略、实际报错或用户另要求运行时，再只查缺项。遇到中断先核实已保存的文件、版本和执行结果，只续缺失部分。

## 已有工程 · Excel / CSV 点表补点

只读[采集助手](references/project/acquisition.md)的「已有工程导入点表」小节，按其中三条命令走 point_table.py --prepare。它已包含预演、分表计数和冲突行。不再另读工程文件、整表、操作文件、通用工作流文档或源码。

## 其他任务

已有工程、单页、特殊布局、控件选型、设计器连接、场景重建、设备接入和业务配置，先按[任务指南](references/task-guide.md)选择对应步骤，保留手改、稳定 ID、原生类型和未要求修改的内容。外设通讯及试读须在授权内，缺失参数集中确认，写入、部署和发布独立授权。

保留原生 .tnp、.tui 和配套 .lua。交付时区分静态检查、正式运行与现场验证。验收按钮需触发实际控件，核对动作次数、可见反馈和读回值。截图与回读不一致时保留两者并报未通过。
