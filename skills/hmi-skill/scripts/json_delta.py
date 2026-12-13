#!/usr/bin/env python3
"""Apply guarded scalar JSON changes or exact text edits to one TN HMI page script."""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import os
import re
import stat
import sys
import tempfile
from pathlib import Path
from typing import Any


SKILL_ROOT = Path(__file__).resolve().parents[1]
NATIVE_SUFFIXES = {".tnp", ".tui", ".json"}
ABSENT_OLD_VALUE = {"$absent": True}
IDENTITY_KEYS = {
    "id", "ids", "code", "codes", "uicode", "pagecode", "projectcode",
    "projectid", "homepageid", "pageid", "deviceid", "pointid", "widgetid",
    "controlid", "eventid", "groupid", "recipeid", "variableid", "roleid", "userid",
    "permissionid", "recordid", "fieldid", "actionid", "bindingid", "timerid",
}


class DeltaError(ValueError):
    """A rejected path, stale precondition, or unsafe target."""


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise DeltaError(f"duplicate JSON object key: {key!r}")
        result[key] = value
    return result


def _reject_non_json_constant(value: str) -> None:
    raise DeltaError(f"invalid non-JSON numeric constant: {value}")


def _load_json_bytes(raw: bytes, description: str) -> tuple[Any, str, bool]:
    has_bom = raw.startswith(b"\xef\xbb\xbf")
    try:
        text = raw.decode("utf-8-sig")
        value = json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_non_json_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise DeltaError(f"{description} is not valid UTF-8 JSON: {error}") from error
    return value, text, has_bom


def _within_skill(path: Path) -> bool:
    try:
        path.relative_to(SKILL_ROOT.resolve())
        return True
    except ValueError:
        return False


def _resolve_existing_file(path: Path, description: str) -> Path:
    if path.is_symlink():
        raise DeltaError(f"{description} must not be a symbolic link")
    try:
        resolved = path.expanduser().resolve(strict=True)
    except OSError as error:
        raise DeltaError(f"{description} does not exist: {path}") from error
    if not resolved.is_file():
        raise DeltaError(f"{description} must be a regular file: {resolved}")
    if _within_skill(resolved):
        raise DeltaError(f"{description} must be outside the HMI skill directory")
    return resolved


def _is_identifier_key(key: str) -> bool:
    folded = key.casefold()
    return (
        folded in IDENTITY_KEYS
        or folded.endswith("_id")
        or folded.endswith("_ids")
        or folded.endswith(("_code", "_codes"))
        or key.endswith(("Id", "ID", "Ids", "IDs", "Code", "Codes"))
    )


def _validate_path_components(value: Any) -> tuple[str | int, ...]:
    if not isinstance(value, list) or not value:
        raise DeltaError("pathComponents must be a non-empty JSON array")
    components: list[str | int] = []
    for component in value:
        if type(component) is str:
            if _is_identifier_key(component):
                raise DeltaError(f"changing identifier-like path component is not allowed: {component!r}")
            components.append(component)
        elif type(component) is int and component >= 0:
            components.append(component)
        else:
            raise DeltaError("pathComponents must contain literal strings or non-negative integer indexes")
    return tuple(components)


def _is_scalar(value: Any) -> bool:
    if value is None or type(value) in {str, int, bool}:
        return True
    return type(value) is float and math.isfinite(value)


def _typed_equal(left: Any, right: Any) -> bool:
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return (left.keys() == right.keys()
                and all(_typed_equal(left[key], right[key]) for key in left))
    if isinstance(left, list):
        return len(left) == len(right) and all(_typed_equal(a, b) for a, b in zip(left, right))
    return left == right


def _paths_overlap(left: tuple[str | int, ...], right: tuple[str | int, ...]) -> bool:
    limit = min(len(left), len(right))
    return left[:limit] == right[:limit]


def _resolve_parent(root: Any, components: tuple[str | int, ...]) -> tuple[Any, str | int]:
    current = root
    for component in components[:-1]:
        if isinstance(current, dict):
            if type(component) is not str:
                raise DeltaError("object path components must be strings")
            if component not in current:
                raise DeltaError(f"missing parent object key: {component!r}")
            current = current[component]
        elif isinstance(current, list):
            if type(component) is not int:
                raise DeltaError("array path components must be integer indexes, not strings or booleans")
            if component >= len(current):
                raise DeltaError(f"array index out of range: {component}")
            current = current[component]
        else:
            raise DeltaError(f"path continues through a scalar at component {component!r}")
    return current, components[-1]


def _lookup(root: Any, components: tuple[str | int, ...]) -> tuple[Any, str | int, bool, Any]:
    parent, leaf = _resolve_parent(root, components)
    if isinstance(parent, dict):
        if type(leaf) is not str:
            raise DeltaError("object path components must be strings")
        return parent, leaf, leaf in parent, parent.get(leaf)
    if isinstance(parent, list):
        if type(leaf) is not int:
            raise DeltaError("array path components must be integer indexes, not strings or booleans")
        if leaf >= len(parent):
            return parent, leaf, False, None
        return parent, leaf, True, parent[leaf]
    raise DeltaError("the final path component must address an object key or array item")


