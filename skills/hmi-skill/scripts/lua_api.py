"""Read-only layered Lua API lookup using only the packaged standard-library data.

Example: python scripts/lua_api.py ui:read
This is not a compiler, runtime capability probe, or execution receipt.
"""
import argparse
from functools import cache
import json
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
CATALOG = SKILL / "catalogs/lua-api"
sys.dont_write_bytecode = True
sys.path.insert(0, str(SKILL / "scripts"))
from response_budget import add_budget_args, render


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def normalize_query(query):
    query = query.strip()
    if ":" in query:
        namespace, name = query.split(":", 1)
    elif "..call" in query:
        namespace, name = query[:-6], ".call"
    elif "." in query:
        namespace, name = query.rsplit(".", 1)
    else:
        namespace, name = "", query
    namespace = {"ui": "CUILuaUtil"}.get(namespace, namespace)
    if not name or any(part in ("..", "/", "\\") for part in (namespace, name)):
        raise ValueError("Use a published owner and method, e.g. ui:read or CLuaGridUtil.setHelp")
    return namespace, name


def owner_references(query, index):
    """Route explicit owner searches, including misses, to existing semantics."""
    candidate = query.strip().split(":", 1)[0].split(".", 1)[0]
    candidate = {"ui": "CUILuaUtil"}.get(candidate, candidate)
    owner = next((item["namespace"] for item in index["namespaces"]
                  if item["namespace"] and item["namespace"].casefold() == candidate.casefold()), None)
    if owner is None:
        return []
    overrides = read_json(CATALOG / "semantic-overrides.json")["overrides"]
    return sorted({item["reference"] for item in overrides
                   if item.get("reference") and any(api.startswith(owner + ".") for api in item["apiIds"])})


def search(query, limit=10):
    if not query.strip() or not 1 <= limit <= 30:
        raise ValueError("search requires nonempty text and limit 1..30")
    index = read_json(CATALOG / "index.json")
    matches = {}
    for owner in index["namespaces"]:
        namespace = owner["namespace"]
        for item in read_json(CATALOG / owner["file"])["entries"]:
            api_id = (namespace + "." if namespace else "") + item["name"]
            if query.casefold() in api_id.casefold():
                exact = item["name"].casefold() == query.casefold() or api_id.casefold() == query.casefold()
                call = ("ui:" if namespace == "CUILuaUtil" else namespace + "." if namespace else "") + item["name"]
                record = matches.setdefault(api_id, (not exact, api_id,
                    {"apiId": api_id, "query": call,
                     "signatureSource": "catalogs/lua-api/" + owner["file"], "signatures": []}))
                signature = {key: item[key] for key in ("signature", "returnType", "kindCode") if key in item}
                if signature not in record[2]["signatures"]:
                    record[2]["signatures"].append(signature)
    ordered = sorted(matches.values())
    references = owner_references(query, index)
    result = {"success": bool(ordered), "search": query, "count": len(ordered),
            "results": [item for _, _, item in ordered[:limit]], "truncated": len(ordered) > limit,
            "semanticReferences": references,
            "executionPerformed": False,
            "instruction": "Published matches include all declared overload signatures and return types for each returned API, not runtime approval. Do not repeat exact lookups only to obtain the same signature. Query an exact name when examples, ambiguous overloads, error/lifetime semantics or additional context are needed; declarations alone do not prove behavior."}
    if not ordered and not references and not any(char in query for char in (".", ":")):
        # Control names and property keys are not Lua owner/method names.
        # Offer a bounded alternative, without inventing an API or scanning
        # every control schema for a speculative property match.
        result["routingHint"] = (
            "This searches Lua owner/method names only. For control configuration use "
            "catalog.py controls show <known-control-type>, or authoring_context.py "
            "--tasks add-control/modify-control --controls <known-control-type> "
            "--properties <actual-property>. A missing Lua match does not reject a saved control property.")
        control_index = SKILL / "catalogs/controls/authoritative-index.json"
        entries = read_json(control_index).get("controls", []) if control_index.is_file() else []
        control = next((item["requestedType"] for item in entries
                        if item.get("requestedType", "").casefold() == query.strip().casefold()), None)
        if control is not None:
            result["alternativeLookup"] = {
                "domain": "control-configuration", "requestedType": control,
                "argv": ["python", "scripts/catalog.py", "controls", "show", control],
                "executionPerformed": False,
            }
    return result


