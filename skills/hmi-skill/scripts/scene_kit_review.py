"""Check Blender job outputs and compare revisions without mutating an assembly."""
import base64
import hashlib
import json
import math
from pathlib import Path
import subprocess

from scene_compose import load_model, validate_glb, staging, move_new_folder
from scene_kit import job_ports
from scene_sources import require


def add_arguments(parser):
    parser.add_argument("job", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--blender", type=Path, required=True)
    parser.add_argument("--before", type=Path, help="Previous review.json for this owner")
    parser.add_argument("--front", type=Path, help="Comparable front photo on plain or transparent background")
    parser.add_argument("--designer", type=Path)
    parser.add_argument("--expect", action="append", default=[], help="Required node, repeatable")
    parser.add_argument("--triangles", type=int, help="Max instanced triangles")


def reference(path, designer):
    if not path:
        return None
    import scene_native
    from scene_photo import segment
    require(0 < path.stat().st_size <= 32*1024*1024, "Expected a photo up to 32 MiB")
    data = path.read_bytes()
    img = segment(scene_native.invoke(designer, mode="photo", data=base64.b64encode(data).decode()))
    require(not img["flags"], "Use an unclipped isolated front image: "+str(img["flags"]))
    w, h = img["w"], img["h"]
    return dict(sha256=hashlib.sha256(data).hexdigest(), aspect=w/h,
                mask=[sum(1<<x for x in range(96) if img["pixels"][int((y+.5)*h/96)*w+int((x+.5)*w/96)] is not None)
                      for y in range(96)])


def similarity(front, photo):
    masks = list(zip(front["mask"], photo["mask"]))
    union = sum((a|b).bit_count() for a,b in masks)
    overlap = sum((a&b).bit_count() for a,b in masks)
    return round(overlap/max(1,union)*math.exp(-abs(math.log(front["aspect"]/photo["aspect"]))),4)


def decision(report, before):
    reasons = list(report["errors"])
    if not before:
        hidden = set(report["required"]).intersection(report["unseen"])
        return "review" if reasons or report["detached"] or hidden else "inspect", reasons
    require(report["reference"]==before["reference"], "Keep the same reference for both jobs")
    old = {p["name"]: p for p in before["ports"]}
    new = {p["name"]: p for p in report["ports"]}
    if old.keys() != new.keys() or any(
            old[k]["dn"] != new[k]["dn"] or
            any(math.dist(old[k][field], new[k][field]) > 1e-4 for field in ("p", "n"))
            for k in old):
        reasons.append("portChange")
    if set(before["required"]) - set(report["names"]):
        reasons.append("lostRequiredNode")
    if report["reference"] and report["silhouette"] < before["silhouette"]:
        reasons.append("frontMismatch")
    if report["detached"] and len(report["detached"])>len(before["detached"]):
        reasons.append("moreDetached")
    if set(report["unseen"]).intersection(report["required"])-set(before["unseen"]):
        reasons.append("hiddenRequiredNode")
    if reasons:
        return "retain", reasons
    improvement = (len(report["detached"])<len(before["detached"]) or
                   bool(set(before["unseen"]).intersection(before["required"])-set(report["unseen"])) or
                   report["silhouette"]>before["silhouette"] or bool(before["errors"]))
    return ("candidate" if improvement else "retain"), []


def run(args):
    folder = args.job.resolve(strict=True)
    dest = args.out.absolute()
    require(not dest.exists() and not dest.is_symlink() and dest.parent.is_dir(),"Choose a new review folder")
    require(args.blender.is_file(),"Use a trusted local Blender executable")
    photo = reference(args.front,args.designer)
    before = json.loads(args.before.read_bytes()) if args.before else None
    if before:
        require(before.get("selected", before["digest"]) == before["digest"],
                "Compare with the retained job's own review, not a rejected candidate")
    metrics, source = {}, {}
    data = load_model(folder,"output.glb",metrics,source=source)
    doc = validate_glb(data)
    ports = job_ports(folder,doc)
    blend = folder/"output.blend"
    require(blend.resolve(strict=True)==blend and 0<blend.stat().st_size<=256*1024*1024 and
            hashlib.sha256(blend.read_bytes()).hexdigest()==source.get("digest"),"Missing or changed source")
    names = sorted(n["name"] for n in doc["nodes"] if "name" in n)
    required = sorted(set(args.expect).union(before["required"] if before else []))
    errors = ["missing:"+req for req in required if req not in names]
    limit = args.triangles if args.triangles is not None else (before or {}).get("triangleLimit")
    if limit is not None and metrics["triangles"]>limit:
        errors.append("triangleBudget")
    for warning in json.loads((folder/"result.json").read_bytes())["geometryWarnings"]:
        errors.append(warning["kind"]+":"+str(warning["parts"]))
    with staging(dest.parent,"tn-inspect-") as root:
        stage = root / "review"
        stage.mkdir()
        (stage/"model.glb").write_bytes(data)
        with (stage/"render.log").open("wb") as log:
            result = subprocess.run([args.blender.resolve(),"-b","--factory-startup","--disable-autoexec",
                    "--python-exit-code","3","--python",Path(__file__).with_name("blender_inspect.py").resolve(),
                    "--",stage.resolve()],cwd=stage,stdout=log,stderr=subprocess.STDOUT,
                    timeout=120,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        require(result.returncode==0,"Blender inspection failed: "+(stage/"render.log").read_text("utf8",errors="replace")[-380:])
        geometry = json.loads((stage/"geometry.json").read_bytes())
        if abs(geometry["floor"])>.005:
            errors.append("checkBasePlane")
        views = geometry["views"]
        require(all((stage/(v+".png")).stat().st_size>500 for v in ("front","side","iso","top")), "Missing view")
        report = dict(names=names, required=required, ports=ports, triangles=metrics["triangles"], triangleLimit=limit,
                      digest=hashlib.sha256(data).hexdigest(), size=geometry["size"], errors=errors,
                      reference=photo["sha256"] if photo else None,
                      silhouette=similarity(views["front"],photo) if photo else 0,
                      detached=geometry["detached"],gaps=geometry["gaps"],unseen=geometry["unseen"])
        pick, reasons = decision(report,before)
        selected = before["digest"] if pick == "retain" else report["digest"]
        report.update(recommend=pick,reasons=reasons,previous=before["digest"] if before else None,
                      selected=selected)
        (stage/"review.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),"utf8")
        (stage/"model.glb").unlink()
        move_new_folder(stage,dest)
    return dict(success=True,review=str(dest/"review.json"),recommend=pick,reasons=reasons[:10],
                triangles=metrics["triangles"],gaps=report["gaps"][:6],detachedCount=len(report["detached"]),
                unseen=report["unseen"][:12],silhouette=report["silhouette"] if photo else None)
