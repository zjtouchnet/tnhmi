"""Generate the machine-readable semantic ledger from reviewed page references."""
from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any


SKILL = Path(__file__).resolve().parents[2]
STATUS = {
    "专属部分": "partial-specialized",
    "专题路由": "topic-routed",
    "仅通用": "generic-only",
    "实现限制": "implementation-limited",
}
FORBIDDEN_CONTROL_TYPES = {"pipeh", "pipev"}
ROW_PATTERN = re.compile(r"^\| `([^`]+)` \| \[([^]]+)\]\(([^)]+)\) \| ([^；|]+)；([^|]+)\|$")


def expected_widget_types(skill_root: Path = SKILL) -> set[str]:
    """Return current generatable canonical widgetType values from exact defaults."""
    catalog = json.loads((skill_root / "catalogs/controls/authoritative-index.json")
                         .read_text(encoding="utf-8-sig"))
    entries = catalog.get("controls")
    if not isinstance(entries, list) or not entries:
        raise ValueError("authoritative-index.json has no controls")
    result = {str(entry.get("widgetType", "")).casefold()
              for entry in entries if isinstance(entry, dict)}
    result.discard("")
    result -= {item.casefold() for item in FORBIDDEN_CONTROL_TYPES}
    return result


def extract_controls(skill_root: Path = SKILL) -> list[dict[str, Any]]:
    """Parse the human-reviewed Markdown ledger and require exact canonical parity."""
    source = skill_root / "references/pages/property-coverage.md"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line in source.read_text(encoding="utf-8").splitlines():
        match = ROW_PATTERN.match(line.strip())
        if not match:
            continue
        widget_type, title, reference, label, boundary = (part.strip() for part in match.groups())
        folded_type = widget_type.casefold()
        if folded_type in {item.casefold() for item in FORBIDDEN_CONTROL_TYPES}:
            continue
        if folded_type in seen:
            raise ValueError("Duplicate semantic coverage row: " + widget_type)
        if label not in STATUS:
            raise ValueError("Unknown coverage label: " + label)
        reference_path = (skill_root / "references/pages" / reference).resolve()
        if not reference_path.is_relative_to(skill_root.resolve()) or not reference_path.is_file():
            raise ValueError(f"Semantic reference is missing or escapes the skill package: {reference}")
        seen.add(folded_type)
        rows.append({"widgetType": widget_type, "status": STATUS[label],
                     "statusLabel": label,
                     "semanticReference": "references/pages/" + reference,
                     "referenceTitle": title, "unverifiedBoundary": boundary})

    expected = expected_widget_types(skill_root)
    missing = expected - seen
    unexpected = seen - expected
    if missing or unexpected:
        raise ValueError(
            "Semantic rows must exactly match unique generatable widgetType values; "
            f"missing={sorted(missing)}, unexpected={sorted(unexpected)}")
    return rows


def build_payload(controls: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "schemaVersion": 1,
        "meaning": "Coverage describes semantic explanation depth, not runtime acceptance.",
        "statusDefinitions": {
            "partial-specialized": "Substantive type-specific behavior is documented, but fields and combinations are not exhaustive.",
            "topic-routed": "A related topic exists; per-field semantics are not complete.",
            "generic-only": "Only shared identity, appearance or default lookup is covered.",
            "implementation-limited": "Saved fields or the type name cannot be treated as proof of runtime capability."
        },
        "controls": controls,
    }


def export(skill_root: Path = SKILL) -> dict[str, Any]:
    controls = extract_controls(skill_root)
    payload = build_payload(controls)
    target = skill_root / "catalogs/controls/semantic-coverage.json"
    # The generated entry points and semantic routes must describe the same
    # canonical controls. Legacy read schemas remain on disk, outside active creation.
    index_path = target.with_name("index.json")
    index = json.loads(index_path.read_text(encoding="utf-8-sig"))
    entries = []
    for item in sorted(controls, key=lambda row: row["widgetType"]):
        kind = item["widgetType"]
        relative = f"controls/{kind}.schema.json"
        path = (index_path.parent / relative).resolve()
        if not path.is_relative_to((index_path.parent / "controls").resolve()) or (
                json.loads(path.read_text(encoding="utf-8-sig")).get("type") != kind):
            raise ValueError("Incorrect schema for " + kind)
        entries.append({"type": kind, "status": "active", "file": relative})
    index["controls"] = entries
    index["commonPropertySets"] = [item for item in index["commonPropertySets"]
                                   if item["type"] not in {row["type"] for row in entries}]
    for path, data in ((target, payload), (index_path, index)):
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def main() -> None:
    payload = export()
    print(json.dumps({"success": True, "controls": len(payload["controls"]),
                      "canonicalTypes": len(expected_widget_types())}, ensure_ascii=False))


if __name__ == "__main__":
    main()
