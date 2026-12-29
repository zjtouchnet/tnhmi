"""Compose a fresh offline project. Never edit a source project or infer device addresses."""
from collections import defaultdict
from contextlib import contextmanager, nullcontext
import hashlib
import scene_native
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import tempfile
import time
import uuid

from scene_sources import FORMAT, MAX_BYTES, MAX_OBJECTS, require, vector


def move_new_folder(source,target):
    """A Windows directory reader may briefly deny rename after a long render."""
    for delay in (0,.04,.1,.2,.4):
        if delay:
            time.sleep(delay)
        require(not os.path.lexists(target),"Destination already exists")
        try:
            source.rename(target)
            return
        except PermissionError as exc:
            if getattr(exc,"winerror",None) not in (5,32) or delay==.4:
                raise


@contextmanager
def staging(parent, prefix):
    if os.name != "nt":
        with tempfile.TemporaryDirectory(dir=parent, prefix=prefix) as tmp:
            yield Path(tmp)
        return
    # Python 3.13 TemporaryDirectory uses mode 0700 on Windows. Its private
    # ACL removes the restricted workspace token's inherited write access.
    # Create a unique sibling with the same inherited rights as the output.
    parent = parent.resolve(strict=True)
    folder = parent / (prefix + uuid.uuid4().hex)
    folder.mkdir()
    identity = folder.stat(follow_symlinks=False)
    try:
        yield folder
    finally:
        current = folder.stat(follow_symlinks=False)
        if (current.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT or folder.resolve() != folder
                or not os.path.samestat(identity, current)):
            raise ValueError("Staging directory changed; refusing cleanup")
        shutil.rmtree(folder)


def add_arguments(parser):
    parser.add_argument("inventory", type=Path, help="Complete scene-sources --out JSON")
    parser.add_argument("models", type=Path, help="Map objectId, model or kind to GLB or editable page template")
    parser.add_argument("directory", type=Path, help="New project folder (parent must exist)")
    parser.add_argument("--designer", type=Path, help="Trusted designer for protected project models")
    parser.add_argument("--page-size", type=int, default=300)
    parser.add_argument("--triangle-budget", type=int, help="Maximum instanced triangles per page")
    parser.add_argument("--asset-mib", type=float, help="Maximum unique GLB MiB per page")
    parser.add_argument("--spacing", type=float, default=4, help="Grid pitch in metres for unplaced objects")
    parser.add_argument("--title", default="三维场景")


def load_model(root, name, metrics=None, designer=None, *, source=None):
    require(isinstance(name, str) and name and not Path(name).anchor, "Expected a relative model path")
    path = (root / name).resolve(strict=True)
    require(path.is_relative_to(root) and path.suffix.lower() == ".glb" and path.is_file(),
            "Model must be a GLB under the mapping directory")
    require(24 <= path.stat().st_size <= 128 * 1024 * 1024 + scene_native.OVERHEAD, "Invalid GLB size")
    data = path.read_bytes()
    if data.startswith(scene_native.PROTECTED):
        info = scene_native.protected_info(path, data, designer)
        if source is not None:
            source["digest"] = info.get("blenderSourceSha256")
        if metrics is not None:
            metrics.update(triangles=info["triangles"])
        return data
    doc = validate_glb(data)
    if source is not None and doc.get("scenes"):
        extras = doc["scenes"][0].get("extras")
        if isinstance(extras, dict):
            source["digest"] = extras.get("tn_source")
    if metrics is not None:
        costs = []
        for mesh in doc["meshes"]:
            triangles = 0
            for prim in mesh["primitives"]:
                accessor = prim["indices"] if "indices" in prim else prim["attributes"]["POSITION"]
                require(type(accessor) is int and 0 <= accessor < len(doc.get("accessors", [])),
                        "Cannot determine GLB complexity")
                count = doc["accessors"][accessor]["count"]
                require(type(count) is int and count >= 0, "Invalid GLB accessor count")
                mode = prim.get("mode", 4)
                triangles += count//3 if mode == 4 else max(0, count-2) if mode in (5, 6) else 0
            costs.append(triangles)
        indices = [n["mesh"] for n in doc["nodes"] if "mesh" in n]
        require(indices and all(type(i) is int and 0 <= i < len(costs) for i in indices),
                "Invalid mesh index in GLB nodes")
        metrics.update(triangles=sum(costs[i] for i in indices))
    return data


