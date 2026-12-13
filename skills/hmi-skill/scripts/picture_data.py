"""On-demand, exact SVG data queries via the designer's headless native reader."""
import argparse
import json
import mmap
import os
from pathlib import Path
import re
import subprocess
import sys

SKILL = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(SKILL / "scripts"))
from picture_db import database_path

MAX_REQUESTS = 30
_MAX_BYTES = 5 * 1024 * 1024


def _designer(explicit):
    configured = explicit or os.environ.get("TN_HMI_DESIGNER_PATH")
    if not configured and SKILL.parent.name == "resources":
        configured = SKILL.parent.parent.parent / "hmi_designer.exe"
    if not configured:
        raise ValueError("Use --designer or TN_HMI_DESIGNER_PATH for native SVG data checks.")
    path = Path(configured)
    if (not path.is_absolute() or not path.is_file() or path.is_symlink()
            or not re.fullmatch(r"hmi_designer(?:-[a-z0-9_.-]+)?\.exe", path.name, re.I)):
        raise ValueError("Expected the absolute path of the installed HMI designer.")
    # Older versions open the GUI for unknown command lines. Never probe by launching.
    with path.open("rb") as file, mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as binary:
        if binary.find(b"--picture-data\0") < 0:
            raise ValueError("This designer does not support headless --picture-data.")
    return path


def _run(requests, database=None, designer=None):
    if not isinstance(requests, list) or not 1 <= len(requests) <= MAX_REQUESTS:
        raise ValueError("Expected 1..30 exact picture requests.")
    for request in requests:
        if (not isinstance(request, dict) or not isinstance(request.get("shortFileName"), str)
                or set(request) - {"shortFileName", "jsonValue"}
                or not isinstance(request.get("jsonValue", ""), str)):
            raise ValueError("Use shortFileName and an optional jsonValue string.")
    payload = json.dumps({"requests": requests}, ensure_ascii=False).encode("utf-8")
    if len(payload) > _MAX_BYTES:
        raise ValueError("Picture data request exceeds 5 MiB.")
    try:
        executable = _designer(designer)
        path = database_path(database or os.environ.get("TN_HMI_PICTURE_DATABASE")
                             or executable.parent / "ini/hmi_picture.db")
        if not path:
            raise ValueError("The gallery database is unavailable.")
        process = subprocess.run([str(executable), "--picture-data", "--database", str(path)],
                                 input=payload, capture_output=True, timeout=20,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        result = json.loads(process.stdout)
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        raise ValueError("Native picture data check unavailable: " + str(exc)) from exc
    if (not isinstance(result, dict) or process.returncode or result.get("success") is not True
            or result.get("readOnly") is not True):
        raise ValueError(str(result.get("error") if isinstance(result, dict) else "Invalid picture data response."))
    rows = result.get("results")
    if (not isinstance(rows, list) or len(rows) != len(requests)
            or any(not isinstance(row, dict) or row.get("shortFileName") != req["shortFileName"]
                   for row, req in zip(rows, requests))):
        raise ValueError("Incomplete or mismatched native picture data response.")
    return result


def query(requests, database=None, designer=None):
    return _run(requests, database, designer)["results"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--designer")
    parser.add_argument("--database")
    parser.add_argument("--requests", choices=["-"], help="Read a JSON requests array in an object from stdin.")
    parser.add_argument("command", choices=["show"], nargs="?")
    parser.add_argument("names", nargs="*")
    args = parser.parse_args()
    if bool(args.command) == bool(args.requests):
        parser.error("Use show <short file names> or --requests -.")
    try:
        if args.command:
            requests = [{"shortFileName": name} for name in args.names]
        else:
            raw = sys.stdin.buffer.read(_MAX_BYTES + 1)
            if len(raw) > _MAX_BYTES:
                raise ValueError("Picture data request exceeds 5 MiB.")
            payload = json.loads(raw)
            requests = payload.get("requests") if isinstance(payload, dict) else None
        result = _run(requests, args.database, args.designer)
    except (ValueError, RecursionError) as exc:
        result = {"success": False, "error": str(exc)}
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False) + "\n").encode("utf-8"))
    return 0 if result["success"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
