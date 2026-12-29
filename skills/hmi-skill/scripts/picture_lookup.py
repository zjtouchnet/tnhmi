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

    def _canonical_native(self, request, *, split_large=False):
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
        if (split_large and len(requests) > 1 and process.returncode
                and str(payload.get("error", "")).startswith("Complete preset output exceeds 256 KiB")):
            # The native limit protects one response. Split between requests,
            # never inside a state group, and publish only after both succeed.
            middle = len(requests) // 2
            left = self._canonical_native(requests[:middle], split_large=True)
            meta = self.last_metadata
            right = self._canonical_native(requests[middle:], split_large=True)
            for field in ("elapsedMs", "blobReads", "metadataHeaderReads"):
                self.last_metadata[field] = meta.get(field, 0) + self.last_metadata.get(field, 0)
            self.last_metadata["batchCount"] = meta.get("batchCount", 1) + self.last_metadata.get("batchCount", 1)
            # A style chosen from one half isn't an agreement across the page.
            for row in left + right:
                row.pop("pageSeries", None)
                for item in row.get("items", []):
                    item.pop("pageChoice", None)
            return left + right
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
                item.setdefault("previewArguments", ["preview", item.get("matchedSource") or item["picture"],
                                                    "--output", "<absolute-output.png>"])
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

def batch_requests(requests):
    if not isinstance(requests, list) or not 1 <= len(requests) <= 30:
        raise ValueError("batch requires 1..30 request objects")
    result = []
    for index, request in enumerate(requests):
        if not isinstance(request, dict):
            raise ValueError("Each batch request must be an object")
        # Pass the native request through intact. In particular, preserve
        # stateCount, usageCategory and directory filters on every retry.
        row = dict(request)
        row.setdefault("id", str(index))
        if "group" in row:
            group = row.pop("group")
            if "groupKey" in row and row["groupKey"] != group:
                raise ValueError("Conflicting group and groupKey")
            row["groupKey"] = group
        result.append(row)
    return result


def preview_choices(lookup, rows, folder):
    folder = folder.resolve()
    if folder.is_relative_to(SKILL):
        raise ValueError("Previews must be outside the read-only skill directory")
    executable = native_helper_path()
    if not executable:
        raise ValueError("The native gallery tool is unavailable")
    folder.mkdir(parents=True, exist_ok=False)
    rendered = {}
    for index, row in enumerate(rows, 1):
        items = row.get("items", [])
        if not items:
            continue
        choice = next((item for item in items if item.get("pageChoice")), items[0])
        name = choice.get("matchedSource") or choice["shortFileName"]
        if name not in rendered:
            output = folder / f"{index:02d}.png"
            command = [str(executable), "preview", name, "--output", str(output)]
            if lookup.database:
                command.extend(["--database", str(lookup.database)])
            process = subprocess.run(command, capture_output=True, encoding="utf-8", timeout=40)
            receipt = json.loads(process.stdout)
            if (process.returncode or not receipt.get("success") or receipt.get("shortFileName") != name
                    or not output.is_file() or Path(receipt["output"]).resolve() != output):
                raise ValueError(receipt.get("error", f"Missing native preview for {name}"))
            rendered[name] = str(output)
        choice["previewImages"] = [rendered[name]]


def shortlist(row):
    if "items" not in row:
        return row
    result = {key: row[key] for key in ("id", "query", "status", "widgetTypes", "reference",
                                       "capabilityRequest", "recommendedProperties", "hasMore",
                                       "moreCandidates", "broaderQuery", "pageSeries") if key in row}
    result["items"] = []
    for item in row["items"]:
        choice = {key: item[key] for key in ("shortFileName", "title", "matchedSource", "matchedState",
                  "reviewRequired", "recommendedWidgetType", "aiFeatures", "aiSubject", "aiReviewStatus",
                  "assetHints", "requiresColorChange", "stateGroupChoices", "pageChoice") if key in item}
        if item.get("previewImages"):
            choice["previewImages"] = item["previewImages"]
        if item.get("stateGroup", {}).get("groupId"):
            choice["stateGroupId"] = item["stateGroup"]["groupId"]
        choice["stateCount"] = len(item.get("stateGroup", {}).get("states", []))
        result["items"].append(choice)
    return result


