"""Snapshot the Designer's public animation schemas using read-only local MCP queries."""
import argparse
import base64
import json
import secrets
import subprocess
import uuid
from pathlib import Path


SKILL = Path(__file__).resolve().parents[2]


def snapshot(exe, manifest, skill):
    controls = skill / "catalogs/controls"
    index = json.loads((controls / "index.json").read_text(encoding="utf-8-sig"))
    kinds = sorted(row["type"] for row in index["controls"] if row["status"] == "active")
    if not kinds or len(kinds) != len(set(kinds)):
        raise ValueError("Missing or duplicate active control types")
    params = {"protocolVersion": "2025-11-25", "capabilities": {},
              "clientInfo": {"name": "animation-catalog", "version": "1"},
              "initializationOptions": {"assistantWorkspaceId": str(uuid.uuid4()),
                  "assistantAuthorizationKey": base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=")}}
    messages = [dict(jsonrpc="2.0", method="initialize", id=1, params=params),
                dict(jsonrpc="2.0", method="notifications/initialized")]
    for i, kind in enumerate(kinds, 2):
        messages.append(dict(jsonrpc="2.0", id=i, method="tools/call", params={
            "name": "hmi_capability_query", "arguments": {"widgetType": kind, "fieldPaths": ["animations"]}}))
    run = subprocess.run([str(exe.resolve(strict=True)), "--assistant-mcp", "--assistant-project",
                          str(manifest.resolve(strict=True)), "--assistant-skill-root", str(skill.resolve(strict=True))],
                         input="".join(json.dumps(m) + "\n" for m in messages).encode(),
                         capture_output=True, timeout=90, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    responses = [json.loads(line) for line in run.stdout.splitlines() if line.strip()]
    results = {r["id"]: r["result"] for r in responses if "id" in r}
    if set(results) != set(range(1, len(kinds) + 2)):
        raise ValueError("Incomplete native capability response")
    profiles, assignments = [], {}
    for i, kind in enumerate(kinds, 2):
        body = results[i]["structuredContent"]
        schema = body.get("nativeWidgetSchema") or {}
        if not body.get("ok") or body.get("widgetType") != kind or schema.get("type") != kind:
            raise ValueError(f"Missing native schema for {kind}: {str(body)[:160]}")
        optional = schema["optionalPropertyDefs"]
        markers = [d["path"] for d in optional if d.get("sourceLayer") == "runtime-marker"]
        if markers:
            raise ValueError(f"Marker exposed as writable for {kind}: {markers}")
        entries = [d for d in optional if d.get("path") == "animations"]
        if len(entries) > 1 or (entries and not entries[0].get("properties")):
            raise ValueError("Invalid animation definition: " + kind)
        profile = entries[0]["properties"] if entries else {}
        if profile not in profiles:
            profiles.append(profile)
        assignments[kind] = profiles.index(profile)
    if not any(profiles):
        raise ValueError("No native animation profiles returned")
    return {"source": "hmi_capability_query/nativeWidgetSchema/animations",
            "controls": assignments, "profiles": profiles}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--designer", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True, help="Isolated local fixture .tnp")
    parser.add_argument("--skill", type=Path, default=SKILL)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = snapshot(args.designer, args.manifest, args.skill)
    target = args.skill / "catalogs/controls/animations.json"
    if args.check:
        if result != json.loads(target.read_text(encoding="utf-8-sig")):
            raise ValueError("Published native animation capabilities changed, refresh the catalog")
    else:
        target.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    counts = [len(result["profiles"][i]) for i in result["controls"].values()]
    print(json.dumps(dict(controls=len(counts), animated=sum(bool(n) for n in counts),
                          combinations=sum(counts), profiles=len(result["profiles"]))))


if __name__ == "__main__":
    main()
