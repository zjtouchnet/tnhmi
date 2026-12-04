"""Audit an explicit legacy PNG export; packaged skills now use native on-demand previews."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("--repo", type=Path)
    parser.add_argument("--dll", type=Path)
    parser.add_argument("--fail-on-duplicate-state", action="store_true",
                        help="fail when one picture has byte-identical previews for different states")
    args = parser.parse_args()
    root = args.catalog.resolve(strict=True)
    index = read(root / "index.json")
    if index.get("previewAccess") == "hmi_picture_query":
        parser.error("This catalog has no bundled PNGs. Use hmi_picture_query preview for selected native resources; historical audit metadata is not a fresh rendering test.")
    def contained(name):
        path = (root / name).resolve(strict=True)
        if not path.is_relative_to(root): raise ValueError("Catalog file escapes root")
        return path
    identifiers, preview_paths, excluded, parameters = set(), set(), [], set()
    preview_path_hashes = {}
    preview_entry_count = 0
    preview_hashes = {}
    duplicate_state_pictures = []
    for group in index["groups"]:
        entries = read(contained(group["file"]))["pictures"]
        if len(entries) != group["pictureCount"]: raise ValueError("Group count mismatch")
        for item in entries:
            key = item["picture"].casefold()
            if key in identifiers: raise ValueError("Duplicate picture basename: " + key)
            identifiers.add(key)
            parameters.update(p["name"] for p in item["parameters"])
            if not item["preset"].get("imageStates") and not item["preset"].get("imageSource"):
                raise ValueError("Missing portable image preset")
            state_hashes = {}
            for preview in item["previews"]:
                file = contained(preview["file"])
                data = file.read_bytes()
                if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) < 24:
                    raise ValueError("Invalid PNG: " + str(file))
                if (int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")) != (160, 120):
                    raise ValueError("Unexpected preview dimensions")
                digest = hashlib.sha256(data).hexdigest()
                declared_digest = preview.get("contentSha256")
                if declared_digest and declared_digest.casefold() != digest:
                    raise ValueError("Preview content hash mismatch: " + preview["file"])
                previous_digest = preview_path_hashes.get(preview["file"])
                if previous_digest is not None and previous_digest != digest:
                    raise ValueError("Preview path content mismatch: " + preview["file"])
                preview_paths.add(preview["file"])
                preview_path_hashes[preview["file"]] = digest
                preview_entry_count += 1
                preview_hashes.setdefault(digest, set()).add(key)
                state_hashes.setdefault(digest, []).append({
                    "stateValue": preview["stateValue"], "preview": preview["file"]})
                if not preview["visible"]:
                    excluded.append({"picture": item["picture"], "stateValue": preview["stateValue"],
                        "preview": preview["file"], "reason": "paint failed or no visible pixels at exported state",
                        "defaultSearchExcluded": True})
            duplicate_groups = [
                {"sha256": digest, "states": states}
                for digest, states in state_hashes.items() if len(states) > 1
            ]
            if duplicate_groups:
                duplicate_state_pictures.append({
                    "picture": item["picture"],
                    "title": item.get("title", ""),
                    "group": item.get("group", ""),
                    "duplicateGroups": duplicate_groups,
                    "note": "Different registered states produced byte-identical PNG previews; verify source state metadata or renderer mapping before collapsing states."
                })
    if len(identifiers) != index["pictureCount"] or preview_entry_count != index["previewCount"]:
        raise ValueError("Inventory count mismatch")
    if len(excluded) != index["failedPreviews"]: raise ValueError("Nonvisible count mismatch")
    shared_hash_groups = [digest for digest, pictures in preview_hashes.items() if len(pictures) > 1]
    duplicate_state_preview_count = sum(
        len(states) - 1
        for picture in duplicate_state_pictures
        for group in picture["duplicateGroups"]
        for states in [group["states"]]
    )
    if args.fail_on_duplicate_state and duplicate_state_pictures:
        raise ValueError("Duplicate rendered states found in "
                         + str(len(duplicate_state_pictures)) + " picture(s)")
    result = {"success": True, "createdUtc": datetime.now(timezone.utc).isoformat(),
        "pictureCount": len(identifiers), "previewCount": preview_entry_count,
        "uniquePreviewFileCount": len(preview_paths),
        "parameterNames": sorted(parameters), "nonvisible": excluded,
        "duplicateStatePictures": duplicate_state_pictures,
        "duplicateStatePictureCount": len(duplicate_state_pictures),
        "duplicateStatePreviewCount": duplicate_state_preview_count,
        "globalUniquePreviewHashes": len(preview_hashes),
        "crossPictureSharedHashGroups": len(shared_hash_groups),
        "note": "Structural audit; nonvisible states are preserved as evidence and excluded from default search. Duplicate state hashes flag potentially redundant state registrations; identical previews across different picture names may be legitimate aliases. Does not prove every parameter combination."}
    if args.dll:
        result["library"] = {"fileName": args.dll.name, "sha256": sha(args.dll),
            "note": "Library used for the maintenance export, not bundled as a consumer dependency"}
    if args.repo:
        result["sourceHashes"] = {name: sha(args.repo / name) for name in (
            "src/common/CommonPictureCatalog.cpp", "src/common/CommonPictureCatalog.h",
            "src/common/TranslationManager.cpp", "doc/hmi-skill/scripts/maintainer/export_pictures.cpp")}
    (root / "audit.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"success": True, "pictures": len(identifiers), "previews": preview_entry_count,
                      "uniquePreviewFiles": len(preview_paths),
                      "parameterNames": len(parameters), "nonvisible": len(excluded),
                      "duplicateStatePictures": len(duplicate_state_pictures),
                      "duplicateStatePreviewCount": duplicate_state_preview_count,
                      "globalUniquePreviewHashes": len(preview_hashes),
                      "crossPictureSharedHashGroups": len(shared_hash_groups)}))


if __name__ == "__main__":
    main()
