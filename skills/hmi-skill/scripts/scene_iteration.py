"""One resumable step of a visual-model review. No network, model or script execution."""
import copy
import hashlib
import json
import math
from pathlib import Path
from types import SimpleNamespace

import scene_compose as compose
import scene_create
import scene_mechanical
import scene_parts
import scene_multiview
from scene_sources import require


def add_arguments(parser):
    scene_create.add_arguments(parser,automatic=False)
    parser.add_argument("--previous",type=Path,help="Previous iteration directory")
    parser.add_argument("--reply",type=Path,help="Visual decisions for the previous request.json")
    parser.add_argument("--finish",action="store_true",help="Publish selections into a new offline project")
    parser.add_argument("--check-only",action="store_true",help="Estimate geometry issues before rendering without creating a project")


def read(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size<=32*1024*1024,
            "Missing or oversized input: "+path.name)
    obj=json.loads(path.read_bytes())
    require(isinstance(obj,dict),"Expected JSON object: "+path.name)
    return obj


def signature(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True,allow_nan=False).encode()).hexdigest()


def sources(args):
    files=[args.table,args.observations,*args.photos]+([args.layout] if args.layout else [])
    require(all(p and p.is_file() for p in files),"Supply the table, original observations and all photographs")
    digests=[]
    for path in files:
        digest=hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda:stream.read(1024*1024),b""):
                digest.update(block)
        digests.append((path.name,digest.hexdigest()))
    return signature([args.title,args.layout_width,args.page_size,digests])


def geometry(main):
    return {key:copy.deepcopy(main[key]) for key in ("parts","profiles","links","materials") if key in main}


def regressions(candidate,retained):
    """Compare the same source crops and cameras. Old review cards may lack measurements."""
    reasons=[]
    for field in ("edgeDistance","primaryDistance","angleDistance"):
        if field in candidate and field in retained:
            tolerance=0 if field=="edgeDistance" else .05*retained[field]
            if candidate[field]>retained[field]+tolerance:
                reasons.append(field)
    a,b=candidate.get("check"),retained.get("check")
    if a and b:
        if a["groups"]>b["groups"]:
            reasons.append("groups")
        if abs(a["lowestYmm"])>abs(b["lowestYmm"])+3:
            reasons.append("lowestYmm")
        for field in ("portWarnings","openingWarnings"):
            if len(a.get(field,[]))>len(b.get(field,[])):
                reasons.append(field)
    return reasons


def selection(item,pick):
    issues=regressions(item["candidate"],item["retained"]) if "retained" in item else []
    selected="retained" if issues else pick
    return dict(pick=pick,selected=selected,mesh=item[selected].get("mesh"),regressions=issues)


def apply_review(state,reply,finish):
    objects=state["objects"]
    require(reply.get("ticket")==state["ticket"],"Reply is stale. Read the latest request.json")
    decisions=reply.get("objects")
    require(isinstance(decisions,dict) and set(decisions)==set(objects),"Review each equipment ID exactly once")
    winners={}
    changes={}
    for key,item in objects.items():
        row=decisions[key]
        allowed={"pick","photos","finding"} if finish else {"pick","photos","finding","parts","profiles","links","materials"}
        require(isinstance(row,dict) and not set(row)-allowed,"Unexpected review fields: "+key)
        pick=row.get("pick")
        require(pick in ("candidate","retained") and pick in item,"Select an available render: "+key)
        evidence=row.get("photos")
        require(isinstance(evidence,list) and evidence and all(s in item["photos"] for s in evidence)
                and isinstance(row.get("finding"),str) and 3<=len(row["finding"].strip())<=1200,
                "Explain the difference using actual source filenames: "+key)
        # The patch refers to the model's pick even when promotion is blocked.
        # Keep the champion intact while exploring the edited branch.
        winners[key]=item[selection(item,pick)["selected"]]
        original=item[pick]["geometry"]
        new=copy.deepcopy(original)
        for field in ("parts","profiles","materials"):
            patch=row.get(field,{})
            require(isinstance(patch,dict),"Use keyed geometry edits: "+key)
            for name,value in patch.items():
                if value is None:
                    require(name in new.get(field,{}),"Cannot remove missing field: "+name)
                    del new[field][name]
                else:
                    new.setdefault(field,{})[name]=value
        if "links" in row:
            new["links"]=row["links"]
        if new!=original and new!=winners[key]["geometry"]:
            changes[key]=new
    require(finish or changes,"No geometry changes. Finish or supply a real correction")
    return winners,changes


