"""Private, disposable per-source facts. The saved project is always authoritative."""
from collections import Counter
import json
import os
from pathlib import Path
import tempfile

import hmi_tasks as io
from project_impact import _inventory, _revision
from project_io import ordered_map, source_digest


def _bytes(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf8")


def _index_head(key, engine):
    return _bytes(dict(format="hmi-focus-1", projectKey=key, engine=engine))[:-1]+b',"files":'


def _checksum_matches(raw, data):
    checksum = data.get("checksum")
    if not isinstance(checksum, str):
        return False
    if tuple(data)==("format", "projectKey", "engine", "files", "checksum"):
        # Strict parsing above establishes the actual fields and rejects duplicate
        # keys. The known first and last fields then bound the stored files value.
        head = _index_head(data["projectKey"], data["engine"])
        tail = b',"checksum":'+_bytes(checksum)+b'}'
        if raw.startswith(head) and raw.endswith(tail):
            if io.sha(memoryview(raw)[len(head):-len(tail)]) == checksum:
                return True
    # Existing indexes may have been formatted differently. Their checksum was
    # computed from the compact encoding of the parsed files object.
    return io.sha(_bytes(data["files"])) == checksum


def _engine():
    # Extractors and the native property catalog can change between skill packages.
    folder = Path(__file__).parent
    sources = sorted(folder.glob("*.py")) + [
        io.SKILL/"catalogs/controls/runtime-binding-properties.json",
        io.SKILL/"catalogs/config/interaction_actions_v2.json",
    ]
    return io.sha("".join(io.sha(p.read_bytes()) for p in sources).encode())


def _cache(folder, root, key):
    if folder is None:
        return None, None, {}
    folder = io.regular(folder, exists=False)
    if not folder.is_dir() or folder.is_relative_to(root) or folder.is_relative_to(io.SKILL):
        raise ValueError("Use an existing private cache directory outside the project and skill")
    path = io.regular(folder/("hmi-focus-"+key+".json"), exists=False)
    if not path.exists():
        return path, None, {}
    raw = io.regular(path).read_bytes()
    data = io.strict_json(raw)
    if (not isinstance(data, dict) or data.get("format")!="hmi-focus-1"
            or data.get("projectKey")!=key or not isinstance(data.get("files"),dict)
            or not _checksum_matches(raw, data)):
        raise ValueError("Invalid private index. Choose another empty cache directory.")
    return path, io.sha(raw), data


def _save(path, original, data):
    if original is None:
        io.write_new(path, data)
        return
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".focus-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        if io.sha(io.regular(path).read_bytes())!=original:
            raise ValueError("Index changed during query. Refresh the saved project.")
        os.replace(name, path)
        name = None
    finally:
        if name is not None:
            Path(name).unlink(missing_ok=True)


def extract(path, kind, raw):
    doc = raw if kind=="lua" else io.strict_json(raw)
    return _extract_document(path, kind, doc)


def _extract_document(path, kind, doc):
    import project_facts
    import project_script_facts
    facts = dict(nodes=[], links=[], reviews=[])
    if kind!="lua":
        facts.update(project_facts.extract(path, kind, doc))
    if kind in ("lua","page"):
        script = project_script_facts.extract(path, kind, doc)
        for key in ("nodes","links","reviews"):
            facts[key].extend(script.get(key, []))
    return facts


def read(args):
    """Re-hash every source, re-extract only changed files, never cache resolved edges."""
    from hmi import project_sources, pending_file_edit
    io.regular(args.project, exists=False)
    root, entry, manifest, pages, devices, _ = project_sources(args.project)
    for key in ("pages","devices"):
        io.regular(root/manifest["paths"][key].replace("\\","/"), exists=False)
    key = entry["projectKey"]
    path, original, cache = _cache(args.cache_dir, root, key)
    engine = _engine() if path else None
    prior = cache.get("files", {}) if engine==cache.get("engine") else {}
    scope = (root, entry, pages, devices)
    inventory = _inventory(*scope, check_files=False)
    manifest_path = root/entry["path"]

    def read_source(p):
        if p == manifest_path:
            # project_sources already parsed and hashed these exact bytes.
            return p, None, entry["sha256"]
        raw = io.regular(p).read_bytes()
        return p, raw, io.sha(raw)

    hashes, files = {}, {}
    hits = 0
    for p, raw, digest in ordered_map(read_source, inventory):
        name = p.relative_to(root).as_posix()
        hashes[p] = name, digest
        if p == manifest_path:
            kind = "manifest"
        elif p.is_relative_to(pages) and p.suffix.lower() in (".lua",".tui"):
            kind = "lua" if p.suffix.lower()==".lua" else "page"
        elif p==root/"simulation.json":
            kind = "simulation"
        else:
            kind = "device" if p.parent==devices else "template"
        old = prior.get(name)
        if old and old["sha256"]==digest and old["kind"]==kind:
            hits += 1
            files[name] = old
        else:
            facts = _extract_document(name, kind, manifest) if kind=="manifest" else extract(name,kind,raw)
            files[name] = dict(kind=kind,sha256=digest,**facts)
    revision = _revision(entry, dict(hashes.values()))
    if args.revision is not None and args.revision!=revision:
        raise ValueError("Project revision changed. Refresh the saved project.")
    if (inventory!=_inventory(*scope, check_files=False)
            or any(digest!=hashes[p][1] for p, digest in ordered_map(source_digest, inventory))
            or pending_file_edit(args)):
        raise ValueError("Project changed during indexing. Refresh the saved project.")
    removed = len(prior.keys()-files.keys())
    if path and (hits!=len(files) or removed):
        payload = _bytes(files)
        tail = b',"checksum":'+_bytes(io.sha(payload))+b'}'
        _save(path,original,b"".join((_index_head(key, engine), payload, tail)))
    stats = dict(files=len(files),reused=hits,extracted=len(files)-hits,removed=removed,
                 cacheEnabled=bool(path),byKind=dict(Counter(x["kind"] for x in files.values())))
    return revision, files, stats
