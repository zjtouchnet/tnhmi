"""Generate an offline editable project in a fresh directory. No input is executed."""
import base64
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
from types import SimpleNamespace

import scene_compose as compose
import scene_multiview as multi
import scene_photo as photo
import scene_sources as sources
from scene_native import invoke, PROTECTED, model_digest
from scene_sources import require


def add_arguments(parser, *, automatic=True):
    if automatic:
        parser.add_argument("--reconstruct",action="store_true",
                            help="Prefer matched assets, then local depth fusion and bounded native comparison")
        parser.add_argument("--components",action="store_true",help="Group sparse-view mechanical parts for independent editing")
        parser.add_argument("--closed-top",nargs=3,metavar=("ID","START","END"),action="append",
                            help="Infer a closed Survey roof only within a confirmed long-axis interval (0..1)")
        parser.add_argument("--scan",type=Path,action="append",default=[],
                            help="Overlapping orbit photo folder named by ID/model. Local COLMAP, repeatable.")
        parser.add_argument("--asset",type=Path,action="append",default=[],
                            help="Local self-contained GLB or binary STL (mm, Z up), named by ID/model. Repeatable.")
    parser.add_argument("directory", type=Path)
    parser.add_argument("table", type=Path, help="XLSX or CSV equipment list")
    parser.add_argument("photos", nargs="*", type=Path)
    parser.add_argument("--layout", type=Path, help="Top-down image with separated equipment footprints")
    parser.add_argument("--layout-width", type=float, help="Full plan width in metres")
    parser.add_argument("--observations", type=Path, help="Optional scene-sources visual observations from the agent")
    parser.add_argument("--title", default="三维场景")
    parser.add_argument("--page-size", type=int, default=150)
    parser.add_argument("--clearance-m",type=float,help="Minimum gap between estimated grid footprints, in metres")
    parser.add_argument("--designer", type=Path)
    parser.add_argument("--refine-rounds",type=int,choices=range(5),default=0,
                        help="Native render and photo registration passes per freeform model")
    parser.add_argument("--prior-review",type=Path,help="Compare a revised decomposition against a prior scene-review.json")