def validate_glb(data):
    require(24 <= len(data) <= 128 * 1024 * 1024, "Invalid GLB size")
    magic, version, size, length, kind = struct.unpack_from("<4sIII4s", data)
    require(magic == b"glTF" and version == 2 and size == len(data) and kind == b"JSON"
            and 0 < length <= size - 20 and length % 4 == 0, "Invalid GLB header")
    doc = json.loads(data[20:20+length])
    require(doc.get("asset", {}).get("version") == "2.0" and doc.get("nodes") and doc.get("meshes"),
            "Expected a renderable glTF 2 model")
    for key in ("images", "buffers"):
        require(all("uri" not in row or row["uri"].startswith("data:") for row in doc.get(key, [])),
                "Use a self-contained GLB")
    require(any("POSITION" in prim.get("attributes", {}) for mesh in doc["meshes"]
                for prim in mesh.get("primitives", [])), "GLB contains no geometry")
    if 20 + length < size:
        require(size >= 28 + length, "Truncated GLB binary header")
        binary, kind = struct.unpack_from("<I4s", data, 20 + length)
        require(kind == b"BIN\0" and binary % 4 == 0 and size == 28 + length + binary,
                "Invalid GLB binary chunk")
    return doc


def copy_blender_template(project, digest, instance, destination, *, job=False):
    require(isinstance(digest, str) and re.fullmatch("[a-f0-9]{64}", digest), "Invalid Blender source digest")
    path = project / "output.blend" if job else project / "blender" / (digest + ".blend")
    require(path.is_file() and path.resolve(strict=True) == path
            and 0 < path.stat().st_size <= 256 * 1024 * 1024, "Missing or invalid Blender source")
    output = destination / "blender" / (digest + ".blend")
    if job or not output.exists():
        output.parent.mkdir(exist_ok=True)
        checksum = hashlib.sha256()
        target = nullcontext() if output.exists() else output.open("xb")
        with path.open("rb") as src, target as dst:
            while block := src.read(1024 * 1024):
                checksum.update(block)
                if dst is not None:
                    require(dst.tell() + len(block) <= 256 * 1024 * 1024, "Blender source too large")
                    dst.write(block)
        require(checksum.hexdigest() == digest, "Blender source checksum mismatch")
    # Only carry the physical connections. Never copy routes or live bindings.
    process = instance.get("appearance", {}).get("process", {})
    if process.get("blenderPorts") is not True:
        return {}
    ports = process.get("ports")
    require(isinstance(ports, list) and 0 < len(ports) <= 32, "Invalid Blender ports")
    clean, names = [], set()
    for port in ports:
        name, dn = port["name"], port["dn"]
        normal = vector(port["n"], 3)
        require(isinstance(name, str) and name.strip() and name not in names
                and type(dn) is int and 1 <= dn <= 10000 and abs(math.hypot(*normal)-1) < .01,
                "Invalid Blender port")
        names.add(name)
        clean.append(dict(name=name, dn=dn, p=vector(port["p"], 3), n=normal))
    return dict(appearance=dict(process=dict(blenderPorts=True, ports=clean)))


