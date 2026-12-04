#!/usr/bin/env python3
"""Merge UTF-8 translation JSON into one native page's lang_tr field.

The helper performs the UTF-8 JSON/Base64 conversion itself. It never asks the
caller to construct or copy a Base64 payload.
"""

from __future__ import annotations

import argparse
import base64
import copy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import uuid
import zipfile
from typing import Any

import json_delta


SKILL_ROOT = Path(__file__).resolve().parents[1]
LANGUAGE_ALIASES = {"zh-cn": "cn", "cn": "cn", "en-us": "en", "en": "en"}


class TranslationError(ValueError):
    """A stale hash, invalid translation table, or conflicting input."""


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def normalize_language_id(value: str) -> str:
    if not isinstance(value, str):
        raise TranslationError("language IDs must be strings")
    normalized = value.strip().lower().replace("_", "-")
    if not normalized:
        raise TranslationError("language IDs must not be empty")
    return LANGUAGE_ALIASES.get(normalized, normalized)


def _load_json(raw: bytes, description: str) -> tuple[Any, str, bool]:
    try:
        return json_delta._load_json_bytes(raw, description)
    except json_delta.DeltaError as error:
        raise TranslationError(str(error)) from error


def _load_input(path: Path) -> list[dict[str, Any]]:
    try:
        raw = path.read_bytes()
    except OSError as error:
        raise TranslationError(f"cannot read translation input: {error}") from error
    document, _, _ = _load_json(raw, "translation input")
    if not isinstance(document, dict) or set(document) - {"version", "items"}:
        raise TranslationError("translation input must contain only optional version and items")
    if "version" in document and (
        type(document["version"]) is not int or document["version"] != 1
    ):
        raise TranslationError("translation input version, when present, must be integer 1")
    items = document.get("items")
    if not isinstance(items, list):
        raise TranslationError("translation input items must be an array")

    result: list[dict[str, Any]] = []
    seen_sources: set[str] = set()
    for index, item in enumerate(items):
        if not isinstance(item, dict) or set(item) - {"source", "desc", "translations"}:
            raise TranslationError(
                f"translation input items[{index}] may contain only source, optional desc, and translations"
            )
        source = item.get("source")
        if not isinstance(source, str) or not source.strip():
            raise TranslationError(f"translation input items[{index}].source must be non-empty text")
        if source in seen_sources:
            raise TranslationError(f"duplicate input source is ambiguous: {source!r}")
        seen_sources.add(source)
        if "desc" in item and not isinstance(item["desc"], str):
            raise TranslationError(f"translation input items[{index}].desc must be a string")

        translations = item.get("translations")
        if not isinstance(translations, dict) or not translations:
            raise TranslationError(
                f"translation input items[{index}].translations must be a non-empty object"
            )
        normalized_translations: dict[str, str] = {}
        for language, translated in translations.items():
            canonical = normalize_language_id(language)
            if canonical in normalized_translations:
                raise TranslationError(
                    f"conflicting input language IDs normalize to {canonical!r} for source {source!r}"
                )
            if not isinstance(translated, str) or not translated.strip():
                raise TranslationError(
                    f"translation for source {source!r}, language {language!r} must be non-empty text"
                )
            normalized_translations[canonical] = translated
        result.append({
            "source": source,
            **({"desc": item["desc"]} if "desc" in item else {}),
            "translations": normalized_translations,
        })
    if not result:
        raise TranslationError("translation input must contain at least one item")
    return result


def _validate_existing_table(table: Any) -> dict[str, Any]:
    if not isinstance(table, dict):
        raise TranslationError("decoded lang_tr JSON root must be an object")
    if "version" in table and (
        type(table["version"]) is not int or table["version"] < 1
    ):
        raise TranslationError("decoded lang_tr version must be a positive integer")
    items = table.get("items", [])
    if not isinstance(items, list):
        raise TranslationError("decoded lang_tr items must be an array")

    seen_sources: set[str] = set()
    for index, item in enumerate(items):
        if not isinstance(item, dict) or not isinstance(item.get("source"), str):
            raise TranslationError(f"decoded lang_tr items[{index}] must have string source")
        source = item["source"]
        if source in seen_sources:
            raise TranslationError(f"decoded lang_tr has duplicate source {source!r}")
        seen_sources.add(source)
        if "desc" in item and not isinstance(item["desc"], str):
            raise TranslationError(f"decoded lang_tr items[{index}].desc must be a string")
        translations = item.get("translations", {})
        if not isinstance(translations, dict):
            raise TranslationError(f"decoded lang_tr items[{index}].translations must be an object")
        normalized_ids: set[str] = set()
        for language, translated in translations.items():
            canonical = normalize_language_id(language)
            if canonical in normalized_ids:
                raise TranslationError(
                    f"decoded lang_tr items[{index}] has duplicate normalized language {canonical!r}"
                )
            normalized_ids.add(canonical)
            if not isinstance(translated, str):
                raise TranslationError(
                    f"decoded lang_tr items[{index}] has a non-string translation for {language!r}"
                )
    return table