def _static_equipment(image):
    return (image.get("complete") is True and image.get("sourceLibrary") == "system"
            and image.get("reviewRequired") is False and image.get("presetReadRequired") is False
            and image.get("isMultiState") is False and image.get("fileCount") == 1
            and len(image.get("stateGroup", {}).get("states", [])) <= 1
            and image.get("recommendedWidgetType") == "picture"
            and re.fullmatch(r"[\w-][\w.-]*\.(?:svg|png|jpg)", image.get("shortFileName") or ""))


def equipment_family(filename):
    """Conservative style hints for the installed gallery, not equipment identity."""
    if filename.endswith("_tnv1.svg"):
        return "tnv1"
    if filename.endswith(".svg"):
        return "vector"
    if re.fullmatch(r"[a-z]+(?:_[a-z0-9]+){2,}[a-d]\.png", filename):
        return "catalog-png"
    return filename.rsplit(".", 1)[-1]


def coordinated_choices(groups):
    """Prefer common artwork only within the caller's eligible candidates."""
    ranks = {}
    for group in groups.values():
        seen = set()
        for pos, name in enumerate(group):
            family = equipment_family(name)
            if family not in seen:
                seen.add(family)
                count, cost = ranks.get(family, (0, 0))
                ranks[family] = count+1, cost-pos
    if not ranks:
        return groups
    best = max(ranks, key=ranks.get)
    if ranks[best][0] < 2:
        return groups
    return {key: sorted(names, key=lambda name: equipment_family(name) != best)
            for key, names in groups.items()}


def resolve_subjects(lookup, terms):
    """Opt-in static images only. A fuzzy match never authorizes substitution."""
    requests = batch_requests([dict(query=t, kind="picture", limit=5) for t in dict.fromkeys(terms)])
    try:
        rows = lookup._canonical_native(requests, split_large=True)
    except subprocess.TimeoutExpired as error:
        raise ValueError("System gallery query timed out") from error
    selected, pending = {}, []
    for request, row in zip(requests, rows, strict=True):
        term = request["query"]
        if row.get("id") != request["id"] or row.get("query") != term:
            raise ValueError("System gallery result does not match request")
        names = []
        for image in row.get("items", []):
            subjects = [v.strip() for v in re.split(r"\s+/\s+|[\r\n]+", image.get("aiSubject") or "") if v.strip()]
            if (row.get("status") == "matched" and term.casefold() in {v.casefold() for v in subjects}
                    and _static_equipment(image)):
                selected.setdefault(term, []).append(image["shortFileName"])
                continue
            if subjects and subjects[0] not in names and _static_equipment(image):
                names.append(subjects[0])
        if term not in selected:
            pending.append(term + (" → " + ", ".join(names[:2]) if names else ""))
    if pending:
        raise ValueError("No verified static image. Review subject or supply exact shortFileName: "
                         + "; ".join(pending))
    return {key: group[0] for key, group in coordinated_choices(selected).items()}


