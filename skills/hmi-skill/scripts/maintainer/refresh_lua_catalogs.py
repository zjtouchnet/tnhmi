"""Refresh only published Lua signatures and explicitly selected owner examples."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil

SKILL = Path(__file__).resolve().parents[2]

def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def records(values):
    return Counter(json.dumps(value, ensure_ascii=False, sort_keys=True) for value in values)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--owners", nargs="*", default=[])
    args = parser.parse_args()
    repo = args.repo.resolve(strict=True)
    owners = set(args.owners)
    if any(not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) for name in owners):
        raise ValueError("Owner names must be exact published identifiers")
    catalog = SKILL / "catalogs"
    source = repo / "src/editor/lua/LuaApiCatalogData.inc"
    text = source.read_text(encoding="utf-8-sig")
    namespaces = {}
    for line in text.splitlines():
        raw = line.strip().rstrip(",")
        if not raw.startswith("{"):
            continue
        values = json.loads("[" + raw[1:-1] + "]")
        if len(values) != 7:
            raise ValueError("Published Lua record shape changed")
        namespace, name, signature, result, kind, owner, origin = values
        namespaces.setdefault(namespace, []).append({"name": name, "signature": signature,
            "returnType": result, "kindCode": kind, "owner": owner, "origin": origin})
    count = sum(len(items) for items in namespaces.values())
    expected = re.search(r"// Entries: (\d+)", text)
    if not expected or count != int(expected[1]) or not owners.issubset(namespaces):
        raise ValueError("Incomplete declaration extraction or unpublished owner")
    # Review example changes before writing: unrelated existing examples must stay identical.
    aggregates = []
    for filename, key, owner_key, count_key in (
        ("api_examples_v2.json", "examples", "apiId", "exampleCount"),
        ("owner_examples_v2.json", "owners", "owner", "ownerCount"),
    ):
        old = read(catalog / "lua" / filename)
        current = read(repo / "assets/help/lua" / filename)
        picked = lambda item: item[owner_key].split(".", 1)[0] in owners
        if records([item for item in old[key] if not picked(item)]) != records([item for item in current[key] if not picked(item)]):
            raise ValueError("Unreviewed example changes outside selected owners: " + filename)
        updated = dict(old)
        updated[key] = [item for item in old[key] if not picked(item)] + [item for item in current[key] if picked(item)]
        updated[count_key] = len(updated[key])
        updated["expectedCount"] = len(updated[key])
        aggregates.append((filename, updated))
    parsed_index = []
    for position, (namespace, entries) in enumerate(sorted(namespaces.items())):
        filename = f"namespace-{position:03d}.json"
        save(catalog / "lua-api" / filename, {"namespace": namespace, "entries": entries})
        parsed_index.append({"namespace": namespace, "file": filename, "entryCount": len(entries)})
    save(catalog / "lua-api/index.json", {"source": source.relative_to(repo).as_posix(),
        "entryCount": count, "scope": "Published signatures; runtime registration/capability restrictions still apply.",
        "namespaces": parsed_index})
    for filename, value in aggregates:
        save(catalog / "lua" / filename, value)
    for owner in sorted(owners):
        src = repo / "assets/help/lua/api_examples_v2_src" / (owner + ".json")
        dst = catalog / "lua/api_examples_v2_src" / (owner + ".json")
        data = read(src)
        if data["owner"] != owner:
            raise ValueError("Example owner mismatch")
        shutil.copyfile(src, dst)
    source_index_file = catalog / "source-contracts/index.json"
    source_index = read(source_index_file)
    source_specs = [("designer", repo, "src/editor/lua/LuaApiCatalogData.inc"),
                    ("runtime", repo.parent / "tn_ai_app", "src/runtime/runtime_http_lua.cpp"),
                    ("runtime", repo.parent / "tn_ai_app", "src/runtime/runtime_http_lua.h"),
                    ("baselib", repo.parent / "baselib_v4", "src/eutils_http.h"),
                    ("baselib", repo.parent / "baselib_v4", "src/eutils_http_client.cpp"),
                    ("runtime", repo.parent / "tn_ai_app", "src/runtime/runtime_lua_media.inc")]
    for domain, directory, relative in source_specs:
        src = directory / relative
        target = catalog / "source-contracts" / domain / (relative + ".txt")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, target)
        entry = {"repository": domain, "source": relative,
                 "file": target.relative_to(catalog / "source-contracts").as_posix(), "sha256": digest(src)}
        source_index["files"] = [item for item in source_index["files"]
                                 if (item["repository"], item["source"]) != (domain, relative)]
        source_index["files"].append(entry)
    source_index["files"].sort(key=lambda item: (item["repository"], item["source"]))
    save(source_index_file, source_index)
    save(catalog / "lua-api/export-provenance.json", {"createdUtc": datetime.now(timezone.utc).isoformat(),
        "source": "src/editor/lua/LuaApiCatalogData.inc", "sourceSha256": digest(source),
        "entryCount": count, "selectedExampleOwners": sorted(owners),
        "scope": "Exact source declarations and selected help examples; no runtime or hardware execution performed."})
    print(json.dumps({"success": True, "entryCount": count, "namespaces": len(namespaces),
                      "exampleOwners": sorted(owners), "runtimeExecuted": False}))

if __name__ == "__main__":
    main()
