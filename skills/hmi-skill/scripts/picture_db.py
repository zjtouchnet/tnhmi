"""Read-only compatibility entry; all gallery queries use the native live engine."""
import argparse
import json
import os
from pathlib import Path
import stat
import sys
import subprocess
import sqlite3
from contextlib import closing

SKILL = Path(__file__).resolve().parents[1]

def database_path(explicit=None):
    if explicit:
        candidates = [Path(explicit)]
    elif os.environ.get("TN_HMI_PICTURE_DATABASE"):
        candidates = [Path(os.environ["TN_HMI_PICTURE_DATABASE"])]
    elif os.environ.get("TN_HMI_DESIGNER_PATH"):
        candidates = [Path(os.environ["TN_HMI_DESIGNER_PATH"]).parent / "ini/hmi_picture.db"]
    else:
        candidates = [SKILL.parent.parent / "ini/hmi_picture.db",
                      SKILL.parent.parent.parent / "ini/hmi_picture.db"] if SKILL.parent.name == "resources" else []
    for path in candidates:
        if not path.is_file():
            continue
        for ancestor in (path, *path.parents):
            # Check both properties on the same non-following metadata read.
            info = ancestor.lstat()
            if stat.S_ISLNK(info.st_mode) or (getattr(info, "st_file_attributes", 0)
                                             & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)):
                raise ValueError("Picture database path contains a reparse point")
        return path.resolve()
    return None



def subject_choices(request):
    """Bounded subject vocabulary only. Never infer a file, binding or equipment type."""
    import re
    if len(request) > 8192:
        return {}
    # Look for ambiguous equipment families (multiple more specific names).
    # Read the small covering index only, never fall back to scanning image blobs.
    choices = {}
    text = request.casefold()
    try:
        path = database_path()
        if not path:
            return {}
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            rows = db.execute("SELECT DISTINCT ai_subject FROM bs_file INDEXED BY "
                              "idx_bs_file_ai_subject_color WHERE length(ai_subject) BETWEEN 4 AND 160 LIMIT 12000")
            for (label,) in rows:
                if not isinstance(label, str):
                    continue
                for name in label.split(" / "):
                    if not re.fullmatch(r"[\w -]{4,48}", name) or name.casefold() in text:
                        continue
                    if '\u4e00' <= name[-1] <= '\u9fff':
                        keys = (name[-n:] for n in range(min(12, len(name)-1), 2, -1))
                    else:
                        words = name.split()
                        keys = (" ".join(words[i:]) for i in range(1, len(words)-1))
                    key = next((k for k in keys if k.casefold() in text), None)
                    if key:
                        choices.setdefault(key, set()).add(name)
    except (OSError, sqlite3.Error, ValueError):
        return {}
    hints = {}
    for key, names in choices.items():
        if 2 <= len(names) <= 4 and len(key) <= 32:
            hints[key] = sorted(names)
            if len(hints) == 3:
                break
    return hints


def query(path, requests):
    from picture_lookup import Lookup
    lookup = Lookup(database=path)
    results = lookup._canonical_native(requests)
    return {**lookup.last_metadata, "results": results}


def registered_names(references, path=None, *, exact_names=None):
    """Validate only referenced system basenames, including legacy resources.

    This is existence checking, not AI purpose-search: a Material image already
    used by a project must not become 'missing' because AI excludes it.
    """
    path = path or database_path()
    if path is None:
        return None
    names = sorted({name for name in references if isinstance(name, str) and name
                    and not name.startswith("@") and not any(c in name for c in "/\\:")})
    requested = {name.casefold() for name in names}
    def matched_names(rows):
        matched = set()
        for (value,) in rows:
            if isinstance(value, bytes):
                for encoding in ("utf-8", "gbk"):
                    try:
                        stored = value.decode(encoding)
                    except UnicodeDecodeError:
                        continue
                    if stored.casefold() in requested:
                        matched.add(stored.casefold())
                        if exact_names is not None:
                            exact_names.add(stored)
            elif value.casefold() in requested:
                matched.add(value.casefold())
                if exact_names is not None:
                    exact_names.add(value)
        return matched
    found = set()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
        db.execute("PRAGMA query_only=ON")
        db.text_factory = bytes
        for offset in range(0, len(names), 100):
            batch = names[offset:offset + 100]
            binary = []
            for name in batch:
                binary.append(name.encode("utf-8"))
                try:
                    binary.append(name.encode("gbk"))
                except UnicodeEncodeError:
                    pass
            text_marks = ",".join("?" for _ in batch)
            blob_marks = ",".join("?" for _ in binary)
            rows = list(db.execute("SELECT file_name FROM bs_file WHERE file_name COLLATE NOCASE IN ("
                                   + text_marks + ") OR file_name IN (" + blob_marks + ")", batch + binary))
            found.update(matched_names(rows))
            missing = [name for name in batch if name.casefold() not in found]
            if missing:
                # Do not count SQL rows: equivalent TEXT/BLOB names can both
                # exist in a legacy DB. Only matched request identities count.
                binary = []
                for name in missing:
                    binary.append(name.encode("utf-8"))
                    try:
                        binary.append(name.encode("gbk"))
                    except UnicodeEncodeError:
                        pass
                rows = db.execute("SELECT file_name FROM bs_file WHERE "
                    "CAST(file_name AS TEXT) COLLATE NOCASE IN ("
                    + ",".join("CAST(? AS TEXT)" for _ in binary) + ")", binary)
                # A CP936 name may also decode as UTF-8. Only accept the
                # reference requested by the caller; never invent a name.
                found.update(matched_names(rows))
    return found