def template(root, spec, metrics=None, designer=None, *, destination=None, placement=None):
    # Reuse editable geometry only. Signals, actions, permissions and scripts
    # are instance-specific and cannot be inherited from a source project.
    if isinstance(spec, str):
        return load_model(root, spec, metrics, designer), None
    if isinstance(spec, dict) and "blender" in spec:
        name = spec["blender"]
        require(set(spec) <= {"blender","review"} and isinstance(name, str) and name and not Path(name).anchor,
                "Use a relative Blender job directory")
        folder = (root / name).resolve(strict=True)
        require(folder.is_relative_to(root) and folder.is_dir(), "Blender job outside mapping directory")
        source = {}
        data = load_model(folder, "output.glb", metrics, designer, source=source)
        from scene_kit import job_ports
        ports = job_ports(folder, validate_glb(data))
        if "review" in spec:
            report = spec["review"]
            require(isinstance(report, str) and report and not Path(report).anchor, "Expected a relative review path")
            receipt = (root / report).resolve(strict=True)
            require(receipt.is_relative_to(root) and receipt.stat().st_size <= 4194304, "Invalid review path or size")
            review = json.loads(receipt.read_bytes())
            require(review["selected"] == hashlib.sha256(data).hexdigest(), "Use the reviewed winning Blender job")
            if review["selected"] == review["digest"]:
                require(not review["errors"], "Resolve Blender review errors before composition")
        process = dict(blenderPorts=True, ports=ports) if ports else {}
        placement.update(copy_blender_template(folder, source.get("digest"),
                         dict(appearance=dict(process=process)), destination, job=True))
        return data, None
    if isinstance(spec, dict) and "photo" in spec:
        require(set(spec) <= {"photo", "linked"} and type(spec.get("linked", False)) is bool
                and isinstance(spec["photo"], str) and not Path(spec["photo"]).anchor, "Invalid photo mapping")
        folder = (root / spec["photo"]).resolve(strict=True)
        require(folder.is_relative_to(root), "Photo asset must be within the mapping directory")
        data = load_model(folder, "model.glb", metrics, designer)
        def local(name):
            path = (folder / name).resolve(strict=True)
            require(path.parent == folder and path.stat().st_size <= MAX_BYTES, "Invalid photo asset file")
            return path.read_bytes()
        report = json.loads(local("recognition.json"))
        raw = local("parts.json")
        require(hashlib.sha256(data).hexdigest() == report["glbSha256"] and
                hashlib.sha256(raw).hexdigest() == report["partsSha256"], "Photo model or parts have changed")
        parts = json.loads(raw)
        require(isinstance(parts, dict) and list(parts) == report["partNames"] and parts, "Invalid photo parts")
        model = dict(source="generated", parts=parts)
        if spec.get("linked"):
            model["linked"] = "family_" + report["partsSha256"][:20]
        return data, model
    require(isinstance(spec, dict) and set(spec) <= {"page", "control", "owner", "linked"}
            and isinstance(spec.get("page"), str) and not Path(spec["page"]).anchor
            and type(spec.get("linked", False)) is bool, "Invalid template mapping")
    path = (root / spec["page"]).resolve(strict=True)
    project = path.parent.parent
    require(project.is_relative_to(root) and path.parent.name == "pages"
            and path.suffix == ".tui" and path.stat().st_size <= MAX_BYTES, "Invalid template page")
    page_doc = json.loads(path.read_text(encoding="utf-8-sig"))
    widgets = [w for w in page_doc["widgets"] if w["widgetType"] == "scene3d"
               and w["widgetId"] == spec["control"]]
    require(len(widgets) == 1, "Missing or ambiguous scene control")
    props = widgets[0]["props"]
    scene = props.get("scene3d", props)
    owner = spec["owner"]
    matches = [i for i in scene["instances"] if i["id"] == owner]
    require(len(matches) == 1, "Missing or ambiguous template object")
    reference = matches[0]["model"]
    require(re.fullmatch(r"assets/3d/[0-9a-f]{64}\.glb", reference), "Invalid template GLB reference")
    source = {}
    data = load_model(project, reference, metrics, designer, source=source)
    digest = scene_native.model_digest(data)
    require(Path(reference).stem == digest, "Template GLB checksum mismatch")
    if source.get("digest") is not None:
        require(destination is not None and placement is not None, "Use scene-compose for a Blender template")
        require(not spec.get("linked"), "Blender templates share source revisions, not linked part histories")
        placement.update(copy_blender_template(project, source["digest"], matches[0], destination))
        return data, None
    parts = scene.get("automation", {}).get("models", {}).get(owner, {}).get("parts")
    require(isinstance(parts, dict) and parts and all(isinstance(v, dict) for v in parts.values()),
            "Expected editable parts")
    model = dict(source="generated", parts=parts)
    if spec.get("linked"):
        model["linked"] = "family_" + hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:20]
    return data, model


def write_json(path, obj):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(obj, stream, ensure_ascii=False, allow_nan=False, indent=2)