def merge(seed,winners,changes):
    """Only authored geometry is mutable. Regions, IDs, cameras and layout come from the seed."""
    merged=copy.deepcopy(seed)
    found=set()
    for photo in merged["images"]:
        for obj in photo["objects"]:
            if "parts" not in obj:
                continue
            key=obj.get("id")
            require(key in winners and key not in found,"Missing or repeated freeform ID: "+str(key))
            found.add(key)
            for field in ("parts","profiles","links","materials"):
                obj.pop(field,None)
            obj.update(changes.get(key,winners[key]["geometry"]))
    require(found==set(winners),"Observation masters changed")
    for key in found:
        views=[dict(o,image=pic["image"]) for pic in merged["images"] for o in pic["objects"]
               if o.get("id")==key and o.get("assembly")=="freeform"]
        scene_parts.validate(views)
    return merged


def bounds(part):
    """World-space bounds for generated primitives, or the swept pipe itself."""
    position=part["position"]
    if part["shape"]=="mesh":
        return [(x+min(axis),x+max(axis)) for x,axis in zip(position,zip(*part["vertices"]))]
    size=list(part["size"])
    for angle,(a,b) in zip(part.get("rotation",()),((1,2),(2,0),(0,1))):
        c,s=abs(math.cos(math.radians(angle))),abs(math.sin(math.radians(angle)))
        size[a],size[b]=c*size[a]+s*size[b],s*size[a]+c*size[b]
    return [(x-d*.5,x+d*.5) for x,d in zip(position,size)]


def opening_warnings(parts,boxes,master):
    """Flag solid primitives covering the central area of a lip, not small fittings."""
    for key,row in master["parts"].items():
        kind=row[0]
        if kind not in scene_mechanical.OPEN | scene_mechanical.THROUGH:
            continue
        shell=parts[key+"__shell"]
        axis=0 if kind.endswith("X") else 2 if kind.endswith("Z") else 1
        pos,size=shell["position"],shell["size"]
        across=[i for i in range(3) if i!=axis]
        for end in ([0,-1] if kind in scene_mechanical.THROUGH else [-1]):
            section=master["profiles"][key][end]
            level=pos[axis]+size[axis]*(section[0]/100-.5)
            # Independent landmark fitting can move an apparent rim just
            # inside the shell. Inspect the first tenth of the bore as well.
            inside=level+size[axis]*(.1 if end==0 else -.1)
            centers=section[3:] or (50,50)
            for name,box in boxes.items():
                if parts[name]["shape"] not in ("box","cylinder"):
                    continue
                if box[axis][0]>max(level,inside)+.003 or box[axis][1]<min(level,inside)-.003:
                    continue
                for i,offset,d in zip(across,centers,section[1:3]):
                    mid=pos[i]+size[i]*(offset/100-.5)
                    half=size[i]*d*.0025
                    if box[i][0]>mid-half or box[i][1]<mid+half:
                        break
                else:
                    yield dict(part=key,end=section[0],possibleCover=name)


