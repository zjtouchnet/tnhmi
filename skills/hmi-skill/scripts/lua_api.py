"""Read-only layered Lua API lookup using only the packaged standard-library data.

Example: python scripts/lua_api.py ui:read
This is not a compiler, runtime capability probe, or execution receipt.
"""
import argparse
import json
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
CATALOG = SKILL / "catalogs/lua-api"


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


def lookup(query, max_examples=3):
    index = read_json(CATALOG / "index.json")
    namespace, name = normalize_query(query)
    namespace_record = next((item for item in index["namespaces"]
                             if item["namespace"] == namespace), None)
    if namespace_record is None:
        raise ValueError("Unknown owner; use --list-owners. Variable names like grid are not owner names.")
    entries = [item for item in read_json(CATALOG / namespace_record["file"])["entries"]
               if item["name"] == name]
    if not entries:
        raise ValueError("Method not found; matching is case-sensitive and does not invent aliases")
    api_id = (namespace + "." if namespace else "") + name
    legacy_examples = []
    # File name is obtained from a matched namespace, never from an unchecked path.
    examples_file = SKILL / "catalogs/lua/api_examples_v2_src" / ((namespace or "global") + ".json")
    example_id = api_id if namespace else "global." + name
    if examples_file.is_file():
        for item in read_json(examples_file).get("examples", []):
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
    overrides = read_json(CATALOG / "semantic-overrides.json")
    semantics = [item for item in overrides["overrides"] if api_id in item["apiIds"]]
    reviewed_examples = [example for item in semantics
                         for example in item.get("examplesByApiId", {}).get(api_id, [])]
    examples = reviewed_examples if reviewed_examples else legacy_examples
    result = {
        "success": True, "query": query, "apiId": api_id,
        "signatures": entries,
        "signatureSource": "catalogs/lua-api/" + namespace_record["file"],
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
    if all(item["origin"] == "compatibility_manual" for item in entries):
        result["recommendedForNewScripts"] = False
        result["compatibilityScope"] = "Existing projects on supported Qt runtimes; verify the target binding."
        result["reference"] = "references/logic/lua-compatibility.md"
    if not namespace and any(owner["namespace"] == name for owner in index["namespaces"]):
        result["methodSearch"] = "python scripts/lua_api.py --search " + name + ". --limit 10"
    return result


class LookupArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def signatures_for_queries(queries):
    """Exact, bounded batch discovery; do not duplicate historical examples."""
    if not 1 <= len(queries) <= 20 or len(set(queries)) != len(queries):
        raise ValueError("--queries requires 1..20 unique exact published API names")
    if any(any(character.isspace() for character in query) for query in queries):
        raise ValueError("Pass each --queries API as a separate argument, not one quoted space-separated list: --queries CLuaChartUtil.setWnd CLuaChartUtil.redraw")
    results = []
    for query in queries:
        item = lookup(query, 0)
        results.append({key: item[key] for key in ("query", "apiId", "signatures", "signatureSource")})
    return {"success": True, "results": results, "count": len(results), "executionPerformed": False,
            "limits": "Published signatures only. Use single-query lookup for reviewed semantics or examples."}


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = LookupArgumentParser(description=__doc__)
    parser.add_argument("query", nargs="?")
    parser.add_argument("--list-owners", action="store_true")
    parser.add_argument("--max-examples", type=int, default=3)
    parser.add_argument("--search", help="Find published owner/method names without inventing aliases")
    parser.add_argument("--queries", nargs="+", help="Batch 1..20 exact API names; signatures only")
    parser.add_argument("--limit", type=int, default=10)
    try:
        args = parser.parse_args()
        if sum(bool(value) for value in (args.query, args.queries, args.search, args.list_owners)) != 1:
            parser.error("Choose exactly one of query, --queries, --search or --list-owners")
        if args.queries:
            result = signatures_for_queries(args.queries)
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
    except (ValueError, OSError, KeyError) as error:
        print(json.dumps({"success": False, "error": str(error), "executionPerformed": False,
                          "usage": {"lookup": "python scripts/lua_api.py <published-api>",
                                    "search": "python scripts/lua_api.py --search <name> --limit 10",
                                    "batch": "python scripts/lua_api.py --queries CLuaChartUtil.setWnd CLuaChartUtil.setOption"},
                          "hint": "Use one documented query mode; no show subcommand. Exact published names only; search limit 1..30, batch 1..20 unique names."}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
