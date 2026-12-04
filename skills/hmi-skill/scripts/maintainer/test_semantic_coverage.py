"""Regression checks for canonical widget semantic coverage parity."""
from __future__ import annotations

import json
from pathlib import Path
import sys


SKILL = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from export_semantic_coverage import build_payload, expected_widget_types, extract_controls  # noqa: E402


def main() -> int:
    expected = expected_widget_types(SKILL)
    rows = extract_controls(SKILL)
    actual = {row["widgetType"].casefold() for row in rows}
    if actual != expected:
        raise AssertionError(f"semantic type mismatch: missing={sorted(expected - actual)}, extra={sorted(actual - expected)}")

    for name in ("inference", "video"):
        if name not in actual:
            raise AssertionError(f"missing newly supported media control: {name}")
    row_by_type = {row["widgetType"]: row for row in rows}
    for name in ("inference", "video"):
        row = row_by_type[name]
        if row["semanticReference"] != "references/pages/property-inference-video.md":
            raise AssertionError(f"{name} routes to the wrong semantic document")
        if row["status"] != "partial-specialized" or not row["unverifiedBoundary"]:
            raise AssertionError(f"{name} needs a scoped status and runtime boundary")

    topic_path = SKILL / "references/pages/property-inference-video.md"
    topic = topic_path.read_text(encoding="utf-8")
    required_terms = (
        "inferenceEnabled", "modelDir", "sourceMode", "resultBindings",
        "autoPlay", "v4l2", "Windows/Linux", "纯结构 fixture",
    )
    missing_terms = [term for term in required_terms if term.casefold() not in topic.casefold()]
    if missing_terms:
        raise AssertionError(f"media topic is missing required contract terms: {missing_terms}")

    ledger_path = SKILL / "catalogs/controls/semantic-coverage.json"
    ledger = json.loads(ledger_path.read_text(encoding="utf-8-sig"))
    expected_payload = build_payload(rows)
    if ledger != expected_payload:
        raise AssertionError("semantic-coverage.json is stale; run export_semantic_coverage.py")
    if any(name in actual for name in ("pipeh", "pipev")):
        raise AssertionError("forbidden legacy pipe types must not have semantic coverage rows")

    print(json.dumps({"success": True, "canonicalTypes": len(expected),
                      "semanticRows": len(rows), "mediaRows": ["inference", "video"]},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