def _decode_lang_tr(value: Any, present: bool) -> dict[str, Any]:
    if not present:
        return {"version": 1, "items": []}
    if not isinstance(value, str):
        raise TranslationError("page lang_tr must be a Base64 string")
    encoded = value.strip()
    if not encoded:
        return {"version": 1, "items": []}
    try:
        decoded = base64.b64decode(encoded, validate=True)
    except (ValueError, base64.binascii.Error) as error:
        raise TranslationError(f"page lang_tr is not strict standard Base64: {error}") from error
    if base64.b64encode(decoded).decode("ascii") != encoded:
        raise TranslationError("page lang_tr must use canonical padded Base64 without line wrapping")
    try:
        decoded.decode("utf-8", errors="strict")
    except UnicodeDecodeError as error:
        raise TranslationError(f"page lang_tr payload is not UTF-8: {error}") from error
    table, _, _ = _load_json(decoded, "decoded lang_tr payload")
    return _validate_existing_table(table)


def _merge(existing: dict[str, Any], inputs: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, int]]:
    merged = copy.deepcopy(existing)
    merged.setdefault("version", 1)
    merged.setdefault("items", [])
    items = merged["items"]
    by_source = {item["source"]: item for item in items}
    stats = {"sourcesAdded": 0, "sourcesUpdated": 0, "translationsMerged": 0}

    for input_item in inputs:
        source = input_item["source"]
        current = by_source.get(source)
        is_new_source = current is None
        if current is None:
            current = {
                "source": source,
                **({"desc": input_item["desc"]} if "desc" in input_item else {}),
                "translations": {},
            }
            items.append(current)
            by_source[source] = current
            stats["sourcesAdded"] += 1
            changed = True
        else:
            changed = False
            if "desc" in input_item:
                if "desc" in current and current["desc"] != input_item["desc"]:
                    raise TranslationError(
                        f"input desc conflicts with existing description for source {source!r}"
                    )
                if "desc" not in current:
                    current["desc"] = input_item["desc"]
                    changed = True
            current.setdefault("translations", {})

        translation_map = current["translations"]
        for language, translated in input_item["translations"].items():
            prior_key = next(
                (key for key in translation_map if normalize_language_id(key) == language),
                None,
            )
            if prior_key == language and translation_map.get(language) == translated:
                continue
            if prior_key is not None and prior_key != language:
                del translation_map[prior_key]
            translation_map[language] = translated
            stats["translationsMerged"] += 1
            changed = True
        if changed and not is_new_source:
            stats["sourcesUpdated"] += 1

    return merged, stats


def _encode_table(table: dict[str, Any]) -> tuple[str, bytes]:
    try:
        raw = json.dumps(
            table, ensure_ascii=False, allow_nan=False, separators=(",", ":")
        ).encode("utf-8")
    except (TypeError, ValueError, UnicodeEncodeError) as error:
        raise TranslationError(f"cannot encode translation table as UTF-8 JSON: {error}") from error
    encoded = base64.b64encode(raw).decode("ascii")
    try:
        roundtrip_bytes = base64.b64decode(encoded, validate=True)
        roundtrip_text = roundtrip_bytes.decode("utf-8", errors="strict")
        roundtrip_table, _, _ = _load_json(roundtrip_bytes, "encoded translation table")
    except (ValueError, UnicodeDecodeError, json_delta.DeltaError) as error:
        raise TranslationError(f"translation Base64 round-trip failed: {error}") from error
    if roundtrip_text.encode("utf-8") != raw or not json_delta._typed_equal(roundtrip_table, table):
        raise TranslationError("translation Base64 round-trip changed the JSON table")
    return encoded, raw