def page(code, title, instances, previous, following):
    # Scene coordinates are Y up. Preserve surveyed positions, including negative axes.
    scene = dict(version=1, instances=instances, cutaway=False,
                 camera=dict(yaw=24, pitch=30, zoom=1, minZoom=.25, maxZoom=12))
    widgets = []

    def widget(kind, cid, props, x, y, w, h):
        widgets.append(dict(widgetType=kind, widgetId=cid, displayName=cid,
                            x=x, y=y, width=w, height=h, z=len(widgets),
                            visible=True, enabled=True, props=props))

    widget("scene3d", "scene3d1", {"scene3d": scene}, 0, 80, 1920, 1000)
    widget("label", "label1", dict(text=title, textAlign="left",
           textStyle=dict(family="Microsoft YaHei UI", size=24, color="#EAF4FF", bold=True)),
           28, 10, 1400, 60)
    for idx, (caption, target) in enumerate((("‹  " + previous[0], previous[1]),
                                              (following[0] + "  ›", following[1]))):
        if target:
            widget("button", "button" + str(idx+1), {
                "text": caption, "target.type": "page", "target.ref": target,
                "target.openMode": "replace", "themeType": "none",
                "backgroundColor": "#195387", "borderColor": "#407CB0", "borderWidth": 1,
                "textStyle": {"color": "#FFFFFF", "size": 18, "bold": True}},
                1452 + idx*230, 12, 215, 56)
    return dict(ui_code=code, displayName=title, backgroundColor="#102239",
                pageWidth=1920, pageHeight=1080, showTitle=False, widgets=widgets)