def published_signatures(query, read):
    index = read(CATALOG / "index.json")
    namespace, name = normalize_query(query)
    namespace_record = next((item for item in index["namespaces"]
                             if item["namespace"] == namespace), None)
    if namespace_record is None:
        raise ValueError("Unknown owner; use --list-owners. Variable names like grid are not owner names.")
    entries = [item for item in read(CATALOG / namespace_record["file"])["entries"]
               if item["name"] == name]
    if not entries:
        raise ValueError("Method not found; matching is case-sensitive and does not invent aliases")
    return {"query": query, "apiId": (namespace + "." if namespace else "") + name,
            "signatures": entries, "signatureSource": "catalogs/lua-api/" + namespace_record["file"]}


def lookup(query, max_examples=3):
    return lookup_details(query, max_examples, cache(read_json))


def lookup_details(query, max_examples, read):
    published = published_signatures(query, read)
    api_id = published["apiId"]
    namespace, name = normalize_query(query)
    overrides = read(CATALOG / "semantic-overrides.json")
    semantics = [item for item in overrides["overrides"] if api_id in item["apiIds"]]
    reviewed_examples = [example for item in semantics
                         for example in item.get("examplesByApiId", {}).get(api_id, [])]
    legacy_examples = []
    # File name is obtained from a matched namespace, never from an unchecked path.
    examples_file = SKILL / "catalogs/lua/api_examples_v2_src" / ((namespace or "global") + ".json")
    example_id = api_id if namespace else "global." + name
    if not reviewed_examples and examples_file.is_file():
        for item in read(examples_file).get("examples", []):
            if item.get("apiId") != example_id:
                continue
            legacy_examples.append({
                "signature": item.get("signature"),
                "description": item.get("description"),
                "code": item.get("code"),
                "commonErrors": item.get("commonErrors", []),
                "expectedResult": item.get("expectedResult"),
                "requiredContext": item.get("requiredContext"),
                "risk": item.get("risk"),
                "originalCatalogVerificationClaim": item.get("verificationLevel"),
                "originalCatalogReviewedFlag": item.get("reviewed"),
                "provenanceWarning": "Historical catalog claim, not a test executed by this lookup. Generic prose may omit semantics."
            })
    examples = reviewed_examples if reviewed_examples else legacy_examples
    result = {
        "success": True, **published,
        "semanticReviewAvailable": bool(semantics),
        "sourceReviewedSemantics": semantics,
        "semanticReviewDate": max(item.get("reviewDate", overrides["reviewDate"]) for item in semantics) if semantics else None,
        "examples": examples[:max_examples],
        "exampleCount": len(examples),
        "examplesTruncated": len(examples) > max_examples,
        "exampleSource": "source-reviewed-override" if reviewed_examples else "historical-catalog",
        "executionPerformed": False,
        "limits": "No invented parameter explanations. Unreviewed methods expose published signatures and historical examples only; confirm overload, errors, lifetime and runtime support before use."
    }
    if all(item["origin"] == "compatibility_manual" for item in published["signatures"]):
        result["recommendedForNewScripts"] = False
        result["compatibilityScope"] = "Existing projects on supported Qt runtimes; verify the target binding."
        result["reference"] = "references/logic/lua-compatibility.md"
    if not namespace and any(owner["namespace"] == name for owner in read(CATALOG / "index.json")["namespaces"]):
        result["methodSearch"] = "python scripts/lua_api.py --search " + name + ". --limit 10"
    return result


class LookupArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def signatures_for_queries(queries):
    """Exact, bounded batch discovery; do not duplicate historical examples."""
    if (not isinstance(queries, list) or not 1 <= len(queries) <= 20
            or any(not isinstance(query, str) or not query for query in queries)
            or len(set(queries)) != len(queries)):
        raise ValueError("--queries requires 1..20 unique exact published API names")
    if any(any(character.isspace() for character in query) for query in queries):
        raise ValueError("Pass each --queries API as a separate argument, not one quoted space-separated list: --queries CLuaChartUtil.setWnd CLuaChartUtil.redraw")
    read = cache(read_json)
    results = [published_signatures(query, read) for query in queries]
    return {"success": True, "results": results, "count": len(results), "executionPerformed": False,
            "limits": "Published signatures only. Use single-query lookup for reviewed semantics or examples."}


