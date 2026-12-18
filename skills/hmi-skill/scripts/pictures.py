"""Legacy command name forwarding to the live native system-gallery query."""
import argparse
import json
import subprocess
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from picture_lookup import Lookup


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    search = commands.add_parser("search")
    search.add_argument("query")
    search.add_argument("--category")
    search.add_argument("--group", dest="group_id")
    search.add_argument("--limit", type=int, default=3)
    show = commands.add_parser("show")
    show.add_argument("picture")
    from response_budget import add_budget_args, render
    for query in commands.choices.values():
        add_budget_args(query)
    args = parser.parse_args()
    lookup = Lookup()
    if args.command == "show":
        result = lookup.show(args.picture)
    else:
        if not 1 <= args.limit <= 5:
            raise ValueError("Native picture search limit must be 1..5")
        request = {"query": args.query, "limit": args.limit}
        if args.category:
            request["categoryKey"] = args.category
        if args.group_id:
            request["groupKey"] = args.group_id
        result = lookup._canonical_native(request)
    print(render(result, args.max_bytes, args.cursor))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print(json.dumps({"success": False, "error": str(error)}, ensure_ascii=False))
        sys.exit(1)