def _stored_image(path, name):
    """Compare content only for actual system/user collisions, never for searches."""
    names = [name.encode("utf-8")]
    try:
        names.append(name.encode("gbk"))
    except UnicodeEncodeError:
        pass
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
        db.text_factory = bytes
        marks = ",".join("CAST(? AS TEXT)" for _ in names)
        return db.execute("SELECT file_ext, file_cont FROM bs_file WHERE "
                          "CAST(file_name AS TEXT) COLLATE NOCASE IN (" + marks + ") LIMIT 1", names).fetchone()


def resolve_references(root, references):
    """Match the designer's project-first picture lookup. '@' does not select a library."""
    names = {s.strip().lstrip("@").strip() for s in references}
    names = {s for s in names if s and not any(c in s for c in "/\\:")}
    if not names:
        return {}
    project = database_path(root / "resources/hmi_picture_custom.db")
    # Lookup is case-insensitive but the build packs the exact stored bytes.
    project_names = set()
    local = registered_names(names, project, exact_names=project_names) if project else set()
    result = {name: ("project", project) for name in names & project_names}
    for name in names - project_names:
        if name.casefold() in local:
            result[name] = ("caseMismatch", None)
    names = {s for s in names if s.casefold() not in local}
    if not names:
        return result
    system = database_path()
    if not system:
        result.update((s, ("unverified", None)) for s in names)
        return result
    user = database_path(os.environ.get("TN_HMI_USER_PICTURE_DATABASE")
                         or system.with_name("hmi_picture_user.db"))
    stock_names, user_names = set(), set()
    stock = registered_names(names, system, exact_names=stock_names)
    personal = registered_names(names, user, exact_names=user_names) if user else set()
    for name in sorted(names):
        key = name.casefold()
        if key in stock and key in personal and _stored_image(system, name) != _stored_image(user, name):
            result[name] = ("conflict", None)
        elif (key in stock or key in personal) and name not in (user_names if key in personal else stock_names):
            result[name] = ("caseMismatch", None)
        elif name in stock_names:
            result[name] = ("system", system)
        elif key in personal:
            result[name] = ("userOnly", user)
        else:
            result[name] = ("missing", None)
    return result

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("search", "show", "batch"))
    parser.add_argument("value", nargs="?")
    parser.add_argument("--database", type=Path)
    parser.add_argument("--requests", help="batch JSON file or - for UTF-8 stdin")
    parser.add_argument("--limit", type=int, default=3)
    args = parser.parse_args()
    path = database_path(args.database)
    if path is None:
        raise ValueError("No hmi_picture database; supply --database or TN_HMI_PICTURE_DATABASE")
    if args.mode == "batch":
        if not args.requests or args.value:
            raise ValueError("batch requires --requests, not a search value")
        payload = json.loads(sys.stdin.read() if args.requests == "-" else Path(args.requests).read_text(encoding="utf-8-sig"))
        requests = payload.get("requests") if isinstance(payload, dict) else payload
    else:
        requests = [{"query" if args.mode == "search" else "shortFileName": args.value, "limit": args.limit}]
    result = query(path, requests)
    encoded = json.dumps(result, ensure_ascii=False)
    if len(encoded.encode("utf-8")) > 40000:
        raise ValueError("Metadata output exceeds 40 KiB; reduce limits or query a smaller batch")
    print(encoded)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(json.dumps({"success": False, "error": str(error)}, ensure_ascii=False))
        sys.exit(1)