def context_queries(queries, *, full):
    """Share package reads and preserve individual results for authoring context."""
    read = cache(read_json)
    results = {}
    for query in queries:
        try:
            data = (lookup_details(query, 1, read) if full else
                    {"success": True, **published_signatures(query, read), "executionPerformed": False})
        except ValueError as error:
            data = {"success": False, "query": query, "error": str(error), "executionPerformed": False}
        results["lua:" + query] = {"exitCode": 0 if data["success"] else 1, "data": data}
    return results


def stdout_lookup(result):
    """Emit selected examples once while retaining all reviewed semantics."""
    if not isinstance(result, dict) or "sourceReviewedSemantics" not in result:
        return result
    return {**result, "sourceReviewedSemantics": [
        {key: value for key, value in item.items() if key != "examplesByApiId"}
        for item in result["sourceReviewedSemantics"]
    ]}


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = LookupArgumentParser(description=__doc__)
    parser.add_argument("query", nargs="?")
    parser.add_argument("--list-owners", action="store_true")
    parser.add_argument("--max-examples", type=int, default=1, help="Examples for one exact query (default: 1)")
    parser.add_argument("--search", help="Find published owner/method names without inventing aliases")
    parser.add_argument("--queries", nargs="+", help="Batch 1..20 exact API names; signatures only")
    parser.add_argument("--queries-file", help="UTF-8 JSON array of 1..20 exact API names, or - for stdin")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--output", type=Path, help="Save the complete query result to a new UTF-8 JSON file")
    add_budget_args(parser)
    try:
        args = parser.parse_args()
        if sum(bool(value) for value in (args.query, args.queries, args.queries_file, args.search, args.list_owners)) != 1:
            parser.error("Choose exactly one of query, --queries, --queries-file, --search or --list-owners")
        if args.output and args.cursor is not None:
            parser.error("Use --cursor for read-only stdout continuation without --output")
        if args.queries:
            result = signatures_for_queries(args.queries)
        elif args.queries_file:
            queries = (json.loads(sys.stdin.buffer.read().decode("utf-8-sig")) if args.queries_file == "-"
                       else read_json(Path(args.queries_file)))
            result = signatures_for_queries(queries)
        elif args.search:
            result = search(args.search, args.limit)
        elif args.list_owners:
            result = read_json(CATALOG / "index.json")["namespaces"]
        else:
            if not args.query:
                parser.error("query is required unless --list-owners is used")
            if not 0 <= args.max_examples <= 100:
                parser.error("--max-examples must be between 0 and 100")
            result = lookup(args.query, args.max_examples)
        if args.output:
            output = args.output.resolve()
            if output.is_relative_to(SKILL):
                raise ValueError("Output must be outside the read-only skill directory")
            with output.open("x", encoding="utf-8", newline="\n") as stream:
                json.dump(result, stream, ensure_ascii=False, separators=(",", ":"))
                stream.write("\n")
            print(render({"success": not isinstance(result, dict) or result["success"],
                          "output": str(output), "executionPerformed": False}, 0))
        else:
            print(render(stdout_lookup(result) if args.max_bytes else result, args.max_bytes, args.cursor))
    except (ValueError, OSError, KeyError) as error:
        print(json.dumps({"success": False, "error": str(error), "executionPerformed": False,
                          "usage": {"lookup": "python scripts/lua_api.py <published-api>",
                                    "search": "python scripts/lua_api.py --search <name> --limit 10",
                                    "batch": "python scripts/lua_api.py --queries CLuaChartUtil.setWnd CLuaChartUtil.setOption"},
                          "hint": "Use one documented query mode; no show subcommand. Exact published names only; search limit 1..30, batch 1..20 unique names."}, ensure_ascii=False))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
