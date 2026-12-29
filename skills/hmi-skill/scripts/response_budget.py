"""Read a JSON subtree or a UTF-8 document, with stable byte-bounded pages."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys


def _budget(text):
    value = int(text)
    if value and not 1024 <= value <= 1048576:
        raise argparse.ArgumentTypeError("Use 1024..1048576 UTF-8 bytes, or 0 for full machine output")
    return value


def add_budget_args(parser, default_bytes=8192):
    parser.add_argument("--max-bytes", type=_budget, default=default_bytes,
                        help="Response budget in UTF-8 bytes (0 for complete machine output)")
    parser.add_argument("--cursor", help="Continue the identical read-only query with nextCursor")


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _size(text):
    return len(text.encode("utf-8"))


def _parts(value, limit, path=()):
    """Keep complete subtrees together. Only oversized string leaves need offsets."""
    record = {"path": path, "value": value}
    if _size(compact(record)) <= limit:
        yield record
    elif isinstance(value, (dict, list)) and value:
        for key, item in (value.items() if isinstance(value, dict) else enumerate(value)):
            yield from _parts(item, limit, (*path, key))
    elif isinstance(value, str) and value:
        # Count JSON escaping as well as UTF-8. Never split a Unicode character.
        start = 0
        while start < len(value):
            lo, hi = start, min(len(value), start + limit)
            while lo < hi:
                mid = (lo + hi + 1) // 2
                trial = {"path": path, "offset": start, "text": value[start:mid]}
                if _size(compact(trial)) > limit:
                    hi = mid - 1
                else:
                    lo = mid
            if lo == start:
                raise ValueError("Path exceeds page budget. Narrow the query or increase --max-bytes.")
            yield {"path": path, "offset": start, "text": value[start:lo]}
            start = lo
    else:
        raise ValueError("Value exceeds page budget. Narrow the query or increase --max-bytes.")


def render(value, max_bytes=8192, cursor=None):
    """Return the original JSON if it fits. A cursor binds content and partition size."""
    raw = compact(value)
    size = _size(raw)
    if not max_bytes or size + 2 <= max_bytes:
        if cursor is not None:
            raise ValueError("Stale cursor. Restart the query without --cursor.")
        return raw
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    prefix = f"{digest}.{max_bytes}."
    start = 0
    if cursor is not None:
        if not re.fullmatch(re.escape(prefix) + r"[1-9][0-9]{0,15}", cursor):
            raise ValueError("Stale or invalid cursor. Restart the original query without --cursor.")
        start = int(cursor[len(prefix):])
    page = {"paged": True, "totalBytes": size, "sha256": digest, "start": 9999999999999999,
            "nextCursor": prefix + "9"*16, "parts": []}
    if isinstance(value, dict):
        for key in ("success", "ok", "saved"):
            if isinstance(value.get(key), bool):
                page[key] = value[key]
    # Reserve CRLF on Windows and the longest cursor even on the last page.
    remaining = limit = max_bytes - _size(compact(page)) - 2
    # Part boundaries must not depend on how many digits the current position has.
    page["start"] = start
    for i, part in enumerate(_parts(value, limit)):
        if i < start:
            continue
        cost = _size(compact(part)) + bool(page["parts"])
        if cost > remaining:
            page["nextCursor"] = prefix + str(i)
            break
        page["parts"].append(part)
        remaining -= cost
    else:
        page["nextCursor"] = None
    if not page["parts"]:
        raise ValueError("Cursor past end of result. Restart without --cursor.")
    return compact(page)


def brief_receipt(result):
    """Project only repetitive diagnostics. Never alter the durable execution receipt."""
    if not result.get("success"):
        return result
    files = result.get("files")
    fields = {"path", "before", "after", "identity", "changes", "luaSyntax", "pairedPageSha256"}
    if (result.get("kind") in ("hmi-file-apply", "hmi-file-undo")
            and isinstance(files, list) and len(files) > 8
            and all(isinstance(row, dict) and set(row) == fields and row["identity"] is None
                    and row["path"].endswith(".lua") and row["luaSyntax"] == "passed" for row in files)):
        result = dict(result, summaryOnly=True, fileCount=len(files), filesOmitted=len(files)-4,
                      files=files[:2]+files[-2:], luaSyntax="passed")
    if result.get("state") == "prepared" and isinstance(result.get("tasks"), list):
        tasks = []
        for task in result["tasks"]:
            if isinstance(task, dict) and isinstance(task.get("tempRefMap"), dict):
                task = dict(task)
                count = len(task.pop("tempRefMap"))
                task.update(tempRefCount=count, tempRefOmitted=count)
            tasks.append(task)
        return dict(result, tasks=tasks, summaryOnly=True)
    if not isinstance(result.get("changeImpact"), dict):
        return result
    impact = dict(result["changeImpact"])
    # Keep all write and review evidence, including uncertainty and safety warnings.
    for name in ("objects", "references"):
        section = impact.get(name)
        if isinstance(section, dict) and isinstance(section.get("samples"), list):
            counts = dict(section)
            counts["omitted"] = counts.get("omitted", 0) + len(counts.pop("samples"))
            impact[name] = counts
    report = dict(result, changeImpact=impact, summaryOnly=True)
    if isinstance(result.get("steps"), list):
        steps = []
        for step in result["steps"]:
            if isinstance(step, dict) and isinstance(step.get("tempRefMap"), list):
                step = dict(step)
                step.pop("tempRefMap")
                # Older receipts only have a filtered sample, not a reliable total.
                step.setdefault("tempRefCount", None)
                step["tempRefOmitted"] = step["tempRefCount"]
            steps.append(step)
        report["steps"] = steps
    return report


def summary(value):
    """Expose result state and paths, never infer a successful operation from a count."""
    if isinstance(value, list):
        return {"count": len(value)}
    if not isinstance(value, dict):
        return {"type": type(value).__name__, "bytes": _size(compact(value))}
    selected = {"success", "ok", "saved", "written", "state", "code", "status", "automaticReplay",
                "revision", "workHash", "planHash", "nextAction", "nextOffset", "total", "count"}
    return {"summaryOnly": True,
            "statusFields": {k: v for k, v in value.items() if k in selected
                             and not isinstance(v, (list, dict)) and _size(compact(v)) <= 200},
            "keys": {k: len(v) if isinstance(v, (list, dict)) else type(v).__name__
                     for k, v in value.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, help="Readable local JSON, or UTF-8 document with --text")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--path", nargs="+", help="Exact JSON keys or zero-based list indices, separated by spaces")
    modes.add_argument("--text", action="store_true")
    parser.add_argument("--summary", action="store_true", help="Only state, keys and child counts")
    add_budget_args(parser)
    args = parser.parse_args()
    if not args.file.is_file():
        raise ValueError("Expected a regular file")
    raw = args.file.read_bytes()
    if args.text:
        value = raw.decode("utf-8-sig")
    else:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from hmi_tasks import strict_json
        value = strict_json(raw)
    for key in args.path or ():
        if isinstance(value, list) and re.fullmatch(r"0|[1-9][0-9]*", key):
            value = value[int(key)]
        elif isinstance(value, dict):
            value = value[key]
        else:
            raise ValueError("Invalid subtree path")
    print(render(summary(value) if args.summary else value, args.max_bytes, args.cursor))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except (OSError, ValueError, KeyError, IndexError, RecursionError) as exc:
        print(compact({"success": False, "error": str(exc)[:140]}))
        sys.exit(1)