def candidates(lookup, terms, limit=2):
    """One invocation for multiple equipment names. Never assume a hit fits the process."""
    queries = list(dict.fromkeys(t.strip() for t in terms))
    if not 1 <= len(queries) <= 30 or not all(queries) or not 1 <= limit <= 5:
        raise ValueError("Supply 1..30 nonempty terms and --limit 1..5")
    requests = batch_requests([dict(query=t, kind="picture", limit=limit) for t in queries])
    rows = lookup._canonical_native(requests, split_large=True)
    result = []
    for term, row in zip(queries, rows, strict=True):
        hits = []
        for image in row.get("items", []):
            hit = {k: image[k] for k in ("shortFileName", "title", "recommendedWidgetType") if k in image}
            if image.get("isMultiState") or len(image.get("stateGroup", {}).get("states", [])) > 1:
                hit["useFullPreset"] = True
            hits.append(hit)
        entry = dict(query=term, status=row.get("status", "unknown"), items=hits)
        if row.get("broaderQuery"):
            entry["broaderQuery"] = row["broaderQuery"]
        result.append(entry)
    return dict(success=True, shortlistOnly=True, results=result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    find = commands.add_parser("candidates", help="Batch equipment keywords, compact names only. Use show for presets.")
    find.add_argument("terms", nargs="+")
    find.add_argument("--limit", type=int, default=2)
    search = commands.add_parser("search")
    search.add_argument("query")
    search.add_argument("--kind", default="any", choices=("any", "icon", "picture"))
    search.add_argument("--group")
    search.add_argument("--limit", type=int, default=3)
    batch = commands.add_parser("batch")
    batch.add_argument("--requests", required=True, help="JSON file containing a requests array, or - for stdin")
    batch.add_argument("--preview-dir", type=Path, help="Render one matching appearance per request in a NEW folder")
    show = commands.add_parser("show")
    show.add_argument("picture")
    for command in (search, batch, show):
        command.add_argument("--output", type=Path,
                             help="Save complete UTF-8 JSON to a new file outside the skill; existing files are never overwritten")
    for command in (search, batch):
        command.add_argument("--brief", action="store_true", help="List candidates only. --output still stores complete presets.")
    sys.path.insert(0, str(SKILL / "scripts"))
    from response_budget import add_budget_args, render
    for query in commands.choices.values():
        add_budget_args(query)
    args = parser.parse_args()
    if args.command == "candidates":
        print(render(candidates(Lookup(), args.terms, args.limit), args.max_bytes, args.cursor))
        return
    writes = args.output or getattr(args, "preview_dir", None)
    if writes and args.cursor is not None:
        raise ValueError("Use the saved output file for continuation, not a second export")
    lookup = Lookup()
    if args.command == "show":
        result = lookup.show(args.picture)
    elif args.command == "search":
        result = lookup.search(args.query, args.kind, args.group, args.limit)
    else:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig")) if args.requests == "-" else read(Path(args.requests))
        requests = data.get("requests") if isinstance(data, dict) else data
        results = lookup._canonical_native(batch_requests(requests), split_large=True)
        if args.preview_dir:
            preview_choices(lookup, results, args.preview_dir)
        result = {**lookup.last_metadata, "results": results}
    full_result = result
    if args.output:
        output = args.output.resolve()
        if output.is_relative_to(SKILL):
            raise ValueError("Output must be outside the read-only skill directory")
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x", encoding="utf-8") as saved:
            json.dump(result, saved, ensure_ascii=False, separators=(",", ":"))
            saved.write("\n")
    if getattr(args, "brief", False):
        rows = result["results"] if args.command == "batch" else [result]
        result = {"success": True, "shortlistOnly": True, "results": [shortlist(r) for r in rows]}
        if args.output:
            result["output"] = str(output)
    elif args.output:
        result = {"success": True, "output": str(output),
                  "instruction": "Use response_budget.py with --path to select a preset from the saved JSON."}
    if not writes:
        result.pop("elapsedMs", None)
        print(render(result, args.max_bytes, args.cursor))
        return
    encoded = render(result, 0)
    if args.max_bytes and len(encoded.encode("utf-8")) + 2 > args.max_bytes:
        # Repeating a preview command would create files again. Preserve the
        # exact selected presets and preview paths in the new private directory.
        if not args.output:
            output = args.preview_dir.resolve() / "results.json"
            with output.open("x", encoding="utf-8", newline="\n") as saved:
                saved.write(render(full_result, 0) + "\n")
        encoded = render({"success": True, "output": str(output), "summaryOnly": True,
                          "instruction": "Read selected records with response_budget.py --path."}, 0)
    print(encoded)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(json.dumps({"success": False, "error": str(error)}, ensure_ascii=False))
        sys.exit(1)