def _validated_changes(document: Any, changes: Any, *, allow_page_references=False, relink=False) -> list[dict[str, Any]]:
    if not isinstance(changes, list) or not changes:
        raise DeltaError("changes must be a non-empty JSON array")
    validated: list[dict[str, Any]] = []
    seen_paths: list[tuple[str | int, ...]] = []
    allowed_keys = {"op", "pathComponents", "oldValue", "newValue"}
    for index, change in enumerate(changes):
        if not isinstance(change, dict) or set(change) != allowed_keys:
            raise DeltaError(f"change {index} must contain exactly op/pathComponents/oldValue/newValue")
        operation = change["op"]
        if type(operation) is not str or operation not in {"replace", "add"}:
            raise DeltaError(f"change {index} uses unsupported operation {operation!r}; delete is not supported")
        # Only a project round can resolve both ends of this page reference.
        if allow_page_references and operation == "replace" and change["pathComponents"] == ["homePageId"]:
            components = ("homePageId",)
        elif (relink and operation == "replace" and isinstance(change["pathComponents"], list)
              and len(change["pathComponents"]) > 1
              and change["pathComponents"][-1] in ("pointId", "point_id", "deviceId", "variableId")):
            # File rounds regenerate the entire mapping before committing. Definitions
            # and generic JSON edits never receive this exception.
            components = _validate_path_components(change["pathComponents"][:-1]) + (change["pathComponents"][-1],)
        else:
            components = _validate_path_components(change["pathComponents"])
        if any(_paths_overlap(components, prior) for prior in seen_paths):
            raise DeltaError(f"change {index} conflicts with another path in this change set")
        seen_paths.append(components)

        new_value = change["newValue"]
        order = allow_page_references and components == ("settings", "pageOrder")
        if order:
            values = (change["oldValue"], new_value) if operation == "replace" else (new_value,)
            if not all(isinstance(value, list) and all(isinstance(item, str) for item in value)
                       for value in values):
                raise DeltaError("settings.pageOrder requires arrays of relative .tui paths")
        elif not _is_scalar(new_value):
            raise DeltaError(f"change {index} newValue must be a finite JSON scalar; subtree replacement is not allowed")

        parent, leaf, exists, current = _lookup(document, components)
        if operation == "replace":
            if not order and not _is_scalar(change["oldValue"]):
                raise DeltaError(f"change {index} oldValue must be a JSON scalar")
            if not exists:
                raise DeltaError(f"change {index} replace target does not exist")
            if not _typed_equal(current, change["oldValue"]):
                raise DeltaError(f"change {index} oldValue precondition does not match the file")
            if _typed_equal(current, new_value):
                raise DeltaError(f"change {index} is a no-op")
        else:
            if not _typed_equal(change["oldValue"], ABSENT_OLD_VALUE):
                raise DeltaError(f"change {index} add requires oldValue={{\"$absent\":true}}")
            if isinstance(parent, list) or type(leaf) is not str:
                raise DeltaError(f"change {index} add is allowed only for a new object key, not an array position")
            if exists:
                raise DeltaError(f"change {index} add target already exists")

        validated.append({"op": operation, "pathComponents": components, "newValue": new_value})
    return validated


def _detect_indent(text: str) -> str | int | None:
    if "\n" not in text:
        return None
    for line in text.splitlines():
        stripped = line.lstrip(" \t")
        prefix = line[:len(line) - len(stripped)]
        if prefix and (stripped.startswith('"') or stripped.startswith("}")):
            return prefix
    return 2