def hidden_landmarks(parts,boxes,master):
    """Only warn on marked, near-frontal landmarks behind an opaque box."""
    if master.get("view")!="front" or any(abs(v)>5 for v in master.get("camera",[0,0])):
        return
    groups={}
    blockers=[]
    for name,part in parts.items():
        key=name.rsplit("__",1)[0]
        if key in master["regions"]:
            groups.setdefault(key,[]).append(boxes[name])
        if part["shape"]=="box" and not any(part.get("rotation",())):
            blockers.append((key,boxes[name]))
    for key,group in groups.items():
        span=[(min(p[0] for p in axis),max(p[1] for p in axis)) for axis in zip(*group)]
        for owner,box in blockers:
            if owner==key or box[2][1]<=span[2][1]+.003:
                continue
            cover=[max(0,min(hi,b)-max(lo,a))/max(hi-lo,1e-9)
                   for (lo,hi),(a,b) in zip(span[:2],box[:2])]
            if min(cover)>=.88:
                if math.prod(b-a for a,b in box[:2])>math.prod(b-a for a,b in span[:2]):
                    yield dict(part=key,possibleCover=owner)
                    break
                continue
            # A narrow obstruction across the middle can hide the continuity
            # of an otherwise visible rail or shaft. Ask the model who is in front.
            if max(cover)>=.95 and min(cover)>=.16 and all(
                    a<.5*(lo+hi)<b for (lo,hi),(a,b) in zip(span[:2],box[:2])):
                yield dict(part=key,possibleCover=owner,partial=True,
                           frontOffsetMm=round((box[2][1]-span[2][1])*1000,1))
                break


def assembly_check(parts,master=None):
    """Conservative separation evidence. Never join intentionally separate bodies."""
    boxes={name:bounds(p) for name,p in parts.items()}
    def gap(a,b):
        return math.hypot(*(max(0,x-v,u-y) for (x,y),(u,v) in zip(boxes[a],boxes[b])))
    clusters=[]
    for name in sorted(boxes):
        group={name}
        for i in range(len(clusters)-1,-1,-1):
            if any(gap(name,k)<=.003 for k in clusters[i]):
                group.update(clusters.pop(i))
        clusters.append(group)
    clusters.sort(key=len,reverse=True)
    gaps=[]
    for group in clusters[1:9]:
        distance,a,b=min((gap(a,b),a,b) for a in group for b in boxes if b not in group)
        gaps.append(dict(part=a,nearest=b,gapMm=round(distance*1000,1)))
    result=dict(lowestYmm=round(min(box[1][0] for box in boxes.values())*1000,1),
                groups=len(clusters),separations=gaps)
    if master:
        hidden=list(hidden_landmarks(parts,boxes,master))
        if hidden:
            result["hiddenLandmarks"]=hidden[:8]
        issues=scene_mechanical.port_warnings(parts,master.get("links",[]))
        if issues:
            result["portWarnings"]=issues
        covers=list(opening_warnings(parts,boxes,master))
        if covers:
            result["openingWarnings"]=covers[:8]
    return result


def card(folder,project,result,prior,winners):
    objects={}
    for index,obj in enumerate(result["objects"]):
        key=obj["id"]
        require(key and key not in objects and obj.get("fit"),"Use unique freeform equipment IDs with photos")
        fit=obj["fit"]
        view=next(v for v in obj["views"] if v.get("parts"))
        item=dict(photos=[v["image"] for v in obj["views"]],primary=fit["reference"],camera=fit["camera"])
        if fit.get("angleReference"):
            item.update(second=fit["angleReference"],secondCamera=fit["angleCamera"])
        paths=["best.png"]+(["angle.png"] if "second" in item else [])
        if "inspectionCamera" in fit:
            item["inspectionCamera"]=fit["inspectionCamera"]
            paths.append("depth.png")
        choice=fit["history"][fit["selected"]]
        item["candidate"]=dict(geometry=geometry(view),mesh=choice["meshSha256"],frames=[],
                               check=assembly_check(scene_multiview.build(obj["views"],obj["dimensions"]),view))
        metrics=("edgeDistance","primaryDistance","angleDistance")
        item["candidate"].update({k:choice[k] for k in metrics if k in choice})
        def save(kind,n,data):
            name=f"{index}-{kind}-{n}.png"
            (folder/name).write_bytes(data)
            item[kind]["frames"].append(name)
        for n,path in enumerate(paths):
            save("candidate",n,(project/fit["directory"]/path).read_bytes())
        if key in winners and winners[key]["mesh"]!=choice["meshSha256"]:
            prev=winners[key]
            item["retained"]=dict(geometry=prev["geometry"],mesh=prev["mesh"],frames=[])
            item["retained"].update({k:prev[k] for k in (*metrics,"check") if k in prev})
            item["regressions"]=regressions(item["candidate"],prev)
            for n,name in enumerate(prev["frames"]):
                require(isinstance(name,str) and Path(name).name==name and name.endswith(".png")
                        and ":" not in name,"Invalid review frame")
                src=prior/name
                require(src.resolve().parent==prior.resolve() and not src.is_symlink()
                        and src.stat().st_size<=16*1024*1024,"Invalid frame source")
                save("retained",n,src.read_bytes())
        objects[key]=item
    return objects