def markers(data):
    """Locate isolated filled or outlined footprints, without guessing OCR text."""
    w,h=data["width"],data["height"]
    raw=base64.b64decode(data["rgba"],validate=True)
    require(0<w<=768 and 0<h<=768 and len(raw)==4*w*h,"Invalid plan raster")
    pixels=[raw[i:i+4] for i in range(0,len(raw),4)]
    bg=photo.rgb([p[:3] for p in pixels[::max(1,len(pixels)//4096)]])
    mask=[1 if p[3]>127 and max(abs(a-b) for a,b in zip(p,bg))>48 else None for p in pixels]
    boxes=[]
    for group in photo.regions(mask,w):
        l,t,r,b=photo.bounds(group,w)
        area=(r-l)*(b-t)
        if min(r-l,b-t)<max(7,min(w,h)*.025) or not .0015*w*h<=area<=.65*w*h:
            continue
        # Require sustained evidence on each side, rejecting lettering and lines.
        edges=[set() for _ in range(4)]
        for i in group:
            x,y=i%w,i//w
            for j,d in enumerate((x-l,r-1-x,y-t,b-1-y)):
                if d<2:
                    edges[j].add(y if j<2 else x)
        if min(len(e)/(b-t if j<2 else r-l) for j,e in enumerate(edges))>=.7:
            boxes.append((l,t,r,b))
    # Ignore frames around multiple markers and smaller nested decoration.
    if len(boxes)>512:
        return []
    def contains(a,b):
        return a!=b and a[0]<=b[0] and a[1]<=b[1] and a[2]>=b[2] and a[3]>=b[3]
    boxes=[a for a in boxes if sum(contains(a,b) for b in boxes)<2]
    remaining=[a for a in boxes if not any(contains(b,a) for b in boxes)]
    centers=[]
    while remaining:
        top=min(a[1] for a in remaining)
        row=[a for a in remaining if a[1]-top<max(3,(a[3]-a[1])*.5)]
        for l,t,r,b in sorted(row):
            remaining.remove((l,t,r,b))
            centers.append(((l+r)/2/w,(t+b)/2/h))
    return centers


def key(s):
    return re.sub(r"[\s_-]+","",s.casefold())


def index_catalog(rows):
    codes, titles, tags = {}, defaultdict(set), defaultdict(set)
    for code, zh, en, terms in rows:
        codes[code.casefold()]=code
        for title in (zh,en):
            titles[key(title)].add(code)
        for term in terms.split():
            tags[key(term)].add(code)
    return codes,titles,tags


def catalog_match(item, catalog):
    for attr in ("model","name","kind"):
        term=key(item.get(attr,""))
        if not term:
            continue
        code=catalog[0].get(item[attr].casefold())
        if code:
            return code
        for index in catalog[1:]:
            found=index.get(term,())
            if len(found)==1:
                return next(iter(found))


def extra(item,*names):
    for ev in item["evidence"]:
        for k in names:
            value=ev.get("extra",{}).get(k)
            if value is not None:
                return str(value).strip()


def footprint_pitch(items, clearance, warnings):
    """Use a conservative rotated envelope. Never move fixed survey or plan coordinates."""
    if clearance is None:
        return 5
    require(math.isfinite(clearance) and 0<=clearance<=1000,"Invalid clearance in metres")
    pitch=0
    missing=0
    for item in items:
        w=extra(item,"widthM","宽度米")
        d=extra(item,"depthM","厚度米")
        yaw=float(extra(item,"yawDeg","朝向角度") or 0)
        require(math.isfinite(yaw) and -360<=yaw<=360,"Invalid yaw")
        if not w or not d:
            missing+=1
        w,d=float(w or 5),float(d or 5)
        require(0<w<=1000 and 0<d<=1000,"Invalid equipment footprint")
        c,t=abs(math.cos(math.radians(yaw))),abs(math.sin(math.radians(yaw)))
        pitch=max(pitch,c*w+t*d,t*w+c*d)
    if missing:
        warnings.append(f"estimatedFootprints:{missing}")
    return max(5,pitch+clearance)


def locate(items, args, warnings):
    if not args.layout:
        return
    require(args.layout.stat().st_size<=32*1024*1024,"Layout exceeds 32 MiB")
    data=invoke(args.designer, mode="photo", data=base64.b64encode(args.layout.read_bytes()).decode())
    centers=markers(data)
    width=args.layout_width if args.layout_width is not None else max(12,6*math.ceil(math.sqrt(len(items))))
    require(0<width<=100000,"Invalid plan width")
    height=width*data["height"]/data["width"]
    if all("position" in obj for obj in items):
        return
    # Prefer labelled, normalized plan annotations over anonymous footprints.
    for obj in items:
        if "position" in obj or obj["ordinal"]>1:
            continue
        for ev in obj["evidence"]:
            if ev.get("image","").casefold()!=args.layout.name.casefold() or "box" not in ev:
                continue
            l,t,r,b=ev["box"]
            require(0<=l<r<=1 and 0<=t<b<=1,"Use normalized layout boxes")
            matches=[(x,y) for x,y in centers if l<=x<=r and t<=y<=b]
            u,v=matches[0] if len(matches)==1 else ((l+r)/2,(t+b)/2)
            obj["position"]=[width*u,0,height*v]
            obj["review"].append("planMarkerCenter" if len(matches)==1 else "planBoxCenter")
            break
    if args.layout_width is None:
        warnings.append("assumedPlanScale")
    if all("position" in obj for obj in items):
        return
    if len(centers)!=len(items) or any("position" in obj for obj in items):
        warnings.append(f"unassignedPlanMarkers:{len(centers)}")
        return
    for obj,(u,v) in zip(items,centers):
        obj["position"]=[round(u*width,5),0,round(v*height,5)]
        obj["review"].append("provisionalPlanOrder")


def model_key(item, photos, catalog, automatic=False, components=False):
    requested=extra(item,"galleryCode","图库编号")
    if requested:
        code=catalog[0].get(requested.casefold())
        require(code,"Unknown gallery code: "+requested)
        return "gallery",code
    explicit=extra(item,"photo","照片","图片")
    if explicit and explicit.casefold() in photos:
        return "photo",explicit.casefold()
    if explicit:
        item["review"].append("missingPhoto")
    if not extra(item,"sidePhoto","侧面照"):
        size=assembly_dimensions(item,"freeform") if components and any(
            ev.get("extra",{}).get("assembly")=="freeform" for ev in item["evidence"]) else None
        views=multi.observations(item,photos,size)
        if views:
            return "multiview",views
    annotated=[ev["image"].casefold() for ev in item["evidence"]
               if "box" in ev and ev.get("image","").casefold() in photos]
    if len(annotated)==1:
        return "photo",annotated[0]
    if annotated:
        item["review"].append("multiplePhotoViews")
    if automatic:
        for attr in ("id","model"):
            stem=(item.get(attr) or "").casefold()
            if not stem:
                continue
            match=[k for k in photos if Path(k).stem in (stem,stem+"_front")]
            if match:
                require(len(match)==1,"Ambiguous front photo: "+stem)
                return "photo",match[0]
    tag=catalog_match(item,catalog)
    if tag:
        return "gallery",tag
    for attr in ("id","model","name"):
        term=item.get(attr,"").casefold()
        if not term:
            continue
        found=[k for k in photos if Path(k).stem==term]
        if len(found)==1:
            return "photo",found[0]
    return "placeholder",""


def assembly_dimensions(item,code):
    sizes=[extra(item,k+"M",alias) for k,alias in
           (("width","宽度米"),("height","高度米"),("depth","厚度米"))]
    if not all(sizes):
        item["review"].append("assumedDimensions")
    base=multi.SIZES[code]
    scale=float(sizes[0])/base[0] if sizes[0] else 1
    dimensions=tuple(float(v) if v else d*scale for v,d in zip(sizes,base))
    require(all(.001<=n<=1000 for n in dimensions),"Invalid assembly dimensions")
    return dimensions


def iteration_inputs(items,photos,inspect=None):
    # Validate all visual proposals before paying for native renders of earlier
    # objects. Port positions depend on landmarks and dimensions, never colour.
    prepared={}
    for item in items:
        try:
            views=multi.observations(item,photos)
            require(views and views[0]["assembly"]=="freeform","Expected freeform assembly")
            size=assembly_dimensions(item,"freeform")
            if inspect or any(v.get("links") for v in views):
                parts=multi.build([dict(v,colors={k:[128]*3 for k in v["regions"]}) for v in views],size)
                if inspect:
                    inspect(item["id"],parts,next(v for v in views if v.get("parts")))
            prepared[item["objectId"]]=(views,size)
        except ValueError as exc:
            raise ValueError(f"{item['id']}: {exc}") from exc
    return prepared


def model_bytes(result):
    if "protectedGlb" in result:
        data=base64.b64decode(result["protectedGlb"],validate=True)
        require(data.startswith(PROTECTED),"Invalid protected model")
        return data
    # Earlier designers use the original raw protocol.
    data=base64.b64decode(result["glb"],validate=True)
    compose.validate_glb(data)
    return data


def mesh(designer, parts, protect=False):
    return model_bytes(invoke(designer,mode="mesh",parts=parts,protect=protect))


def make_model(args,path,selection,photos,prior=None):
    if selection[0]=="asset":
        import scene_reconstruction
        file=selection[1]
        if file.suffix.lower()==".glb":
            data=compose.load_model(file.parent.resolve(strict=True),file.name)
            path=path.with_suffix(".glb")
            path.write_bytes(data)
            return path.name,["externalMesh"]
        parts=scene_reconstruction.read_stl(file)
        photo.write_asset(path,parts,mesh(args.designer,parts))
        return {"photo":path.name},["cadMillimetresZup"]
    if selection[0]=="multiview":
        _,dimensions,observations=selection[:3]
        views=multi.fuse(args.designer,photos,json.loads(observations))
        if views[0]["assembly"]=="freeform" and getattr(args,"refine_rounds",0):
            import scene_refine
            folder=path.parent/"checks"/path.name
            folder.parent.mkdir(exist_ok=True)
            views,parts,glb,info=scene_refine.refine(args.designer,folder,views,dimensions,photos,
                                                    mesh,args.refine_rounds,prior,
                                                    inspect_depth=getattr(args,"inspect_depth",False),
                                                    guard=getattr(args,"fit_guard",None),
                                                    inspect=getattr(args,"assembly_check",None),
                                                    engine=getattr(args,"engine",None),
                                                    components=getattr(args,"components",False))
            info["directory"]="scene-check/"+path.name
            photo.write_asset(path,parts,glb)
            issues=["estimatedAssembly"]
            fallback=info.get("reconstruction",{}).get("fallback")
            if fallback:
                issues.append(fallback)
            return {"photo":path.name},issues,views,info
        parts=multi.build(views,dimensions)
        photo.write_asset(path,parts,mesh(args.designer,parts))
        return {"photo":path.name},["estimatedAssembly"],views
    origin,code,crop,width,depth,side,features=selection
    if origin=="photo":
        result=photo.run(SimpleNamespace(designer=args.designer,front=photos[code],side=photos.get(side),
                         width=width,depth=depth,crop=crop,directory=path,features=json.loads(features),
                         engine=getattr(args,"engine",None)))
        if "reconstruction" in result:
            return {"photo":path.name},result["review"],result["views"],dict(reconstruction=result["reconstruction"])
        return {"photo":path.name},result["review"]
    if origin=="gallery":
        result=invoke(args.designer,mode="gallery",code=code,protect=True)
        if "protectedGlb" in result or "glb" in result:
            glb=model_bytes(result)
            path=path.with_suffix(".glb")
            path.write_bytes(glb)
            return path.name,[]
        parts=result["parts"]
    else:
        parts={"Pending":dict(shape="box",size=[1,.65,1],position=[0,.325,0],color="#F2A138")}
    photo.write_asset(path,parts,mesh(args.designer,parts,protect=True))
    return {"photo":path.name},(["missingModel"] if origin=="placeholder" else [])


def add_ground(project,designer,objects):
    by_id={obj["objectId"]:obj for obj in objects}
    floors={}
    for path in sorted((project/"pages").glob("*.tui")):
        page=json.loads(path.read_bytes())
        scene=page["widgets"][0]["props"]["scene3d"]
        items=scene["instances"]
        for item in items:
            obj=by_id[item["id"]]
            if obj.get("id") and obj["id"]!=item["label"]:
                item["label"]=obj["id"]+" "+item["label"]
            for field,alias in (("width","宽度米"),("depth","厚度米"),("yaw","朝向角度")):
                val=extra(obj,field+("Deg" if field=="yaw" else "M"),alias)
                if val is not None:
                    number=float(val)
                    require(math.isfinite(number) and (-360<=number<=360 if field=="yaw" else 0<number<=1000),
                            "Invalid "+field)
                    item[field]=number
        xs,_,zs=zip(*(i["position"] for i in items))
        industrial=any("estimatedAssembly" in by_id[i["id"]]["review"]
                       or "checkCaptureOrientation" in by_id[i["id"]]["review"] for i in items)
        margin=max(max(i.get("width",0),i.get("depth",0)) for i in items)
        margin=max(.7,margin*2) if all(i.get("width") for i in items) else 6
        dx,dz=max(xs)-min(xs)+margin,max(zs)-min(zs)+margin
        if industrial and all(i.get("width") and i.get("depth") for i in items):
            xs,zs=[],[]
            for i in items:
                angle=math.radians(i.get("yaw",0))
                c,s=abs(math.cos(angle)),abs(math.sin(angle))
                x,_,z=i["position"]
                for sign in (-.5,.5):
                    xs.append(x+sign*(c*i["width"]+s*i["depth"]))
                    zs.append(z+sign*(s*i["width"]+c*i["depth"]))
            dx,dz=max(xs)-min(xs)+1.8,max(zs)-min(zs)+1.8
        if max(dx,dz)>10000:
            continue
        edge=min(.22,margin*.12)
        parts={"Floor":dict(shape="box",position=[0,-.06,0],size=[dx,.1,dz],color="#41576C")}
        for sign in (-1,1):
            parts[f"EdgeX{sign}"]=dict(shape="box",size=[dx-edge*2,.007,edge*.18],color="#E6AE42",
                                        position=[0,-.006,sign*(dz/2-edge)])
            parts[f"EdgeZ{sign}"]=dict(shape="box",size=[edge*.18,.007,dz-edge*2],color="#E6AE42",
                                        position=[sign*(dx/2-edge),-.006,0])
        if industrial:
            for axis,length in enumerate((dx,dz)):
                count=min(36,round(length/1.4))
                for k in range(1,count):
                    p=length*(k/count-.5)
                    parts[f"Joint{axis}_{k}"]=dict(shape="box",color="#566F83",
                        position=[0,-.009,p] if axis else [p,-.009,0],
                        size=[dx,.003,.014] if axis else [.014,.003,dz])
        key=(dx,dz,industrial,edge)
        if key not in floors:
            floors[key]=mesh(designer,parts,protect=True)
        glb=floors[key]
        ref="assets/3d/"+model_digest(glb)+".glb"
        (project/ref).write_bytes(glb)
        items.append(dict(id="site_base",label="地坪",model=ref,labelVisible=False,
                          position=[(min(xs)+max(xs))/2,min(0,min(i["position"][1] for i in items))-.11,
                                    (min(zs)+max(zs))/2]))
        scene.setdefault("automation",{}).setdefault("models",{})["site_base"]=dict(source="generated",parts=parts)
        scene["camera"].update(zoom=1.38,pitch=35,yaw=18)
        if industrial:
            scene["camera"].update(zoom=1.39,pitch=38,yaw=-33)
        scene["views"]=[dict(id="overview",name="场景总览",camera=scene["camera"]),
                        dict(id="plan",name="布局核对",camera=dict(yaw=0,pitch=90,zoom=1))]
        if industrial:
            scene["views"].append(dict(id="reverse",name="背面核对",camera=dict(yaw=147,pitch=33,zoom=1.45)))
        path.write_text(json.dumps(page,ensure_ascii=False,allow_nan=False,indent=2),encoding="utf-8")


def run(args, *, staging_parent=None):
    target=args.directory.absolute()
    require(not target.exists() and not target.is_symlink() and target.parent.is_dir()
            and not any(any(p.glob("*.tnp")) for p in target.resolve().parents),"Choose a new directory outside projects")
    require(args.table.suffix.lower() in (".xlsx",".csv"),"Supply Excel or CSV")
    require(not args.observations or args.observations.suffix.lower()==".json","Use JSON for observations")
    require(not args.layout_width or args.layout,"Plan width needs a layout")
    require(1<=args.page_size<=511,"Reserve one slot for the ground")
    require(len(args.photos)<=512,"Split into smaller photo batches")
    photos={p.name.casefold():p for p in args.photos}
    require(not getattr(args,"components",False) or getattr(args,"reconstruct",False),
            "Use --components with --reconstruct")
    assets={}
    roofs={}
    for key,start,end in getattr(args,"closed_top",None) or []:
        interval=float(start),float(end)
        require(getattr(args,"reconstruct",False) and 0<=interval[0]<interval[1]<=1
                and key.casefold() not in roofs,"Use --reconstruct and one confirmed roof interval per ID")
        roofs[key.casefold()]=interval
    scans={}
    if getattr(args,"reconstruct",False):
        import scene_iteration
        import scene_reconstruction
        require(not args.prior_review and not args.refine_rounds,
                "Automatic reconstruction already compares candidates. Omit --prior-review and --refine-rounds")
        assets=scene_reconstruction.assets(args.asset)
        if getattr(args,"scan",None):
            import scene_sfm
            scans=scene_sfm.equipment_folders(args.scan)
        args=SimpleNamespace(**vars(args))
        args.engine=scene_reconstruction.Engine()
        args.refine_rounds=2
        args.fit_guard=scene_iteration.regressions
        args.assembly_check=scene_iteration.assembly_check
    else:
        require(not getattr(args,"asset",None) and not getattr(args,"scan",None),
                "Use --asset or --scan with --reconstruct")
    previous={}
    if getattr(args,"prior_review",None):
        require(args.refine_rounds and args.prior_review.stat().st_size<=32*1024*1024,
                "Comparison requires --refine-rounds and a bounded prior review")
        old=json.loads(args.prior_review.read_bytes())
        require(isinstance(old,dict) and isinstance(old.get("objects"),list),"Invalid prior review")
        for row in old["objects"]:
            require(isinstance(row,dict) and isinstance(row.get("objectId"),str)
                    and row["objectId"] not in previous,"Invalid prior object")
            previous[row["objectId"]]=row
    require(len(photos)==len(args.photos) and all(p.is_file() for p in args.photos),"Use distinct existing photos")
    with compose.staging(staging_parent or target.parent,".site-") as tmp:
        root=Path(tmp)
        inventory=root/"inventory.json"
        files=[args.table]+([args.observations] if args.observations else [])
        sources.run(SimpleNamespace(files=files,previous=None,out=inventory,offset=0,limit=1,detail=False))
        data=json.loads(inventory.read_bytes())
        items,warnings=data["objects"],data["warnings"]
        if previous:
            require(set(previous)=={item["objectId"] for item in items},"Baseline object IDs changed")
        if getattr(args,"inspect_depth",False) and getattr(args,"check_only",False):
            checks={}
            def inspect(key,parts,master):
                require(key and key not in checks,"Use distinct equipment IDs")
                checks[key]=args.assembly_check(parts,master)
            prepared=iteration_inputs(items,photos,inspect)
            require(prepared and {v["image"] for group,_ in prepared.values() for v in group}==set(photos),
                    "Check unmatched photos or equipment")
            return dict(success=True,rendered=False,estimated=True,checks=checks)
        prepared=iteration_inputs(items,photos) if getattr(args,"inspect_depth",False) else {}
        locate(items,args,warnings)
        pitch=footprint_pitch(items,getattr(args,"clearance_m",None),warnings)
        if not prepared:
            catalog=index_catalog(invoke(args.designer,mode="gallery")["items"])
        cache,mapping,used,report={},{},set(),[]
        occupied=set()
        captures={}
        for item in items:
            prior=None
            asset=next((assets[k] for k in ((item.get("id") or "").casefold(),(item.get("model") or "").casefold())
                        if k in assets),None) if assets else None
            exact=(item.get("model") or "").casefold() if getattr(args,"reconstruct",False) else ""
            scan=next((scans[k] for k in ((item.get("id") or "").casefold(),exact) if k in scans),None)
            measurement=None
            if scan and not asset:
                span=extra(item,"widthM","宽度米")
                material=(extra(item,"surface","表面材质") or "mixed").casefold()
                if scan not in captures:
                    output=root/f"survey{len(captures)}.glb"
                    measurement=scene_sfm.capture(scan,output,span,material)
                    captures[scan]=(output,measurement,span,material)
                output,measurement,w,m=captures[scan]
                require((w,m)==(span,material),"Use separate capture IDs for different scales or surfaces")
                if not measurement["selected"]:
                    item["review"].append("captureFallback:"+measurement["fallback"])
                    warnings.append("captureFallback:"+item["objectId"]+":"+measurement["fallback"])
            if asset:
                origin,code="asset",asset.name
                selection=(origin,asset)
            elif measurement and measurement["selected"]:
                origin,code="photogrammetry",scan.name
                selection=(origin,output.name)
                issues=["checkCaptureOrientation","checkOccludedSurfaces"]
                if measurement["assumedScale"]:
                    issues.append("assumedCaptureWidth")
                cache[selection]=(output.name,issues)
            elif exact and exact in catalog[0] and not extra(item,"galleryCode","图库编号"):
                origin,code="gallery",catalog[0][exact]
            elif prepared:
                origin,code="multiview",prepared[item["objectId"]][0]
            else:
                origin,code=model_key(item,photos,catalog,getattr(args,"reconstruct",False),getattr(args,"components",False))
            if previous and previous[item["objectId"]].get("source")=="freeform":
                require(origin=="multiview" and code[0]["assembly"]=="freeform","Lost baseline assembly")
            crop=width=depth=side=None
            features=[]
            if origin=="multiview":
                views=code
                code=views[0]["assembly"]
                used.update(v["image"] for v in views)
                dimensions=prepared[item["objectId"]][1] if prepared else assembly_dimensions(item,code)
                selection=(origin,dimensions,json.dumps(views,sort_keys=True))
                if code=="freeform" and getattr(args,"prior_review",None):
                    prior=previous.get(item["objectId"],{})
                    require(prior.get("source")==code and prior.get("dimensions")==list(dimensions)
                            and isinstance(prior.get("views"),list),"Prior model or dimensions changed")
                    prior=prior["views"]
                    selection=(*selection,json.dumps(prior,sort_keys=True))
            elif origin=="photo":
                used.add(code)
                side=(extra(item,"sidePhoto","侧面照") or "").casefold()
                if not side and getattr(args,"reconstruct",False):
                    stem=Path(code).stem.removesuffix("_front")
                    matches=[k for k in photos if Path(k).stem==stem+"_side"]
                    require(len(matches)<=1,"Ambiguous side photo: "+stem)
                    side=matches[0] if matches else ""
                if side:
                    require(side in photos,"Missing side photo")
                    used.add(side)
                boxes=[ev["box"] for ev in item["evidence"] if ev.get("image","").casefold()==code and "box" in ev]
                if boxes:
                    require(all(0<=v<=1 for v in boxes[0]),"Use normalized photo boxes")
                    crop=tuple(boxes[0])
                for ev in item["evidence"]:
                    if ev.get("image","").casefold()==code and "features" in ev.get("extra",{}):
                        features=ev["extra"]["features"]
                        if not isinstance(features,list) or len(features)>48:
                            item["review"].append("checkFeatures")
                            features=[]
                        break
                width=extra(item,"widthM","宽度米")
                depth=extra(item,"depthM","厚度米")
            if origin not in ("multiview","asset","photogrammetry"):
                selection=(origin,code,crop,float(width) if width else None,float(depth) if depth else None,
                           side,json.dumps(features,sort_keys=True))
            if selection not in cache:
                path=root/f"model{len(cache)}"
                try:
                    cache[selection]=make_model(args,path,selection,photos,prior)
                except ValueError as exc:
                    if origin!="photo":
                        raise
                    spec,_=make_model(args,path,("placeholder","",None,None,None,None,"[]"),photos)
                    cache[selection]=spec,["missingModel","photoReview:"+str(exc)[:160]]
            spec,issues,*details=cache[selection]
            repair=None
            span=roofs.pop((item.get("id") or "").casefold(),None)
            if span:
                import scene_roof
                require(origin in ("asset","photogrammetry") and isinstance(spec,str) and spec.endswith(".glb"),
                        "Roof inference requires a native survey for "+item["objectId"])
                repaired,repair=scene_roof.close((root/spec).read_bytes(),args.designer,span)
                if repair["inferred"]:
                    spec=f"roof{len(report)}.glb"
                    (root/spec).write_bytes(repaired)
                    item["review"].append("inferredRoof")
                else:
                    item["review"].append(repair["reason"])
            mapping[item["objectId"]]=spec
            item["review"].extend(issues)
            if "position" not in item:
                item["review"].append("gridPosition")
            else:
                loc=item.get("area"),tuple(item["position"])
                if loc in occupied:
                    item["review"].append("overlappingOrigins")
                occupied.add(loc)
            if "missingModel" in issues:
                item["name"]="待补模型 · "+(item.get("name") or item["id"])
                origin="placeholder"
            report.append(dict(objectId=item["objectId"],id=item.get("id"),origin=origin,source=code,
                               product=item.get("product"),process=item.get("process"),review=item["review"]))
            if measurement:
                report[-1]["photogrammetry"]=measurement
            if repair:
                report[-1]["topRepair"]=repair
            if details:
                if origin=="photo":
                    dimensions=details[1]["reconstruction"]["dimensions"]
                report[-1].update(views=details[0],dimensions=dimensions)
                if len(details)>1:
                    if origin=="photo":
                        report[-1].update(details[1])
                    else:
                        report[-1]["fit"]=details[1]
        require(not roofs,"Unknown --closed-top ID: "+", ".join(roofs))
        if assets:
            used_assets={s[1] for s in cache if s[0]=="asset"}
            warnings.extend("unusedAsset:"+p.name for p in assets.values() if p not in used_assets)
        warnings.extend("unusedCapture:"+p.name for p in scans.values() if p not in captures)
        unused=sorted(set(photos)-used)
        inventory.write_text(json.dumps(data,ensure_ascii=False,allow_nan=False),encoding="utf-8")
        compose.write_json(root/"map.json",mapping)
        project=root/"project"
        result=compose.run(SimpleNamespace(directory=project,inventory=inventory,models=root/"map.json",designer=args.designer,
                           title=args.title,spacing=pitch,page_size=args.page_size,triangle_budget=2000000,asset_mib=120))
        require(result["success"],"Incomplete scene mapping")
        add_ground(project,args.designer,items)
        if (root/"checks").exists():
            compose.move_new_folder(root/"checks",project/"scene-check")
        lookup={row["objectId"]:row for row in report}
        for path in (project/"pages").glob("*.tui"):
            for obj in json.loads(path.read_bytes())["widgets"][0]["props"]["scene3d"]["instances"]:
                if obj["id"] in lookup:
                    lookup[obj["id"]].update(position=obj["position"],page=path.stem)
        compose.write_json(project/"scene-review.json",dict(objects=report,warnings=warnings,unusedPhotos=unused))
        compose.move_new_folder(project,target)
    result.update(project=str(target/"project.tnp"),review=str(target/"scene-review.json"),
                  inferredPositions=sum(any(k in o["review"] for k in ("gridPosition","provisionalPlanOrder"))
                                        for o in report),
                  placeholders=sum(r["origin"]=="placeholder" for r in report),unusedPhotos=unused[:12],
                  warnings=warnings[:10],resources=len(list((target/"assets/3d").glob("*.glb"))))
    return result
