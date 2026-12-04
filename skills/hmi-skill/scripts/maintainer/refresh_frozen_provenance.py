"""Plan or apply a narrowly scoped refresh of frozen HMI skill provenance.

Synchronize only an explicitly frozen source snapshot after reviewing the dry-run.
It never rebuilds catalogs and never refreshes filesSha256; run the existing
refresh_package_manifest.py after an approved --apply operation.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import stat
import sys
import tempfile


class ProvenanceError(RuntimeError):
    pass


SOURCE_HASH_PREFIXES = (
    ("assets/schemas/", "catalogs/project-schemas/"),
    ("assets/help/lua/", "catalogs/lua/"),
    ("doc/runtime_widget_schemas_actual/", "catalogs/controls/"),
    ("assets/config/", "catalogs/config/"),
)
SOURCE_CONTRACT_REPOSITORIES = ("designer", "runtime", "picture-library", "baselib")
SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
REPARSE_ATTRIBUTE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _strict_json(data: bytes, label: str):
    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ProvenanceError(f"{label}: duplicate JSON key {key!r}")
            result[key] = value
        return result

    try:
        return json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique_pairs)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ProvenanceError(f"{label}: invalid UTF-8 JSON: {error}") from error


def _json_bytes(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _relative_path(value, label: str) -> PurePosixPath:
    if (not isinstance(value, str) or not value or "\x00" in value
            or "\\" in value or ":" in value):
        raise ProvenanceError(f"{label}: expected a normalized relative POSIX path")
    posix = PurePosixPath(value)
    windows = PureWindowsPath(value)
    if (posix.is_absolute() or windows.is_absolute() or windows.drive
            or posix.as_posix() != value
            or any(part in ("", ".", "..") for part in posix.parts)):
        raise ProvenanceError(f"{label}: unsafe relative path {value!r}")
    return posix


def _is_reparse(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
        is_junction = getattr(path, "is_junction", None)
        if is_junction is not None and is_junction():
            return True
        attributes = getattr(path.lstat(), "st_file_attributes", 0)
        return bool(attributes & REPARSE_ATTRIBUTE)
    except FileNotFoundError:
        return False


def _check_reparse_chain(path: Path) -> None:
    absolute = Path(os.path.abspath(path))
    chain = list(reversed(absolute.parents)) + [absolute]
    for item in chain:
        if _is_reparse(item):
            raise ProvenanceError(f"reparse point is not allowed: {item}")


def _safe_child(root: Path, relative: str, label: str, *, must_exist: bool,
                expect_file: bool = True) -> Path:
    rel = _relative_path(relative, label)
    root = Path(root)
    if not root.exists() or not root.is_dir():
        raise ProvenanceError(f"{label}: allowed root is unavailable: {root}")
    _check_reparse_chain(root)
    root_real = root.resolve(strict=True)
    candidate = root_real.joinpath(*rel.parts)
    current = root_real
    for component in rel.parts:
        current = current / component
        if _is_reparse(current):
            raise ProvenanceError(f"{label}: reparse point is not allowed: {current}")
    try:
        resolved = candidate.resolve(strict=must_exist)
    except (OSError, RuntimeError) as error:
        raise ProvenanceError(f"{label}: cannot resolve {relative!r}: {error}") from error
    if not resolved.is_relative_to(root_real):
        raise ProvenanceError(f"{label}: path escapes allowed root: {relative!r}")
    if must_exist and expect_file and not resolved.is_file():
        raise ProvenanceError(f"{label}: expected a file: {relative!r}")
    if must_exist and not expect_file and not resolved.is_dir():
        raise ProvenanceError(f"{label}: expected a directory: {relative!r}")
    return resolved


def _source_roots(repo_root: Path) -> dict[str, Path]:
    return {
        "designer": repo_root,
        "runtime": repo_root.parent / "tn_ai_app",
        "picture-library": repo_root.parent / "draw_meta" / "fulldraw",
        "baselib": repo_root.parent / "baselib_v4",
    }


def _find_repo_root() -> Path:
    script = Path(__file__).resolve()
    for parent in (script.parent, *script.parents):
        candidate = parent / "doc" / "hmi-skill" / "catalogs" / "package.json"
        if candidate.is_file():
            return parent.resolve(strict=True)
    cwd = Path.cwd().resolve(strict=True)
    if (cwd / "doc" / "hmi-skill" / "catalogs" / "package.json").is_file():
        return cwd
    raise ProvenanceError("cannot locate the TN HMI repository root")


def _load_refresh_helpers():
    repo_root = _find_repo_root()
    helper_path = repo_root / "doc" / "hmi-skill" / "scripts" / "maintainer" / "refresh_catalogs.py"
    if not helper_path.is_file() or _is_reparse(helper_path):
        raise ProvenanceError("refresh_catalogs.py helper is missing or unsafe")
    spec = importlib.util.spec_from_file_location("tn_hmi_refresh_catalogs", helper_path)
    if spec is None or spec.loader is None:
        raise ProvenanceError("cannot load refresh_catalogs.py helper")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _check_hash(value, label: str) -> str:
    if not isinstance(value, str) or not SHA256_RE.fullmatch(value):
        raise ProvenanceError(f"{label}: expected a SHA-256 hex string")
    return value.lower()


def _source_hash_target(relative: str) -> tuple[str, str]:
    _relative_path(relative, "sourceHashes path")
    for source_prefix, target_prefix in SOURCE_HASH_PREFIXES:
        if relative.startswith(source_prefix):
            suffix = relative[len(source_prefix):]
            if not suffix:
                break
            return target_prefix + suffix, source_prefix
    raise ProvenanceError(f"unknown sourceHashes origin type: {relative}")


def _read_bytes(path: Path, label: str) -> bytes:
    try:
        return path.read_bytes()
    except OSError as error:
        raise ProvenanceError(f"{label}: cannot read {path}: {error}") from error


def _files_hashes(manifest: dict) -> dict:
    values = manifest.get("filesSha256")
    if not isinstance(values, dict):
        raise ProvenanceError("manifest filesSha256 must be an object")
    for relative, expected in values.items():
        _relative_path(relative, "filesSha256 path")
        _check_hash(expected, f"filesSha256[{relative!r}]")
    return values


def _assert_packaged_target(skill_root: Path, files_sha256: dict,
                            skill_relative: str, *, allow_new: bool = False):
    target = _safe_child(skill_root, skill_relative, "package target", must_exist=False)
    expected = files_sha256.get(skill_relative)
    if target.exists():
        actual = digest(_read_bytes(target, "package target"))
        if expected is None:
            raise ProvenanceError(f"existing package target is absent from filesSha256: {skill_relative}")
        if actual != str(expected).lower():
            raise ProvenanceError(f"package target changed since manifest: {skill_relative}")
    elif expected is not None:
        raise ProvenanceError(f"manifest target is missing: {skill_relative}")
    elif not allow_new:
        raise ProvenanceError(f"package target is missing: {skill_relative}")
    return target


def _json_semantically_equal(source: bytes, target: bytes, label: str) -> bool:
    source_value = _strict_json(source, label + " source")
    target_value = _strict_json(target, label + " package snapshot")
    return source_value == target_value


def _add_operation(operations: dict, relative: str, target: Path, data: bytes | None,
                   kind: str, before: bytes | None):
    previous = operations.get(relative)
    after_sha = None if data is None else digest(data)
    if previous is not None:
        if previous["afterSha256"] != after_sha:
            raise ProvenanceError(f"conflicting planned writes for {relative}")
        return
    operations[relative] = {
        "path": target,
        "data": data,
        "kind": kind,
        "beforeSha256": None if before is None else digest(before),
        "afterSha256": after_sha,
    }


def _stable_observation(observed: dict[Path, str | None], path: Path,
                        data: bytes | None) -> None:
    value = None if data is None else digest(data)
    prior = observed.get(path, value)
    if prior != value:
        raise ProvenanceError(f"input changed while planning: {path}")
    observed[path] = value


def _check_target_before(skill_root: Path, files_sha256: dict, relative: str,
                         target: Path, before: bytes | None, *, allow_new=False):
    expected = files_sha256.get(relative)
    if before is None:
        if expected is not None or not allow_new:
            raise ProvenanceError(f"planned target is missing or unmanifested: {relative}")
        return
    if expected is None or digest(before) != str(expected).lower():
        raise ProvenanceError(f"planned target does not match filesSha256: {relative}")


def _field_evidence_plan(repo_root: Path, skill_root: Path, helper, changed_designer,
                         field_index_doc: dict, files_sha256: dict,
                         operations: dict, observed: dict[Path, str | None]):
    relative_field_index = "catalogs/field-evidence/index.json"
    field_index_path = _safe_child(skill_root, "catalogs/field-evidence/index.json",
                                   "field-evidence index", must_exist=True)
    field_index_raw = _read_bytes(field_index_path, "field-evidence index")
    _stable_observation(observed, field_index_path, field_index_raw)
    entries = field_index_doc.get("files")
    if not isinstance(entries, list):
        raise ProvenanceError("field-evidence index files must be an array")
    by_source = {}
    by_file = {}
    for item in entries:
        if not isinstance(item, dict):
            raise ProvenanceError("field-evidence index entry must be an object")
        source = item.get("source")
        filename = item.get("file")
        _relative_path(source, "field-evidence source")
        _relative_path(filename, "field-evidence file")
        if source in by_source or filename in by_file:
            raise ProvenanceError("duplicate field-evidence source or file")
        by_source[source] = item
        by_file[filename] = item

    updated = list(entries)
    with tempfile.TemporaryDirectory(prefix="tn-hmi-frozen-provenance-") as directory:
        scratch_catalogs = Path(directory)
        for source_relative in changed_designer:
            source_path = _safe_child(repo_root, source_relative, "designer origin", must_exist=True)
            source_data = _read_bytes(source_path, "designer origin")
            _stable_observation(observed, source_path, source_data)
            result = helper.field_evidence(source_path, source_relative, scratch_catalogs)
            old_entry = by_source.get(source_relative)
            if result is None:
                if old_entry is not None:
                    filename = old_entry["file"]
                    target_relative = "catalogs/field-evidence/" + filename
                    target = _safe_child(skill_root, target_relative,
                                         "field-evidence target", must_exist=True)
                    before = _read_bytes(target, "field-evidence target")
                    _stable_observation(observed, target, before)
                    _check_target_before(skill_root, files_sha256, target_relative,
                                         target, before)
                    _add_operation(operations, target_relative, target, None,
                                   "remove-obsolete-field-evidence", before)
                    updated.remove(old_entry)
                continue

            filename = result.get("file")
            _relative_path(filename, "generated field-evidence file")
            file_owner = by_file.get(filename)
            if file_owner is not None and file_owner is not old_entry:
                raise ProvenanceError(f"field-evidence output collides with another source: {filename}")
            scratch_target = scratch_catalogs / "field-evidence" / filename
            generated = _read_bytes(scratch_target, "generated field-evidence")
            if old_entry is not None and old_entry["file"] != filename:
                old_relative = "catalogs/field-evidence/" + old_entry["file"]
                old_target = _safe_child(skill_root, old_relative,
                                         "old field-evidence target", must_exist=True)
                old_data = _read_bytes(old_target, "old field-evidence target")
                _stable_observation(observed, old_target, old_data)
                _check_target_before(skill_root, files_sha256, old_relative,
                                     old_target, old_data)
                _add_operation(operations, old_relative, old_target, None,
                               "remove-renamed-field-evidence", old_data)
            target_relative = "catalogs/field-evidence/" + filename
            target = _safe_child(skill_root, target_relative,
                                 "field-evidence target", must_exist=False)
            before = _read_bytes(target, "field-evidence target") if target.is_file() else None
            _stable_observation(observed, target, before)
            _check_target_before(skill_root, files_sha256, target_relative,
                                 target, before, allow_new=True)
            _add_operation(operations, target_relative, target, generated,
                           "refresh-designer-field-evidence", before)
            if old_entry is None:
                updated.append(result)
            else:
                updated[updated.index(old_entry)] = result

    field_index_doc["files"] = sorted(updated, key=lambda item: item["source"])
    new_index = _json_bytes(field_index_doc)
    if new_index != field_index_raw:
        _check_target_before(skill_root, files_sha256, relative_field_index,
                             field_index_path, field_index_raw)
        _add_operation(operations, relative_field_index, field_index_path, new_index,
                       "refresh-field-evidence-index", field_index_raw)


def build_plan(repo_root: Path, expected_manifest_sha256: str, *,
               source_contracts: list[str] | None = None,
               source_hash_paths: list[str] | None = None) -> dict:
    expected_manifest_sha256 = _check_hash(expected_manifest_sha256, "expected manifest SHA-256")
    repo_root = Path(repo_root).resolve(strict=True)
    _check_reparse_chain(repo_root)
    skill_root = _safe_child(repo_root, "doc/hmi-skill", "skill root",
                              must_exist=True, expect_file=False)
    package_path = _safe_child(skill_root, "catalogs/package.json",
                               "package manifest", must_exist=True)
    package_raw = _read_bytes(package_path, "package manifest")
    package_sha256 = digest(package_raw)
    if package_sha256 != expected_manifest_sha256:
        raise ProvenanceError(
            f"manifest CAS failed: expected {expected_manifest_sha256}, found {package_sha256}")
    manifest = _strict_json(package_raw, "package manifest")
    if not isinstance(manifest, dict):
        raise ProvenanceError("package manifest root must be an object")
    source_hashes = manifest.get("sourceHashes")
    if not isinstance(source_hashes, dict):
        raise ProvenanceError("manifest sourceHashes must be an object")
    files_sha256 = _files_hashes(manifest)

    source_contracts_root = _safe_child(skill_root, "catalogs/source-contracts",
                                        "source-contracts root", must_exist=True,
                                        expect_file=False)
    index_path = _safe_child(source_contracts_root, "index.json",
                             "source-contract index", must_exist=True)
    index_raw = _read_bytes(index_path, "source-contract index")
    index_sha256 = digest(index_raw)
    index_doc = _strict_json(index_raw, "source-contract index")
    if not isinstance(index_doc, dict) or not isinstance(index_doc.get("files"), list):
        raise ProvenanceError("source-contract index files must be an array")
    entries = index_doc["files"]
    roots = _source_roots(repo_root)
    checked_entries = []
    seen_identity = set()
    seen_files = set()
    selected = source_contracts is not None or source_hash_paths is not None
    selected_contracts = set() if selected else None
    selected_hashes = set(source_hash_paths or []) if selected else None
    for value in source_contracts or []:
        repository, separator, relative = value.partition(":")
        if not separator or repository not in SOURCE_CONTRACT_REPOSITORIES:
            raise ProvenanceError("selected source contract requires repository:relative/path")
        selected_contracts.add((repository, str(_relative_path(relative, "selected source contract"))))
    if selected_hashes is not None:
        for relative in selected_hashes:
            _relative_path(relative, "selected source hash")
            if relative not in source_hashes:
                raise ProvenanceError(f"selected source hash is not frozen: {relative}")

    # Validate every snapshot and its old index hash before reading any origin.
    for entry in entries:
        if not isinstance(entry, dict):
            raise ProvenanceError("source-contract entry must be an object")
        repository = entry.get("repository")
        if repository not in SOURCE_CONTRACT_REPOSITORIES:
            raise ProvenanceError(f"unknown source-contract repository: {repository!r}")
        source_relative = str(_relative_path(entry.get("source"), "source-contract origin"))
        file_relative = str(_relative_path(entry.get("file"), "source-contract snapshot"))
        index_hash = _check_hash(entry.get("sha256"), f"source-contract hash for {file_relative}")
        identity = (repository, source_relative)
        if identity in seen_identity or file_relative in seen_files:
            raise ProvenanceError(f"duplicate source-contract identity or snapshot: {file_relative}")
        seen_identity.add(identity)
        seen_files.add(file_relative)
        snapshot = _safe_child(source_contracts_root, file_relative,
                               "source-contract snapshot", must_exist=True)
        snapshot_data = _read_bytes(snapshot, "source-contract snapshot")
        if digest(snapshot_data) != index_hash:
            raise ProvenanceError(f"source-contract snapshot hash conflict: {file_relative}")
        package_relative = "catalogs/source-contracts/" + file_relative
        _check_target_before(skill_root, files_sha256, package_relative,
                             snapshot, snapshot_data)
        checked_entries.append((entry, repository, source_relative, file_relative,
                                index_hash, snapshot, snapshot_data))
    if selected_contracts is not None and not selected_contracts.issubset(seen_identity):
        raise ProvenanceError("selected source contract is not in the frozen index")

    helper = _load_refresh_helpers()
    observed: dict[Path, str | None] = {package_path: package_sha256, index_path: index_sha256}
    operations = {}
    updated_entries = []
    changed_designer = []
    contract_updates = []

    for entry, repository, source_relative, file_relative, old_hash, snapshot, snapshot_data in checked_entries:
        if selected_contracts is not None and (repository, source_relative) not in selected_contracts:
            updated_entries.append(entry)
            continue
        origin = _safe_child(roots[repository], source_relative,
                             f"{repository} source origin", must_exist=True)
        origin_data = _read_bytes(origin, "source-contract origin")
        _stable_observation(observed, origin, origin_data)
        new_hash = digest(origin_data)
        if new_hash != old_hash:
            package_relative = "catalogs/source-contracts/" + file_relative
            _add_operation(operations, package_relative, snapshot, origin_data,
                           "refresh-source-contract-snapshot", snapshot_data)
            entry = dict(entry)
            entry["sha256"] = new_hash
            contract_updates.append({"repository": repository, "source": source_relative,
                                     "snapshot": file_relative, "sha256": new_hash})
            if repository == "designer":
                changed_designer.append(source_relative)
        updated_entries.append(entry)

    normalized_entries = helper.unique_source_contracts(updated_entries)
    if len(normalized_entries) != len(updated_entries):
        raise ProvenanceError("source-contract helper collapsed duplicate entries")
    if normalized_entries != updated_entries:
        raise ProvenanceError("source-contract index normalization changed entry identity")
    index_doc["files"] = normalized_entries
    new_index_bytes = _json_bytes(index_doc)
    if new_index_bytes != index_raw:
        _check_target_before(skill_root, files_sha256, "catalogs/source-contracts/index.json",
                             index_path, index_raw)
        _add_operation(operations, "catalogs/source-contracts/index.json", index_path,
                       new_index_bytes, "refresh-source-contract-index", index_raw)

    field_index_path = _safe_child(skill_root, "catalogs/field-evidence/index.json",
                                   "field-evidence index", must_exist=True)
    field_index_raw = _read_bytes(field_index_path, "field-evidence index")
    field_index_doc = _strict_json(field_index_raw, "field-evidence index")
    if not isinstance(field_index_doc, dict):
        raise ProvenanceError("field-evidence index root must be an object")
    _stable_observation(observed, field_index_path, field_index_raw)
    if changed_designer:
        _field_evidence_plan(repo_root, skill_root, helper, changed_designer,
                             field_index_doc, files_sha256, operations, observed)

    source_hash_updates = []
    source_snapshot_copies = []
    source_hash_origin_paths = []
    for relative, old_value in source_hashes.items():
        if selected_hashes is not None and relative not in selected_hashes:
            continue
        source_path = _safe_child(repo_root, relative, "sourceHashes origin", must_exist=True)
        source_data = _read_bytes(source_path, "sourceHashes origin")
        _stable_observation(observed, source_path, source_data)
        actual_hash = digest(source_data)
        old_hash = _check_hash(old_value, f"sourceHashes[{relative!r}]")
        if actual_hash == old_hash:
            continue
        target_relative, source_prefix = _source_hash_target(relative)
        target = _safe_child(skill_root, target_relative,
                             "sourceHashes package copy", must_exist=True)
        target_data = _read_bytes(target, "sourceHashes package copy")
        _stable_observation(observed, target, target_data)
        _check_target_before(skill_root, files_sha256, target_relative,
                             target, target_data)
        if target_data == source_data:
            comparison = "byte-equal"
        elif relative == "assets/help/lua/api_examples_v2.json":
            if not _json_semantically_equal(source_data, target_data, relative):
                raise ProvenanceError(f"owner-merged API examples differ semantically: {relative}")
            comparison = "owner-merged-json-semantic-equal"
        elif relative == "assets/help/lua/api_examples_v2_src/CUILuaUtil.json":
            if not _json_semantically_equal(source_data, target_data, relative):
                raise ProvenanceError(f"CUILuaUtil package example differs semantically: {relative}")
            comparison = "owner-json-semantic-equal-raw-copy"
            package_target_relative = target_relative
            _check_target_before(skill_root, files_sha256, package_target_relative,
                                 target, target_data)
            _add_operation(operations, package_target_relative, target, source_data,
                           "copy-semantically-equal-CUILuaUtil-source", target_data)
            source_snapshot_copies.append(package_target_relative)
        elif source_path.suffix.lower() == ".json":
            if not _json_semantically_equal(source_data, target_data, relative):
                raise ProvenanceError(f"JSON package copy differs semantically: {relative}")
            comparison = "json-semantic-equal"
        else:
            raise ProvenanceError(f"package copy differs from source bytes: {relative}")
        source_hash_updates.append({"source": relative, "oldSha256": old_hash,
                                    "newSha256": actual_hash, "comparison": comparison})
        source_hash_origin_paths.append(source_path)
        source_hashes[relative] = actual_hash

    if source_hash_updates:
        manifest["sourceHashes"] = source_hashes
        new_manifest_bytes = _json_bytes(manifest)
        _add_operation(operations, "catalogs/package.json", package_path,
                       new_manifest_bytes, "refresh-sourceHashes-only", package_raw)

    return {
        "repoRoot": repo_root,
        "skillRoot": skill_root,
        "manifestPath": package_path,
        "manifestSha256": package_sha256,
        "indexSha256": index_sha256,
        "observed": observed,
        "operations": operations,
        "sourceContractUpdates": contract_updates,
        "sourceHashUpdates": source_hash_updates,
        "sourceSnapshotCopies": source_snapshot_copies,
        "fieldEvidenceSources": sorted(changed_designer),
        "selection": None if not selected else {"sourceContracts": sorted(source_contracts or []),
                                               "sourceHashes": sorted(selected_hashes)},
    }


def _verify_stable_plan(plan: dict, expected_manifest_sha256: str) -> None:
    if digest(_read_bytes(plan["manifestPath"], "package manifest")) != expected_manifest_sha256.lower():
        raise ProvenanceError("manifest changed after planning; CAS no longer holds")
    for path, expected in plan["observed"].items():
        if path == plan["manifestPath"]:
            continue
        if expected is None:
            if path.exists() or _is_reparse(path):
                raise ProvenanceError(f"new target appeared after planning: {path}")
            continue
        if _is_reparse(path) or not path.is_file():
            raise ProvenanceError(f"observed path changed type after planning: {path}")
        if digest(_read_bytes(path, "stability check")) != expected:
            raise ProvenanceError(f"input changed after planning: {path}")


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _check_reparse_chain(path.parent)
    if _is_reparse(path):
        raise ProvenanceError(f"target became a reparse point before write: {path}")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(prefix=".frozen-provenance-",
                                         dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def apply_plan(plan: dict, expected_manifest_sha256: str) -> dict:
    _verify_stable_plan(plan, expected_manifest_sha256)
    ordered = [(name, operation) for name, operation in plan["operations"].items()
               if name != "catalogs/package.json"]
    ordered.sort(key=lambda item: item[0])
    manifest_operation = plan["operations"].get("catalogs/package.json")
    for _, operation in ordered:
        if operation["data"] is None:
            operation["path"].unlink()
        else:
            _atomic_write(operation["path"], operation["data"])
    if manifest_operation is not None:
        _atomic_write(manifest_operation["path"], manifest_operation["data"])
    return {
        "applied": True,
        "writes": len(plan["operations"]),
        "filesSha256Refreshed": False,
        "selection": plan.get("selection"),
        "nextStep": "Run refresh_package_manifest.py after reviewing the completed source snapshot sync.",
    }


def _public_plan(plan: dict) -> dict:
    operations = []
    for relative, operation in sorted(plan["operations"].items()):
        operations.append({
            "path": relative,
            "action": "delete" if operation["data"] is None else "write",
            "kind": operation["kind"],
            "beforeSha256": operation["beforeSha256"],
            "afterSha256": operation["afterSha256"],
        })
    result = {
        "success": True,
        "applied": False,
        "manifestSha256": plan["manifestSha256"],
        "sourceContractUpdates": plan["sourceContractUpdates"],
        "sourceHashUpdates": plan["sourceHashUpdates"],
        "sourceSnapshotCopies": plan["sourceSnapshotCopies"],
        "fieldEvidenceSources": plan["fieldEvidenceSources"],
        "operations": operations,
        "filesSha256Refreshed": False,
        "selection": plan.get("selection"),
    }
    result["planHash"] = digest(json.dumps(result, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    return result


def sync_frozen_provenance(repo_root: Path, expected_manifest_sha256: str,
                           *, apply: bool = False, approved_plan_sha256: str | None = None,
                           source_contracts: list[str] | None = None,
                           source_hash_paths: list[str] | None = None) -> dict:
    plan = build_plan(repo_root, expected_manifest_sha256, source_contracts=source_contracts,
                      source_hash_paths=source_hash_paths)
    if apply:
        if approved_plan_sha256 != _public_plan(plan)["planHash"]:
            raise ProvenanceError("Apply requires the exact reviewed dry-run planHash via --approved-plan-sha256; no files changed")
        result = apply_plan(plan, expected_manifest_sha256)
        result.update({
            "success": True,
            "manifestSha256Before": plan["manifestSha256"],
            "sourceContractUpdates": plan["sourceContractUpdates"],
            "sourceHashUpdates": plan["sourceHashUpdates"],
            "sourceSnapshotCopies": plan["sourceSnapshotCopies"],
            "fieldEvidenceSources": plan["fieldEvidenceSources"],
        })
        return result
    return _public_plan(plan)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-manifest-sha256", required=True)
    parser.add_argument("--apply", action="store_true",
                        help="Apply the fully validated plan; default is read-only dry-run.")
    parser.add_argument("--approved-plan-sha256", help="Exact planHash from the reviewed dry-run; mandatory with --apply")
    parser.add_argument("--source-contract", action="append", help="Refresh only reviewed frozen repository:relative/path entries; repeat as needed.")
    parser.add_argument("--source-hash", action="append", help="Refresh only reviewed sourceHashes paths; repeat as needed. Unselected frozen inputs remain unchanged.")
    args = parser.parse_args(argv)
    try:
        result = sync_frozen_provenance(
            _find_repo_root(), args.expected_manifest_sha256, apply=args.apply, approved_plan_sha256=args.approved_plan_sha256,
            source_contracts=args.source_contract, source_hash_paths=args.source_hash)
    except (ProvenanceError, OSError, UnicodeError) as error:
        print(json.dumps({"success": False, "error": str(error)}, ensure_ascii=False),
              file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

