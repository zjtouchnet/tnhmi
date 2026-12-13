# 离线安装、升级与回退

本工具仅管理第三方客户端能扫描的独立 `hmi-skill` 目录。设计器内置的 `AI/resources` 及子目录由设计器维护，工具会拒绝这些目标。它不联网、不启动客户端、不修改客户端配置。日常[文件编辑](external-file-mode.md)无需运行安装工具。

## 选定位置

先确认客户端实际扫描的工程根和技能位置。示例使用工程下的 `.agents/skills`，各客户端可能使用不同目录。DSH 也支持 `.dsh/skills`，同一工程两处都有 `hmi-skill` 时优先使用 `.dsh`。工具会在结果的 `warnings` 里提示另一份的位置，保留它的全部内容。无需在两处各安装一次。

WorkBuddy 5.11.3 随附的技能扫描组件默认从工程的 `.codebuddy/skills/hmi-skill/SKILL.md` 发现技能。使用下面的命令时将示例里的 `.agents/skills` 换成 `.codebuddy/skills`。在该版本的默认扫描测试中，单独放到 `.agents/skills` 或 `.workbuddy/skills` 都没有命中。装好后在实际会话里核对入口和版本。

若没有自动发现，保留完整解压目录，给支持文件读取的助手指定实际入口。可以这样要求助手验证加载结果。

> 读取 `.agents/skills/hmi-skill/SKILL.md` 及该目录下的 `references/project/external-file-mode.md`。核对 `catalogs/package.json` 的 `skillVersion`，报告实际路径、版本和一条与当前任务有关的操作要求。暂时不要改工程。

按实际位置替换示例路径。分别记录客户端是否能发现入口、读到正文、在测试工程保存并读回。仅看到技能名称或客户端启动成功，仍需验证正文与写入。

使用 Python 3.10 或以上版本，仅需标准库。先在扫描目录外解压可信完整包以取得安装脚本，保留原 ZIP。关闭占用技能目录的客户端和编辑器，从目录外运行。手工选定并创建可写的技能根，确保上级目录也可写，且仅受信任的用户能改动它们。`--root` 指向已有的技能根，脚本只安装其下的 `hmi-skill`。不要选在已有 `hmi-skill` 或备份目录内部。

## 首次安装和升级

下面的 PowerShell 示例假定原包名为 `hmi-skill.zip`，解压后有 `kit/hmi-skill/`。按现场位置修改路径。

```powershell
$tool = '.\kit\hmi-skill\scripts\install_skill.py'
$root = '.\project\.agents\skills'
python -I -B $tool install .\hmi-skill.zip --root $root
```

升级时改用新完整包。先确认目标和版本，再显式加 `--replace`，即使安装同一版本或较旧版本也会替换整个目录。若另有可信渠道给出的 ZIP 摘要，可加 `--sha256` 和该摘要，空值或不匹配会中止安装。包内清单用于校验内容完整性，不能证明来源。

```powershell
python -I -B $tool install .\new.zip --root $root --replace
```

检查退出码和 JSON 的 `ok`、`target`、`installed.version`、`installed.manifestSha256`、`warnings`。同名版本也应核对清单摘要。旧目录中已改或缺失的清单文件数见 `before.modified`，额外文件数见 `before.extra`。旧内容连同人工注记会完整移入 `backupPath`，不会自动合并进新版本。保留返回的 `backup` 编号，按需从备份复制注记，避免改动备份本身。

## 回退和中断恢复

示例备份位于扫描根外的 `.agents/.skills-hmi-history/<编号>/hmi-skill`，同级 `receipt.json` 记录原位置和内容摘要。使用上次返回的 32 位小写十六进制编号回退。

```powershell
python -I -B $tool rollback --root $root --backup '<替换为实际编号>'
```

回退会检查原位置和内容，移回指定备份。原编号随之失效。若当前版本仍在，工具会先把它另存为新备份，保留升级后新增的内容。重新打开客户端，检查其实际读取的入口路径及版本。文件安装成功不代表客户端或模型已完成接入。

工具仅支持清单齐全、顶层为 `hmi-skill/` 的完整发布 ZIP，最多 5000 项、解压后最多 128 MiB。链接、目录联接、无法识别的旧目录和内容变动的备份会被拒绝。工具锁只协调同一目标的安装操作。切换目录期间可能暂时看不到入口，其他程序请勿并发写入。

切换失败时工具会尝试还原旧目录。若提示 `Manual recovery needed` 或遇到断电，先停止写入并检查目标、备份和临时目录。核对 `receipt.json` 中的目标与摘要，解除占用后用已确认的旧备份编号回退，目标缺失时也可恢复。无法确认时保留现场，避免叠加解压、删除备份或反复安装。

若目标缺失但发现旧备份目录，普通安装会暂停并列出候选编号和回退命令。优先核对原备份并回退。确认要重新安装时才加 `--replace`，工具会保留这些备份并在 `warnings` 中提示编号。首次安装中断且没有旧备份时，先检查入口。目标已存在就核对实际版本，目标确实缺失才重新安装。
