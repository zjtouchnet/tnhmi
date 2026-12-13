"""Offline project skill installation. Python 3.10+. No client or system configuration."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import uuid
import zipfile

SKILL = "hmi-skill"
MANIFEST = "catalogs/package.json"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def hash_file(stream):
    value = hashlib.sha256()
    for block in iter(lambda: stream.read(1048576), b""):
        value.update(block)
    return value.hexdigest()


def regular(path):
    info = path.lstat()
    reparse = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    check(not stat.S_ISLNK(info.st_mode) and not reparse
          and (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)), f"Link or special file: {path}")


def member(name):
    parts = name.split("/")
    check(parts[0] == SKILL and len(parts) > 1, "Use the complete hmi-skill ZIP")
    for part in parts:
        check(part and not part.endswith((".", " ")) and not re.search(r'[:*?"<>|\x00-\x1f\\]', part)
              and not re.match(r'(?i)^(?:con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³])(?:\.|$)', part),
              "Invalid archive path")
    return "/".join(parts[1:])


def identity(data, entry):
    manifest = json.loads(data)
    hashes = manifest["filesSha256"]
    header = entry.decode("utf-8-sig").replace("\r\n", "\n").split("\n---\n", 1)
    check(type(manifest["skillVersion"]) is int and isinstance(hashes, dict)
          and {"SKILL.md", "assets/starter/project.tnp", "assets/starter/pages/home.tui",
               "references/project/external-file-mode.md", "scripts/hmi.py"}.issubset(hashes)
          and len(header) == 2 and header[0].startswith("---\n") and "name: hmi-skill" in header[0].splitlines(),
          "Unrecognized HMI skill identity")
    return manifest["skillVersion"], hashes


def unpack(archive, stage, expected):
    with archive.open("rb") as stream:
        zip_hash = hash_file(stream)
        if expected is not None:
            check(zip_hash == expected.lower(), "ZIP digest differs from the supplied SHA-256")
        with zipfile.ZipFile(stream) as z:
            entries = z.infolist()
            check(len(entries) <= 5000 and sum(e.file_size for e in entries) <= 128 * 1024 * 1024,
                  "Unexpected package size")
            names = {}
            for e in entries:
                rel = member(e.filename)
                check(not stat.S_ISLNK(e.external_attr >> 16) and rel.casefold() not in names,
                      "Link or duplicate archive name")
                names[rel.casefold()] = rel
            _, hashes = identity(z.read(SKILL + "/" + MANIFEST), z.read(SKILL + "/SKILL.md"))
            check(set(names.values()) == set(hashes) | {MANIFEST}, "Unexpected package contents")
            for rel in names.values():
                if rel != MANIFEST:
                    with z.open(SKILL + "/" + rel) as entry:
                        check(hash_file(entry) == hashes[rel], "Package hash mismatch: " + rel)
            stage.mkdir()
            for rel in names.values():
                content = z.read(SKILL + "/" + rel)
                target = stage / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as f:
                    f.write(content)
    return zip_hash


def inventory(folder):
    regular(folder)
    check(folder.is_dir(), "Target is not an HMI skill directory")
    for item in (folder / "SKILL.md", folder / "catalogs", folder / MANIFEST):
        regular(item)
    version, tracked = identity((folder / MANIFEST).read_bytes(), (folder / "SKILL.md").read_bytes())

    def failed(err):
        raise err

    actual = {}
    for current, directories, files in os.walk(folder, onerror=failed):
        for name in directories:
            regular(Path(current) / name)
        for name in files:
            item = Path(current) / name
            regular(item)
            with item.open("rb") as stream:
                actual[item.relative_to(folder).as_posix()] = hash_file(stream)
    return {"version": version, "manifestSha256": actual.pop(MANIFEST),
            "treeSha256": digest(json.dumps(actual, sort_keys=True).encode()),
            "modified": sum(actual.get(k) != v for k, v in tracked.items()),
            "extra": len(set(actual) - set(tracked))}


def run(args):
    check(args.root.strip(), "Pass an explicit skills root")
    root = Path(args.root).absolute()
    for path in [*root.parents, root]:
        regular(path)
    root = root.resolve(strict=True)
    check(root.is_dir() and root.name and not (root / "SKILL.md").exists(),
          "Select an existing skills root, not a skill directory")
    check(not any(p.name.casefold() == SKILL or re.fullmatch(r"\..+-hmi-history", p.name.casefold())
                  for p in (root, *root.parents)),
          "The skills root cannot be inside hmi-skill or its backup history")
    check(not any(p.parent.name.casefold() == "ai" and p.name.casefold() == "resources"
                  for p in (root, *root.parents)),
          "The Designer manages its own AI/resources directory")
    warnings = []
    sibling = {".agents": ".dsh", ".dsh": ".agents"}.get(root.parent.name.casefold())
    if sibling and root.name.casefold() == "skills":
        other = root.parent.parent / sibling / "skills" / SKILL
        if os.path.lexists(other):
            warnings.append(f"Another hmi-skill exists at {other}. DSH prefers .dsh/skills over .agents/skills. "
                            "The other directory was left unchanged.")
    live = root / SKILL
    history = root.parent / ("." + root.name + "-hmi-history")
    history.mkdir(exist_ok=True)
    regular(history)
    lockfile = history / "install.lock"
    if os.path.lexists(lockfile):
        regular(lockfile)
    with lockfile.open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        previous = inventory(live) if os.path.lexists(live) else None
        archive_hash = None
        if args.action == "install":
            check(not previous or args.replace, "Existing hmi-skill requires --replace; preserve local changes in backup")
            if previous is None:
                pending = []
                for slot in history.iterdir():
                    if re.fullmatch(r"[0-9a-f]{32}", slot.name):
                        regular(slot)
                        if slot.is_dir() and os.path.lexists(slot / SKILL):
                            pending.append(slot.name)
                if pending:
                    message = (f"Missing hmi-skill. Check prior backups in {history}: {', '.join(sorted(pending))}. "
                               f'Use rollback --root "{root}" --backup <ID> after verifying the receipt.')
                    check(args.replace, message + " To install separately and retain the backups, pass --replace.")
                    warnings.append(message + " Existing backups were retained separately.")
            incoming = history / ("stage-" + uuid.uuid4().hex)
            archive_hash = unpack(Path(args.archive), incoming, args.sha256)
            wanted = inventory(incoming)
            check(not wanted["modified"] and not wanted["extra"], "Incomplete staged package")
        else:
            check(re.fullmatch(r"[0-9a-f]{32}", args.backup), "Invalid backup identifier")
            slot = history / args.backup
            regular(slot)
            regular(slot / "receipt.json")
            record = json.loads((slot / "receipt.json").read_bytes())
            incoming = slot / SKILL
            wanted = inventory(incoming)
            check(record["target"] == str(live) and wanted == record["before"], "Backup identity mismatch")

        def move(source, target):
            regular(source)
            check(source.resolve(strict=True) == source and target.parent.resolve(strict=True) == target.parent
                  and all(p == live or p.is_relative_to(history) for p in (source, target))
                  and not os.path.lexists(target), "Unsafe or occupied destination")
            source.rename(target)

        backup = None
        if previous:
            backup = uuid.uuid4().hex
            slot = history / backup
            slot.mkdir()
            (slot / "receipt.json").write_text(json.dumps({"target": str(live), "before": previous}), encoding="utf-8")
            old = slot / SKILL
            move(live, old)
        published = False
        try:
            if previous:
                check(inventory(old) == previous, "Target changed during installation")
            move(incoming, live)
            published = True
            check(inventory(live) == wanted, "Installed tree changed")
        except BaseException:
            try:
                if published:
                    move(live, incoming)
                if previous:
                    move(old, live)
            except Exception as recovery:
                raise RuntimeError(f"Manual recovery needed. Do not overwrite. Backup {backup}, staging {incoming}") from recovery
            raise
        return {"ok": True, "target": str(live), "installed": wanted, "archiveSha256": archive_hash,
                "before": previous, "backup": backup, "backupPath": str(old) if previous else None,
                "warnings": warnings}


def parse(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    actions = ap.add_subparsers(dest="action", required=True)
    install = actions.add_parser("install")
    install.add_argument("archive")
    install.add_argument("--sha256", help="ZIP SHA-256 obtained separately from a trusted source")
    install.add_argument("--replace", action="store_true", help="Keep the entire old directory in a separate backup")
    rollback = actions.add_parser("rollback")
    rollback.add_argument("--backup", required=True)
    for command in (install, rollback):
        command.add_argument("--root", required=True, help="Existing project skills directory, e.g. PROJECT/.agents/skills")
    return ap.parse_args(argv)


if __name__ == "__main__":
    try:
        print(json.dumps(run(parse())))
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        sys.exit(1)
