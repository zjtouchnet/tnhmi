"""Refresh only the reviewed portable-skill file hashes and skill version."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path


SKILL = Path(__file__).resolve().parents[2]
PACKAGE = SKILL / "catalogs/package.json"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill-version", type=int, required=True)
    args = parser.parse_args()
    if args.skill_version < 1:
        raise ValueError("--skill-version must be positive")
    data = json.loads(PACKAGE.read_text(encoding="utf-8-sig"))
    data["skillVersion"] = args.skill_version
    data["createdUtc"] = datetime.now(timezone.utc).isoformat()
    data["consumerExcludedPaths"] = ["catalogs/pictures", "assets/picture-previews"]
    data["previewPolicy"] = "No gallery inventory or semantic snapshots. Query the actual hmi_picture database through the native tool; preserve assets/examples screenshots."
    data["filesSha256"] = {
        path.relative_to(SKILL).as_posix(): digest(path)
        for path in sorted(SKILL.rglob("*"))
        if path.is_file() and path != PACKAGE and "__pycache__" not in path.parts
        and not path.is_relative_to(SKILL / "catalogs/pictures")
        and not path.is_relative_to(SKILL / "assets/picture-previews")
    }
    PACKAGE.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"success": True, "skillVersion": args.skill_version,
                      "files": len(data["filesSha256"])}))


if __name__ == "__main__":
    main()