def _create_recovery_backup(
    target: Path, original_bytes: bytes, original_document: dict[str, Any],
    invalid_reason: str,
) -> dict[str, str]:
    project_root = target.parent
    for parent in target.parents:
        manifest = parent / "project.tnp"
        if manifest.is_file() and not manifest.is_symlink():
            project_root = parent
            break
    backup_dir = project_root / ".tn-ai" / "translation-backups"
    for ancestor in (backup_dir.parent, backup_dir):
        if ancestor.is_symlink():
            raise TranslationError(f"refusing symlink backup directory: {ancestor}")
    backup_dir.mkdir(parents=True, exist_ok=True)
    resolved_backup_dir = backup_dir.resolve(strict=True)
    try:
        resolved_backup_dir.relative_to(project_root.resolve(strict=True))
    except ValueError as error:
        raise TranslationError("backup directory escaped the target project") from error
    try:
        resolved_backup_dir.relative_to(SKILL_ROOT.resolve())
    except ValueError:
        pass
    else:
        raise TranslationError("backup directory must be outside the read-only HMI skill")

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_path = resolved_backup_dir / (
        f"{target.name}.lang-tr-{timestamp}-{uuid.uuid4().hex[:10]}.zip"
    )
    original_lang_tr = original_document.get("lang_tr")
    lang_tr_serialized = json.dumps(
        original_lang_tr, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode("utf-8") if "lang_tr" in original_document else b"<absent>"
    record = {
        "schemaVersion": 1,
        "createdUtc": datetime.now(timezone.utc).isoformat(),
        "targetPath": str(target),
        "targetSha256": _sha256(original_bytes),
        "originalBytes": len(original_bytes),
        "originalFileMember": target.name,
        "originalLangTrPresent": "lang_tr" in original_document,
        "originalLangTrType": type(original_lang_tr).__name__,
        "originalLangTrValueSha256": _sha256(lang_tr_serialized),
        "invalidLangTrReason": invalid_reason,
        "restore": (
            f"Extract {target.name!r} from this archive and verify its SHA-256 "
            "against targetSha256 before restoring the original file."
        ),
    }
    created_backup = False
    try:
        with backup_path.open("xb") as raw_stream:
            created_backup = True
            with zipfile.ZipFile(raw_stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr(target.name, original_bytes)
                archive.writestr(
                    "backup.json",
                    json.dumps(record, ensure_ascii=False, indent=2).encode("utf-8"),
                )
            raw_stream.flush()
            os.fsync(raw_stream.fileno())
        with zipfile.ZipFile(backup_path, "r") as archive:
            if archive.testzip() is not None:
                raise TranslationError("recovery backup archive failed its integrity check")
    except Exception as error:
        if not created_backup:
            raise TranslationError(
                f"recovery backup path could not be created without overwrite: {backup_path}: {error}"
            ) from error
        raise TranslationError(
            f"recovery backup creation failed; the target page is unchanged and the "
            f"possibly partial backup was left at {backup_path}: {error}"
        ) from error
    return {"path": str(backup_path), "sha256": _sha256(backup_path.read_bytes())}


def _atomic_save_container_replacement(
    target: Path, expected_sha256: str, document: dict[str, Any],
    original_text: str, has_bom: bool,
) -> str:
    """Safely replace a non-scalar invalid lang_tr while preserving the page object."""
    if json_delta._sha256_file(target).casefold() != expected_sha256.casefold():
        raise TranslationError("target SHA-256 changed before repair; page was not replaced")
    output_bytes = json_delta._serialize(document, original_text, has_bom)
    temp_path: Path | None = None
    try:
        descriptor, temp_name = tempfile.mkstemp(
            prefix=f".{target.name}.translations-", suffix=".tmp", dir=str(target.parent)
        )
        temp_path = Path(temp_name)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(output_bytes)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temp_path, stat.S_IMODE(target.stat().st_mode))
        if json_delta._sha256_file(target).casefold() != expected_sha256.casefold():
            raise TranslationError("target SHA-256 changed before atomic save; page was not replaced")
        os.replace(temp_path, target)
        temp_path = None
    except OSError as error:
        raise TranslationError(f"atomic .tui save failed: {error}") from error
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink()
            except FileNotFoundError:
                pass
    return _sha256(output_bytes)


def apply_translations(
    target_argument: Path, expected_sha256: str, input_argument: Path,
    *, replace_invalid: bool = False,
) -> dict[str, Any]:
    if re.fullmatch(r"[0-9a-fA-F]{64}", expected_sha256) is None:
        raise TranslationError("--expected-sha256 must be exactly 64 hexadecimal characters")
    try:
        target = json_delta._resolve_existing_file(Path(target_argument), "target page")
        input_path = json_delta._resolve_existing_file(Path(input_argument), "translation input")
    except json_delta.DeltaError as error:
        raise TranslationError(str(error)) from error
    if target.suffix.casefold() != ".tui":
        raise TranslationError("target must be one native .tui page")
    if input_path.suffix.casefold() != ".json":
        raise TranslationError("translation input must be a .json file")
    if target == input_path:
        raise TranslationError("target page and translation input must be different files")

    try:
        original_bytes = target.read_bytes()
    except OSError as error:
        raise TranslationError(f"cannot read target page: {error}") from error
    original_hash = _sha256(original_bytes)
    if original_hash.casefold() != expected_sha256.casefold():
        raise TranslationError("target SHA-256 changed since it was read; no file was written")
    document, original_text, has_bom = _load_json(original_bytes, "target page")
    if not isinstance(document, dict):
        raise TranslationError("target .tui JSON root must be an object")
    inputs = _load_input(input_path)
    has_lang_tr = "lang_tr" in document
    old_value = document.get("lang_tr")
    invalid_reason: str | None = None
    try:
        old_table = _decode_lang_tr(old_value, has_lang_tr)
    except TranslationError as error:
        if not replace_invalid:
            raise TranslationError(
                f"existing lang_tr is invalid ({error}); no file changed. "
                "Use --replace-invalid only when authorized to replace it."
            ) from error
        invalid_reason = str(error)
        old_table = {"version": 1, "items": []}

    merged, stats = _merge(old_table, inputs)
    if invalid_reason is None and json_delta._typed_equal(old_table, merged):
        raise TranslationError("all requested translations already match; no file was written")
    encoded, payload_bytes = _encode_table(merged)

    backup = None
    if invalid_reason is not None:
        try:
            backup = _create_recovery_backup(
                target, original_bytes, document, invalid_reason
            )
        except (OSError, TranslationError) as error:
            raise TranslationError(
                f"invalid lang_tr was not changed because recovery backup failed: {error}"
            ) from error

    try:
        if has_lang_tr and isinstance(old_value, (dict, list)):
            updated_document = copy.deepcopy(document)
            updated_document["lang_tr"] = encoded
            after_hash = _atomic_save_container_replacement(
                target, expected_sha256, updated_document, original_text, has_bom
            )
            changes_applied = 1
        else:
            operation = "replace" if has_lang_tr else "add"
            change = {
                "op": operation,
                "pathComponents": ["lang_tr"],
                "oldValue": old_value if has_lang_tr else json_delta.ABSENT_OLD_VALUE,
                "newValue": encoded,
            }
            saved = json_delta.apply_delta(target, expected_sha256, [change])
            after_hash = saved["sha256After"]
            changes_applied = saved["changesApplied"]
    except (json_delta.DeltaError, OSError, TranslationError) as error:
        if backup:
            raise TranslationError(
                f"page update failed; recovery backup remains at {backup['path']} "
                f"(sha256 {backup['sha256']}): {error}"
            ) from error
        raise TranslationError(str(error)) from error

    return {
        "success": True,
        "target": str(target),
        "input": str(input_path),
        "changesApplied": changes_applied,
        "sourcesAdded": stats["sourcesAdded"],
        "sourcesUpdated": stats["sourcesUpdated"],
        "translationsMerged": stats["translationsMerged"],
        "tableItems": len(merged["items"]),
        "encodedUtf8JsonBytes": len(payload_bytes),
        "sha256Before": original_hash,
        "sha256After": after_hash,
        "backup": backup,
    }


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("page", type=Path, help="one already-read native .tui page")
    parser.add_argument("--expected-sha256", required=True,
                        help="SHA-256 observed when the .tui page was read")
    parser.add_argument("--input", required=True, type=Path,
                        help="external UTF-8 JSON file containing items/source/translations")
    parser.add_argument("--replace-invalid", action="store_true",
                        help="back up the complete original .tui before replacing an invalid lang_tr")
    args = parser.parse_args(argv)
    try:
        result = apply_translations(
            args.page,
            args.expected_sha256,
            args.input,
            replace_invalid=args.replace_invalid,
        )
    except (TranslationError, OSError, ValueError) as error:
        print(f"translations: {error}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