def run(args):
    require(1 <= args.page_size <= 512 and 0 < args.spacing <= 100000, "Invalid page size or spacing")
    target = args.directory.absolute()
    require(not target.exists() and not target.is_symlink() and target.parent.is_dir(),
            "Choose a new directory with an existing parent")
    require(not any(any(p.glob("*.tnp")) for p in target.resolve().parents), "Do not nest projects")
    require(max(args.inventory.stat().st_size, args.models.stat().st_size) <= MAX_BYTES, "Input too large")
    inventory = json.loads(args.inventory.read_text(encoding="utf-8-sig"))
    mapping = json.loads(args.models.read_text(encoding="utf-8-sig"))
    items = inventory["objects"]
    require(inventory["format"] == FORMAT and isinstance(items, list) and 0 < len(items) <= MAX_OBJECTS,
            "Use a nonempty scene-sources inventory")
    require(isinstance(mapping, dict), "Expected a JSON model map")
    require(len({item["objectId"] for item in items}) == len(items), "Duplicate scene object IDs")
    groups = defaultdict(list)
    missing = []
    for item in items:
        oid = item["objectId"]
        require(re.fullmatch(r"src_[a-f0-9]{20}", oid), "Invalid scene object ID")
        require("unseen" not in item.get("review", []), "Resolve unseen objects before composing a new project")
        if any("block" in ev for ev in item.get("evidence", [])):
            require(not {"duplicateIdentity", "multipleAreas"}.intersection(item.get("review", [])),
                    "Resolve ambiguous CAD ID before placement: " + oid)
            for field in ("position", "yaw"):
                require(field not in item.get("conflicts", {}) or field in item.get("manualFields", []),
                        "Resolve conflicting CAD " + field + " before placement: " + oid)
        key = next((v for v in (oid, item.get("model"), item.get("kind")) if v and v in mapping), None)
        if key is None:
            missing.append(oid)
        else:
            groups[item.get("area") or args.title].append((item, mapping[key]))
    if missing:
        return dict(success=False, error="missingModels", count=len(missing), objectIds=missing[:20])
    budget = args.triangle_budget
    cap = args.asset_mib
    require((budget is None or budget > 0) and (cap is None or 0 < cap <= 1048576), "Invalid page budget")
    partitions, costs = [], []
    refs, definitions, metrics, placements = {}, {}, {}, {}
    inferred = 0
    # A failed import must not expose a partially written .tnp to a project watcher.
    with staging(target.parent, ".scene-") as tmp:
        root = Path(tmp) / "project"
        assets = root / "assets/3d"
        assets.mkdir(parents=True)
        (root / "device").mkdir()
        (root / "pages").mkdir()
        # Resolve each mapping once. Count repeated geometry per placement but
        # resident asset bytes only once per distinct content hash on a page.
        for area, group in sorted(groups.items()):
            batch, unique = [], set()
            triangles = size = 0
            for item, spec in group:
                model = json.dumps(spec, sort_keys=True)
                if model not in refs:
                    cost, placements[model] = {}, {}
                    data, definitions[model] = template(args.models.resolve().parent, spec, cost if budget else None,
                                                       getattr(args, "designer", None), destination=root,
                                                       placement=placements[model])
                    path = assets / (scene_native.model_digest(data)+".glb")
                    if not path.exists():
                        path.write_bytes(data)
                    refs[model] = path.relative_to(root).as_posix()
                    metrics[model] = len(data), cost.get("triangles", 0)
                ref = refs[model]
                length, count = metrics[model]
                require((not budget or count <= budget) and (not cap or length <= cap*1048576),
                        "Single object exceeds page budget: " + item["objectId"])
                if (len(batch) == args.page_size or (budget and triangles+count > budget)
                        or (cap and ref not in unique and size+length > cap*1048576)):
                    partitions.append((area, batch))
                    costs.append((size, triangles))
                    batch, unique, triangles, size = [], set(), 0, 0
                if ref not in unique:
                    size += length
                    unique.add(ref)
                triangles += count
                batch.append((item, model))
            partitions.append((area, batch))
            costs.append((size, triangles))
        ids = ["home"] + [f"zone{i}" for i in range(2, len(partitions)+1)]
        for n, (area, group) in enumerate(partitions):
            instances = []
            models = {}
            known = [vector(row["position"], 3) for row, _ in group if "position" in row]
            origin = max((p[0] for p in known), default=-args.spacing) + args.spacing
            cols = math.ceil(math.sqrt(len(group)))
            placed = 0
            for item, model in group:
                if definitions[model]:
                    models[item["objectId"]] = definitions[model]
                if "position" in item:
                    pos = vector(item["position"], 3)
                else:
                    pos = [origin + (placed % cols)*args.spacing, 0, (placed // cols)*args.spacing]
                    inferred += 1
                    placed += 1
                label = item.get("name") or item.get("id") or item["objectId"]
                if item.get("quantity", 1) > 1:
                    label += " " + str(item["ordinal"])
                instances.append(dict(id=item["objectId"], label=label, model=refs[model],
                                      position=pos, labelVisible=len(group) <= 32, **placements[model]))
                if "yaw" in item:
                    instances[-1]["yaw"] = vector([item["yaw"]], 1)[0]
            title = f"{area}   /   {n+1} · {len(ids)}" if len(ids) > 1 else area
            doc = page(ids[n], title, instances, ("上一分区", ids[n-1] if n else None),
                       ("下一分区", ids[n+1] if n+1 < len(ids) else None))
            spec = json.loads(group[0][1]) if len(group) == 1 else None
            if isinstance(spec, dict) and "blender" in spec:
                # Single-machine review: leave the mechanism clear of redundant text.
                doc["widgets"][0]["props"]["scene3d"]["camera"]["zoom"] = 1.24
                if instances[0]["label"] == area:
                    instances[0]["labelVisible"] = False
            if models:
                doc["widgets"][0]["props"]["scene3d"]["automation"] = {"models": models}
            write_json(root / "pages" / (ids[n]+".tui"), doc)
            (root / "pages" / (ids[n]+".lua")).touch()
        starter = Path(__file__).resolve().parents[1] / "assets/starter/project.tnp"
        manifest = json.loads(starter.read_text(encoding="utf-8-sig"))
        manifest.update(projectId=str(uuid.uuid4()), name="Scene", displayName=args.title)
        manifest["paths"]["buildOutput"] = "build/Scene.xdp"
        write_json(root / "project.tnp", manifest)
        move_new_folder(root,target)
    return dict(success=True, project=str(target / "project.tnp"), objects=len(items), pages=len(ids),
                peakAssetBytes=max(s for s, _ in costs), peakTriangles=max(t for _, t in costs) if budget else None,
                resources=len(set(refs.values())), inferredPositions=inferred,
                blenderSources=sum(1 for _ in (target / "blender").glob("*.blend")),
                reviewCount=sum(bool(i.get("review")) for i in items), nativeVerified=False)