def run(args):
    require(args.observations and not args.prior_review and not args.refine_rounds,
            "Use --observations with the original seed, not --refine-rounds or --prior-review")
    require(bool(args.previous)==bool(args.reply) and (args.previous or not args.finish),
            "Pair --previous with --reply before finishing")
    target=args.directory.absolute()
    require(target.parent.is_dir() and not target.exists() and not target.is_symlink()
            and not any(any(p.glob("*.tnp")) for p in target.resolve().parents),
            "Choose an unused directory outside all projects")
    source=sources(args)
    seed=read(args.observations)
    winners={}
    number=0
    with compose.staging(target.parent,".iteration-") as work:
        root=work/"export"
        root.mkdir()
        if args.previous:
            state=read(args.previous/"request.json")
            ticket=state.pop("ticket",None)
            require(ticket==signature(state)[:16] and state["source"]==source,
                    "Review or source changed. Resume from the unmodified inputs")
            state["ticket"]=ticket
            number=state["round"]+1
            require(number<=4 or args.finish,"Review limit reached. Use --finish")
            reply=read(args.reply)
            winners,changes=apply_review(state,reply,args.finish)
            seed=merge(seed,winners,changes)
            compose.write_json(root/"decision.json",reply)
            compose.write_json(root/"selection.json",{
                k:selection(item,reply["objects"][k]["pick"]) for k,item in state["objects"].items()})
        observations=root/"observations.json"
        compose.write_json(observations,seed)
        project=root/"project"
        options=SimpleNamespace(**vars(args))
        options.directory,options.observations=project,observations
        options.refine_rounds=0 if args.finish else 1
        options.inspect_depth=True
        options.assembly_check=assembly_check
        options.fit_guard=regressions
        # Keep the renderer scratch tree beside this transaction. Stacking
        # two staging directories pushes hashed GLBs over Windows MAX_PATH.
        summary=scene_create.run(options,staging_parent=target.parent)
        if getattr(args,"check_only",False):
            return summary
        require(not summary["unusedPhotos"] and not summary["placeholders"],
                "Check unmatched photos or equipment")
        result=read(project/"scene-review.json")
        require(not any("provisionalPlanOrder" in o["review"] for o in result["objects"]),
                "Identify each layout rectangle by ID. Do not infer order from rows")
        if args.finish:
            actual={}
            checks={}
            masters={o["objectId"]:next(v for v in o["views"] if v.get("parts"))
                     for o in result["objects"]}
            for file in (project/"pages").glob("*.tui"):
                scene=read(file)["widgets"][0]["props"]["scene3d"]
                for item in scene["instances"]:
                    actual[item["id"]]=hashlib.sha256((project/item["model"]).read_bytes()).hexdigest()
                    if item["id"]!="site_base":
                        checks[item["id"]]=assembly_check(scene["automation"]["models"][item["id"]]["parts"],
                                                          masters[item["id"]])
            for obj in result["objects"]:
                require(actual[obj["objectId"]]==winners[obj["id"]]["mesh"],"Selected geometry drift: "+obj["id"])
            compose.write_json(root/"assembly-check.json",{o["id"]:checks[o["objectId"]] for o in result["objects"]})
        else:
            state=dict(round=number,source=source,objects=card(root,project,result,args.previous,winners))
            state["ticket"]=signature(state)[:16]
            compose.write_json(root/"request.json",state)
        require(sources(args)==source,"Inputs changed while rendering")
        require(not target.exists() and not target.is_symlink(),"Destination already exists")
        compose.move_new_folder(root,target)
    return dict(success=True,round=number,objects=summary["objects"],project=str(target/"project/project.tnp"),
                next="done" if args.finish else "review",request=None if args.finish else str(target/"request.json"))