def _serialize(document: Any, original_text: str, has_bom: bool) -> bytes:
    indent = _detect_indent(original_text)
    if indent is None:
        separators = (",", ":") if '": ' not in original_text else (",", ": ")
        serialized = json.dumps(document, ensure_ascii=False, allow_nan=False, separators=separators)
    else:
        serialized = json.dumps(document, ensure_ascii=False, allow_nan=False, indent=indent)
    newline = "\r\n" if "\r\n" in original_text else "\n"
    if newline != "\n":
        serialized = serialized.replace("\n", newline)
    if original_text.endswith(("\n", "\r")):
        serialized += newline
    encoded = serialized.encode("utf-8")
    return b"\xef\xbb\xbf" + encoded if has_bom else encoded


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _edit_lua(raw: bytes, changes: Any) -> bytes:
    if not isinstance(changes, list) or not changes:
        raise DeltaError("Lua changes must be a non-empty array")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise DeltaError("page script must be UTF-8") from error
    eols = set(re.findall(r"\r\n|\r|\n", text))
    if len(eols) > 1 or "\x00" in text:
        raise DeltaError("page script has mixed line endings or binary content")
    eol = next(iter(eols), "\n")
    edits = []
    for change in changes:
        if (not isinstance(change, dict) or set(change) != {"op", "oldText", "newText"}
                or change["op"] != "replaceText"
                or any(not isinstance(change[key], str) or "\x00" in change[key]
                       for key in ("oldText", "newText"))):
            raise DeltaError("Lua requires replaceText with oldText and newText strings")
        old, new = (re.sub(r"\r\n|\r|\n", eol, change[key]) for key in ("oldText", "newText"))
        start = text.find(old)
        if not old.strip() or start < 0 or text.find(old, start + 1) >= 0:
            raise DeltaError("oldText must identify exactly one nonempty fragment in the original Lua")
        edits.append((start, start + len(old), new))
    # Every anchor is relative to the same read. Never re-match generated code.
    boundary = len(text)
    for start, end, new in sorted(edits, reverse=True):
        if end > boundary:
            raise DeltaError("Lua changes overlap")
        text = text[:start] + new + text[end:]
        boundary = start
    return text.encode("utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8")


def apply_delta(target_argument: Path, expected_sha256: str, changes: Any) -> dict[str, Any]:
    if re.fullmatch(r"[0-9a-fA-F]{64}", expected_sha256) is None:
        raise DeltaError("--expected-sha256 must be exactly 64 hexadecimal characters")
    target = _resolve_existing_file(target_argument, "target document")
    lua = target.suffix.casefold() == ".lua"
    if lua:
        _resolve_existing_file(target.with_suffix(".tui"), "paired page")
    elif target.suffix.casefold() not in NATIVE_SUFFIXES:
        raise DeltaError("target must be one native .tnp, .tui, .json or paired .lua document")

    try:
        original_bytes = target.read_bytes()
    except OSError as error:
        raise DeltaError(f"cannot read target document: {error}") from error
    before_hash = hashlib.sha256(original_bytes).hexdigest()
    if before_hash.casefold() != expected_sha256.casefold():
        raise DeltaError("target SHA-256 changed since it was read; no file was written")

    if lua:
        output_bytes = _edit_lua(original_bytes, changes)
    else:
        document, original_text, has_bom = _load_json_bytes(original_bytes, "target document")
        if not isinstance(document, (dict, list)):
            raise DeltaError("target JSON root must be an object or array")
        validated = _validated_changes(document, changes)
        updated = copy.deepcopy(document)
        for change in validated:
            parent, leaf = _resolve_parent(updated, change["pathComponents"])
            parent[leaf] = change["newValue"]
        output_bytes = _serialize(updated, original_text, has_bom)
    temp_path: Path | None = None
    try:
        fd, temp_name = tempfile.mkstemp(
            prefix=f".{target.name}.json-delta-",
            suffix=".tmp",
            dir=str(target.parent),
        )
        temp_path = Path(temp_name)
        with os.fdopen(fd, "wb") as stream:
            stream.write(output_bytes)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temp_path, stat.S_IMODE(target.stat().st_mode))

        if _sha256_file(target).casefold() != expected_sha256.casefold():
            raise DeltaError("target SHA-256 changed before atomic save; no file was replaced")
        os.replace(temp_path, target)
        temp_path = None
    except OSError as error:
        raise DeltaError(f"atomic save failed: {error}") from error
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink()
            except FileNotFoundError:
                pass

    return {
        "success": True,
        "target": str(target),
        "changesApplied": len(changes),
        "sha256Before": before_hash,
        "sha256After": hashlib.sha256(output_bytes).hexdigest(),
    }


def _load_changes_file(path_argument: Path) -> list[dict[str, Any]]:
    path = _resolve_existing_file(path_argument, "changes file")
    if path.suffix.casefold() != ".json":
        raise DeltaError("changes file must have a .json extension")
    document, _, _ = _load_json_bytes(path.read_bytes(), "changes file")
    if not isinstance(document, dict) or set(document) != {"changes"}:
        raise DeltaError("changes file must contain exactly one top-level 'changes' array")
    return document["changes"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path, help="one already-read .tnp, .tui, .json or paired .lua document")
    parser.add_argument("--expected-sha256", required=True, help="SHA-256 observed when the target was read")
    parser.add_argument("--changes-file", required=True, type=Path,
                        help="external JSON file containing scalar changes or Lua replaceText edits")
    args = parser.parse_args(argv)
    try:
        target = _resolve_existing_file(args.target, "target document")
        changes_path = _resolve_existing_file(args.changes_file, "changes file")
        if target == changes_path:
            raise DeltaError("target document and changes file must be different files")
        changes = _load_changes_file(changes_path)
        result = apply_delta(target, args.expected_sha256, changes)
    except (DeltaError, OSError) as error:
        print(f"json_delta: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
