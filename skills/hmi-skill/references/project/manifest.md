# 工程清单、目录与模拟数据

## 文件布局

快速创建：`python scripts/hmi.py list-templates` 列出随包完整工程；`python scripts/hmi.py init <不存在的新目录> --template <精确模板名>` 直接复制，包括页面/Lua/设备/模拟数据。默认模板是 starter。较完整示例可作为结构起点，但复制后必须按当前需求改名、地址、绑定、阈值、权限和 enabled 标志；演示参数不是生产默认。目标已存在时命令拒绝覆盖，用增量编辑流程处理。

AI 工具已创建空工作目录时可显式使用 `init <工作区> --into-workspace`。只允许目录为空，或仅有 `.tn-ai/.git` 元数据目录；元数据不覆盖，模板文件也使用独占创建。已有 `.tnp`、页面、设备或其它用户文件时仍拒绝，不能用这个开关重建旧工程。普通 init 的拒绝覆盖行为保持不变。

```text
project.tnp
simulation.json
pages/
  home.tui
  home.lua
  process/
    line1.tui
    line1.lua
device/
  local_hmi.json
  plc1.json
build/
  Demo.xdp
```

工程清单必须以 `.tnp` 结尾。`paths.pages/devices/buildOutput` 是相对清单目录的路径，buildOutput 必须是 `.xdp`。`build.buildOutput` 不生效，设计器保存时可能移除它。遇到两处同时填写，读回 `paths.buildOutput` 并报告差异，未经确认不要改写实际输出位置。不加入其他路径字段；历史 `paths.resources` 仅兼容读取，保存会移除。页面文件基名对应 `ui_code`，磁盘子目录决定页面分类，source `.tui` 不写 `pageFolderId`。首页 `homePageId` 指向存在的页面，跨子目录的页面 ID 也不能重复。

## 清单字段

| 字段 | 真实结构与含义 |
|---|---|
| schemaVersion | 数字 1 |
| projectId/name/displayName | 非空字符串，工程 ID、内部名、显示名 |
| homePageId | 合法页面文件基名，不带路径和扩展名 |
| paths | pages、devices、buildOutput 三个相对路径 |
| build | target 非空（通常 tn_app），minimumRuntimeSchema 正整数 |
| settings | 工程设置对象，按业务分类文档修改 |
| history | 必须包含 groups 数组 |
| events | schemaVersion=1，必须有customEventTypes/customSubEventTypes/events三个数组及settings对象；没有报警规则也要保留空节 |
| recipes | 配方数组 |
| security | 可选的 manifest 层对象；schemaVersion=1，users/roles/permissions 数组。缺省或空对象会被加载器补成空节 |
| variables/pidLoops | 工程数据文档支持的可选数组，详见设备和逻辑分类 |

SourceProjectManifest 与 SourceProjectDataDocument 共读一个 `.tnp`，保存时合并成单一根对象，不是两份互相竞争的配置文件。manifest 层含 `security`，project-data 层含 `variables`、`pidLoops` 等；两层在 `.tnp` 根并存。已有字段不能仅因为老 JSON Schema 没列出就删除。

没有事件的原生空节示例：`"events":{"schemaVersion":1,"customEventTypes":[],"customSubEventTypes":[],"events":[],"settings":{"history":{},"presentation":{}}}`。不能简化为仅schemaVersion/events；原生SourceEventDocument仍会拒绝。新工程宜从随包starter保留清单骨架；已有工程补齐缺项时保留原有事件类型、规则、设置与未知扩展，不整节覆盖。

## 模拟数据

`simulation.json` 是已有的独立同目录侧车，结构为 `{"schemaVersion":1,"simulations":[]}`，由 `SimulationConfigStorage` 读写。文件存在时覆盖 `.tnp` 的旧 `collectInfoSimulations`；缺失时才回退旧数组，旧数组也没有时为空。`.tnp.collectInfoSimulations` 仅为兼容旧工程的 legacy-load-only 字段，新保存会移除它并写入侧车。不要各写一份冲突数据；设备模拟数据不等于真实采集值。

## 文件名与编码

使用跨平台安全基名，排除 `..`、路径分隔符、Windows 保留名称和控制字符。JSON 使用 UTF-8，数值不转字符串；脚本读取时保留 UTF-8/GBK 原编码，编辑时不隐式重编码整套工程。公共 Lua 模块可以放在 pages 下，没有同名 `.tui`；空页面脚本可以不创建，但复制模板时保留配对文件最清楚。

## 源码依据

- `src/document/SourceProjectManifest.cpp`：load、validate、toJson、resolvePath。
- `src/document/SourceProjectStorage.cpp`：writeInitialFiles、loadProject、saveProject、cloneProject。
- `src/document/SourceProjectDataDocument.cpp`：loadJson、toJson。
- `src/document/SimulationConfigStorage.cpp`：filePath、load、serialize。
- `assets/schemas/tnp-project.schema.json`：合并后的 `.tnp` 根；`assets/schemas/tnp-project-data.schema.json`：project-data 写入层；`assets/schemas/simulation.schema.json`：已有侧车格式。Canonical skill 副本位于 `catalogs/project-schemas/`。

上述关键文件的便携副本位于 `catalogs/source-contracts/designer/` 下的同名路径加 `.txt`，生成工程无需本机仓库。
