"""Review saved Scene3D sources and compare two offline project directories."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import scene_native
import sys

from hmi_tasks import regular, sha, source_root, strict_json
from project_impact import _inventory


def add_arguments(parser):
    parser.add_argument("project", type=Path)
    parser.add_argument("--before", type=Path, help="Earlier project directory or .tnp")
    parser.add_argument("--history", action="store_true",
                        help="Also check saved Blender revisions and report missing baseline links")
    parser.add_argument("--only-object", help="Restrict changes to objectId or pageId/controlId/objectId")
    parser.add_argument("--offset", type=int, default=0, help="Offset into each report section")
    parser.add_argument("--limit", type=int, default=20, help="Rows and object samples per section (1..100)")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(value):
    return sha(json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":")).encode())


def check_blend(root, ref, source, versions):
    if source is None:
        return None
    if not isinstance(source, str) or not re.fullmatch("[0-9a-f]{64}", source):
        return "invalidBlenderSource"
    relative = f"blender/{source}.blend"
    if versions is not None:
        versions[ref] = dict(model=ref, source=relative, objectCount=0)
    path = root / relative
    regular(path, exists=False)
    if not path.is_file():
        return "missingBlenderSource"
    if not 0 < path.stat().st_size <= 256 * 1024 * 1024:
        return "invalidBlenderSize"
    checksum = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            checksum.update(chunk)
    if checksum.hexdigest() != source:
        return "blenderSourceMismatch"


def check_asset(root, ref, extension, versions=None):
    if not isinstance(ref, str) or not re.fullmatch(r"assets/3d/[0-9a-f]{64}\." + extension, ref):
        return "invalidReference"
    path = root / ref
    regular(path, exists=False)
    if not path.is_file():
        return "missingAsset"
    if not 0 < path.stat().st_size <= 128 * 1024 * 1024 + scene_native.OVERHEAD:
        return "invalidSize"
    data = path.read_bytes()
    if data.startswith(scene_native.PROTECTED):
        try:
            info = scene_native.protected_info(path, data)
        except (OSError, ValueError):
            return "protectedAssetUnavailable"
        if info["sha256"] != path.stem:
            return "checksumMismatch"
        return check_blend(root, ref, info.get("blenderSourceSha256"), versions)
    if len(data) > 128 * 1024 * 1024:
        return "invalidSize"
    if sha(data) != path.stem:
        return "checksumMismatch"
    if extension == "png":
        return None if data.startswith(b"\x89PNG\r\n\x1a\n") else "invalidPoster"
    if len(data) < 24:
        return "invalidGlb"
    magic, version, size, length, kind = struct.unpack_from("<4sIII4s", data)
    if (magic, version, size, kind) != (b"glTF", 2, len(data), b"JSON") or length > size - 20:
        return "invalidGlb"
    try:
        gltf = strict_json(data[20:20 + length])
        if not isinstance(gltf, dict) or not gltf:
            return "invalidGlb"
        for group in ("images", "buffers"):
            for entry in gltf.get(group, []):
                uri = entry.get("uri", "")
                if uri and not uri.startswith("data:"):
                    return "externalResource"
        scenes = gltf.get("scenes")
        if scenes:
            extras = scenes[0].get("extras")
            if isinstance(extras, dict):
                return check_blend(root, ref, extras.get("tn_source"), versions)
    except (ValueError, TypeError, AttributeError, KeyError):
        return "invalidGlb"


class Snapshot:
    def __init__(self, project, history=False):
        self.history = {}
        self.root, manifest, pages, devices = source_root(project)
        self.records, self.assets, self.versions = {}, {}, {}
        self.scenes, self.issues = [], []
        self.objects, self.locked, self.protected = set(), set(), set()
        self.order = {}
        paths = _inventory(self.root, {"path": manifest.name}, self.root / pages, self.root / devices)
        for path in paths:
            name = path.relative_to(self.root).as_posix()
            if name.startswith(".tn-ai/"):
                continue
            data = regular(path).read_bytes()
            if path.suffix.lower() == ".tui":
                page = strict_json(data)
                self.read_page(page)
                self.records["", "", "", "page", name] = digest(page)
            else:
                self.records["", "", "", "source", name] = sha(data)
        if not self.scenes:
            self.issues.append(dict(code="noScene"))

        if history:
            self.read_history()

    def read_history(self):
        folder = regular(self.root / "assets/blender-versions", exists=False)
        if not folder.exists():
            return
        # Keep the editor's limits, including revisions on inactive branches.
        files = []
        budget = 16 * 1024 * 1024
        for path in folder.iterdir():
            if path.suffix != ".json":
                continue
            if len(files) >= 4096:
                self.issues.append(dict(code="historyLimitExceeded"))
                return
            files.append(path)
        for path in sorted(files):
            size = regular(path).stat().st_size
            budget -= size
            if size > 65536 or budget < 0:
                self.issues.append(dict(code="historyLimitExceeded"))
                return
            raw = path.read_bytes()
            link = path.relative_to(self.root).as_posix()
            try:
                if path.stem != sha(raw):
                    raise ValueError()
                data = strict_json(raw)
                old, new = (data[key]["model"] for key in ("from", "to"))
                if old == new or not all(isinstance(ref, str) and
                                         re.fullmatch(r"assets/3d/[0-9a-f]{64}\.glb", ref)
                                         for ref in (old, new)):
                    raise ValueError()
            except (KeyError, TypeError, ValueError, RecursionError):
                self.issues.append(dict(code="invalidBlenderLink", link=link))
                continue
            self.history[link] = dict(link=link, fromModel=old, toModel=new)
            for ref in (old, new):
                key = (ref, "glb")
                if key in self.assets:
                    continue
                error = check_asset(self.root, ref, "glb", self.versions)
                self.assets[key] = error
                if error:
                    self.issues.append(dict(code=error, link=link, model=ref, role="history"))

    def read_page(self, page):
        pid = page["ui_code"]
        require(isinstance(pid, str) and pid, "Missing page ID")
        for widget in page.get("widgets", []):
            if widget["widgetType"].strip().lower() != "scene3d":
                continue
            cid = widget["widgetId"]
            require(isinstance(cid, str) and cid, "Missing scene control ID")
            props = widget.get("props", {})
            scene = props.pop("scene3d", {})
            require(isinstance(scene, dict), "Invalid scene settings")
            for key in list(props):
                if key.startswith("scene3d."):
                    name = key[len("scene3d."):]
                    value = props.pop(key)
                    if name in scene and digest(scene[name]) != digest(value):
                        self.issues.append(dict(code="ambiguousSetting", pageId=pid, controlId=cid, name=name))
                    scene[name] = value
            self.read_scene(pid, cid, scene)

    def read_scene(self, pid, cid, scene):
        location = dict(pageId=pid, controlId=cid)
        prefix = (pid, cid)

        def record(owner, kind, name, value, protected=False):
            require(isinstance(owner, str) and isinstance(name, str), "Invalid scene identifier")
            key = (*prefix, owner, kind, name)
            require(key not in self.records, "Duplicate scene identifier")
            self.records[key] = digest(value)
            if protected:
                self.protected.add(key)

        def asset(owner, role, ref, extension="glb"):
            key = (ref, extension)
            if key not in self.assets:
                self.assets[key] = check_asset(self.root, ref, extension, self.versions)
            if role == "model" and ref in self.versions:
                version = self.versions[ref]
                version["objectCount"] += 1
                version.setdefault("firstObject", dict(**location, objectId=owner))
            if self.assets[key]:
                self.issues.append(dict(**location, objectId=owner, role=role, code=self.assets[key]))

        def problem(owner, code, name):
            self.issues.append(dict(**location, objectId=owner, code=code, name=name))

        for key, extension in (("building", "glb"), ("poster", "png")):
            if scene.get(key):
                asset("", key, scene[key], extension)
        for entry in scene.get("modelCatalog", []):
            asset("", "modelCatalog", entry.get("model"))
        for group in scene.pop("groups", []):
            record("", "group", group["id"], group, group.get("locked"))
            if group.get("locked"):
                self.locked.update((*prefix, owner) for owner in group["members"])
        program = scene.pop("automation", {})
        models = program.pop("models", {})
        refs = {}
        bindings = interactions = overrides = 0
        protected_before = len(self.protected)
        for item in scene.pop("instances", []):
            owner = item["id"]
            require(isinstance(owner, str) and owner, "Missing scene object ID")
            self.objects.add((*prefix, owner))
            ref = refs[owner] = item.pop("model", None)
            asset(owner, "model", ref)
            record(owner, "model", "reference", ref)
            if "interactions" in item:
                interactions += len(item["interactions"].get("events", []))
                record(owner, "interaction", "events", item.pop("interactions"))
            for key in ("deviceId", "statusSource"):
                if key in item:
                    if key == "statusSource" and item[key]:
                        bindings += 1
                    record(owner, "binding", key, item.pop(key))
            for name, prop in item.get("properties", {}).items():
                if "source" in prop:
                    bindings += bool(prop["source"])
                    record(owner, "binding", "properties." + name, prop.pop("source"))
            record(owner, "instance", "settings", item)
        self.order[prefix] = list(refs)
        parts = 0
        for owner, model in models.items():
            if owner not in refs:
                problem(owner, "missingOwner", "model")
            if model.get("editorLocked"):
                self.locked.add((*prefix, owner))
            geometry = model.pop("parts", {})
            parts += len(geometry)
            for name, part in geometry.items():
                record(owner, "part", name, part, part.get("manual"))
            for name, fields in model.pop("partOverrides", {}).items():
                for field, source in fields.items():
                    overrides += 1
                    if field not in geometry.get(name, {}) or not model.get("linked"):
                        problem(owner, "orphanOverride", name)
                    token = json.dumps([name, field], ensure_ascii=False)
                    record(owner, "override", token, geometry.get(name, {}).get(field), True)
                    record(owner, "inherited", token, source)
            record(owner, "model", "definition", model)
        for component in scene.pop("components", []):
            owner = component.get("owner", "")
            reference = component.get("model")
            if reference != (refs.get(owner) if owner else scene.get("building")):
                problem(owner, "staleComponent", str(component["index"]))
            asset(owner, "component", reference)
            record(owner, "component", str(component["index"]), component, component.get("locked"))
        counts = {}
        for kind in ("inputs", "actions", "rules", "choices", "tests"):
            rows = program.pop(kind, {})
            counts[kind] = len(rows)
            for name, row in rows.items():
                owner = row.get("owner", "")
                if owner and owner not in refs:
                    problem(owner, "missingOwner", name)
                if kind == "inputs" and row.get("valueSource"):
                    bindings += 1
                if kind == "actions" and row.get("model"):
                    if row["model"] != (refs.get(owner) if owner else scene.get("building")):
                        problem(owner, "staleAction", name)
                record(owner, kind, name, row, row.get("manual"))
        record("", "scene", "settings", [scene, program])
        self.scenes.append(dict(**location, objects=list(refs), partCount=parts,
                                bindingCount=bindings, interactionCount=interactions, overrideCount=overrides,
                                lockedObjects=[owner for owner in refs if (*prefix, owner) in self.locked],
                                protectedCount=len(self.protected) - protected_before, **counts))


def describe(key):
    page, control, owner, kind, name = key
    return dict(pageId=page, controlId=control, objectId=owner, kind=kind, name=name)


def run(args):
    offset, limit = getattr(args, "offset", 0), getattr(args, "limit", 20)
    require(offset >= 0 and 1 <= limit <= 100, "Expected offset >= 0, limit 1..100")
    try:
        history = getattr(args, "history", False)
        after = Snapshot(args.project, history)
        before = Snapshot(args.before, history) if args.before else None
    except (ValueError, OSError, KeyError, AttributeError, TypeError, RecursionError) as exc:
        raise ValueError("Cannot read native sources. Check paths, links, JSON types and unique IDs.") from exc
    changes, issues = [], after.issues
    target = None
    if args.only_object is not None:
        require(before, "Use --only-object with --before")
        matches = [key for key in before.objects | after.objects
                   if args.only_object in (key[-1], "/".join(key))]
        require(len(matches) == 1, "Use one existing, unambiguous pageId/controlId/objectId")
        target = matches[0]
    if before:
        # Additions/removals have their own object records. Keep the relative
        # order of surviving siblings visible as a separate scene-wide edit.
        for prefix in before.order.keys() & after.order.keys():
            shared = set(before.order[prefix]) & set(after.order[prefix])
            for snapshot in (before, after):
                snapshot.records[(*prefix, "", "scene", "order")] = digest(
                    [owner for owner in snapshot.order[prefix] if owner in shared])
        for key in sorted(before.records.keys() | after.records.keys()):
            old, new = before.records.get(key), after.records.get(key)
            if old == new:
                continue
            where = describe(key)
            changes.append(dict(**where, change="added" if old is None else "removed" if new is None else "modified"))
            if key in before.protected or key[:3] in before.locked:
                issues.append(dict(**where, code="protectedChange"))
            if target and key[:3] != target:
                issues.append(dict(**where, code="outsideScope"))
    # Validate the whole scene before slicing. An issue on a later page must
    # still fail the first page of a scoped comparison.
    sections = dict(scenes=after.scenes, changes=changes, issues=issues,
                    blenderVersions=list(after.versions.values()),
                    baselineIssues=before.issues if before else [])
    if history:
        sections["blenderHistory"] = list(after.history.values())
        if before:
            for link in sorted(before.history.keys() - after.history.keys()):
                issues.append(dict(code="missingBlenderLink", link=link))
    end = offset + limit
    totals = {name: len(rows) for name, rows in sections.items()}
    report = {name: rows[offset:end] for name, rows in sections.items()}
    for scene in report["scenes"]:
        scene["objectCount"] = len(scene["objects"])
        scene["lockedObjectCount"] = len(scene["lockedObjects"])
        scene["objects"] = scene["objects"][:limit]
        scene["lockedObjects"] = scene["lockedObjects"][:limit]
    return dict(success=not issues, assetCount=len(after.assets), totals=totals,
                nextOffset=end if end < max(totals.values()) else None, **report)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    add_arguments(parser)
    try:
        result = run(parser.parse_args())
    except ValueError as error:
        print(json.dumps(dict(success=False, error=str(error))))
        sys.exit(2)
    print(json.dumps(result, ensure_ascii=False))
    sys.exit(0 if result["success"] else 1)
