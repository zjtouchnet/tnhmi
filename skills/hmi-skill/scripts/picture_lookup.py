"""Compatibility CLI forwarding complete presets from the live native gallery."""
import argparse
import json
from pathlib import Path
import re
import sys
import os
import subprocess

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
SKILL = Path(__file__).resolve().parents[1]
MATERIAL_GROUP = "icon_library.material"

def is_material_group(group):
    return group == MATERIAL_GROUP or group.startswith(MATERIAL_GROUP + ".")


def native_helper_path():
    candidates = []
    explicit = os.environ.get("TN_HMI_PICTURE_QUERY_PATH")
    if explicit:
        candidates.append(Path(explicit))
    designer = os.environ.get("TN_HMI_DESIGNER_PATH")
    if designer:
        candidates.append(Path(designer).parent / "AI/resources/tools/hmi_picture_query.exe")
    if SKILL.parent.name == "resources":
        candidates.append(SKILL.parent / "tools/hmi_picture_query.exe")
    return next((path.resolve() for path in candidates if path.is_file() and not path.is_symlink()), None)


def native_database_path():
    configured = os.environ.get("TN_HMI_PICTURE_DATABASE")
    if configured:
        return Path(configured)
    designer = os.environ.get("TN_HMI_DESIGNER_PATH")
    return Path(designer).parent / "ini/hmi_picture.db" if designer else None


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


class Lookup:
    """No image names, search fields or state groups are stored in this skill."""
    def __init__(self, database=None):
        self.database = Path(database) if database is not None else native_database_path()
        self.policy = {"maxBatchRequests": 30}
        self.last_metadata = {}

    def _canonical_native(self, request):
        executable = native_helper_path()
        if executable is None:
            raise ValueError("Live hmi_picture_query is unavailable; configure the installed tool. No skill snapshot fallback exists.")
        command = [str(executable), "batch", "--requests", "-"]
        database = self.database
        if database:
            command += ["--database", str(database)]
        requests = request if isinstance(request, list) else [request]
        process = subprocess.run(command, input=json.dumps({"requests": requests}, ensure_ascii=False),
                                 capture_output=True, encoding="utf-8", timeout=10)
        payload = json.loads(process.stdout)
        if process.returncode or not payload.get("success") or not payload.get("readOnly") or payload.get("imagePayloadReads") != 0:
            raise ValueError(payload.get("error", "Native system-picture query failed; no snapshot fallback was used"))
        self.last_metadata = {key: value for key, value in payload.items() if key != "results"}
        rows = payload.get("results", [])
        if len(rows) != len(requests):
            raise ValueError("Incomplete native picture response")
        for result in rows:
            for item in result.get("items", []):
                item.setdefault("title", item.get("aiSearchName") or item.get("pictureDisplayName") or item["picture"])
                item.setdefault("kind", "icon" if item.get("category") == "icon_library" else "picture")
                item.setdefault("previewImages", [])
                item.setdefault("contactSheet", None)
                item.setdefault("previewAccess", "hmi_picture_query")
                item.setdefault("previewArguments", ["preview", item["picture"], "--output", "<absolute-output.png>"])
                item.setdefault("selectionScope", "shared-native-cpp")
            result.update(searchSource="bs_file.ai-fields-v1", aiFieldsVersion=1)
        return rows if isinstance(request, list) else rows[0]


    def show_many(self, pictures):
        results = self._canonical_native([{"shortFileName": picture} for picture in pictures])
        items = []
        for picture, result in zip(pictures, results, strict=True):
            matches = result.get("items", [])
            if len(matches) != 1:
                raise ValueError("Unknown or excluded original system-picture basename: " + picture)
            items.append(matches[0])
        return items

    def show(self, picture):
        return self.show_many([picture])[0]

    def search(self, query, kind="any", group=None, limit=3):
        if kind not in ("any", "icon", "picture") or not isinstance(query, str) or not query.strip() or type(limit) is not int or not 1 <= limit <= 5:
            raise ValueError("Provide a query, kind any/icon/picture and limit 1..5")
        request = {"kind": kind, "limit": limit}
        request["shortFileName" if re.search(r"\.(svg|png|jpe?g|bmp|gif|webp)$", query, re.I) else "query"] = query
        if group:
            request["groupKey"] = group
        return self._canonical_native(request)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    search = commands.add_parser("search")
    search.add_argument("query")
    search.add_argument("--kind", default="any", choices=("any", "icon", "picture"))
    search.add_argument("--group")
    search.add_argument("--limit", type=int, default=3)
    batch = commands.add_parser("batch")
    batch.add_argument("--requests", required=True, help="JSON file containing a requests array, or - for stdin")
    show = commands.add_parser("show")
    show.add_argument("picture")
    for command in (search, batch, show):
        command.add_argument("--output", type=Path,
                             help="Save complete UTF-8 JSON to a new file outside the skill; existing files are never overwritten")
    args = parser.parse_args()
    lookup = Lookup()
    if args.command == "show":
        result = lookup.show(args.picture)
    elif args.command == "search":
        result = lookup.search(args.query, args.kind, args.group, args.limit)
    else:
        data = json.loads(sys.stdin.read()) if args.requests == "-" else read(Path(args.requests))
        requests = data.get("requests") if isinstance(data, dict) else data
        if not isinstance(requests, list) or not 1 <= len(requests) <= lookup.policy["maxBatchRequests"]:
            raise ValueError("batch requires 1..30 request objects")
        native_requests = []
        for number, request in enumerate(requests):
            if not isinstance(request, dict):
                raise ValueError("Each batch request must be an object")
            row = {"id": request.get("id", str(number)), "query": request.get("query"),
                   "kind": request.get("kind", "any"), "limit": request.get("limit", 1)}
            if request.get("group"):
                row["groupKey"] = request["group"]
            if request.get("shortFileName"):
                row = {"id": row["id"], "shortFileName": request["shortFileName"]}
            native_requests.append(row)
        native = lookup._canonical_native(native_requests)
        results = native
        result = {**lookup.last_metadata, "results": results}
    if args.output:
        output = args.output.resolve()
        if output.is_relative_to(SKILL):
            raise ValueError("Output must be outside the read-only skill directory")
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x", encoding="utf-8") as saved:
            json.dump(result, saved, ensure_ascii=False, separators=(",", ":"))
            saved.write("\n")
        print(json.dumps({"success": True, "output": str(output),
                          "instruction": "Read this file once. It contains the complete result, original basenames and typed presets."}, ensure_ascii=False))
    else:
        print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(json.dumps({"success": False, "error": str(error)}, ensure_ascii=False))
        sys.exit(1)
