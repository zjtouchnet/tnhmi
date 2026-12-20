"""Bounded render/measure/refit loop. Only locally generated inert probes run."""
import base64
import copy
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
from statistics import median
import uuid

import scene_compose as compose
import scene_multiview as multi
import scene_parts
from scene_native import invoke, executable
from scene_sources import require


N=64


def render(designer,root,glb,camera):
    """Use a clean one-object page. Never open or run an input project."""
    exe=executable(designer)
    with compose.staging(root,".frame-") as folder:
        probe=folder/"probe"
        for name in ("pages","device","assets/3d"):
            (probe/name).mkdir(parents=True)
        ref="assets/3d/"+hashlib.sha256(glb).hexdigest()+".glb"
        (probe/ref).write_bytes(glb)
        item=dict(id="sample",label="Part",labelVisible=False,position=[0,0,0],model=ref)
        page=compose.page("home","Photo review",[item],("",""),("",""))
        page["widgets"][0]["props"]["scene3d"]["camera"].update(
            yaw=camera[0],pitch=camera[1],zoom=1.23)
        compose.write_json(probe/"pages/home.tui",page)
        (probe/"pages/home.lua").touch()
        starter=Path(__file__).resolve().parents[1]/"assets/starter/project.tnp"
        manifest=json.loads(starter.read_text(encoding="utf-8-sig"))
        manifest.update(projectId=str(uuid.uuid4()),name="Review",displayName="Review")
        manifest["paths"]["buildOutput"]="build/Review.xdp"
        compose.write_json(probe/"project.tnp",manifest)
        env=dict(os.environ,QT_QPA_PLATFORM="offscreen",TN_HMI_QA_OFFSCREEN="1",
                 TN_HMI_USER_PICTURE_DATABASE=str(folder/"user.db"),
                 TN_HMI_QA_PROJECT_MANIFEST=str(probe/"project.tnp"))
        for k in ("APPDATA","LOCALAPPDATA","TEMP","TMP","TN_HMI_ISOLATED_SETTINGS_ROOT"):
            (folder/k).mkdir()
            env[k]=str(folder/k)
        # Use the designer canvas directly. Starting the runtime for every
        # adjustment would initialize writable PLC/Lua services in its install tree.
        try:
            result=subprocess.run([exe,"--export-ui-image",probe/"pages/home.tui",
                "--export-ui-editor","--export-ui-output",folder],env=env,cwd=exe.parent,
                stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=75,
                creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Render timeout: "+exe.name) from exc
        # Some GPU drivers append diagnostics to stdout after the JSON report.
        report={}
        for line in result.stdout.splitlines():
            if not line.startswith(b"{"):
                continue
            try:
                data=json.loads(line)
            except ValueError:
                continue
            if isinstance(data,dict) and "success" in data:
                report=data
                break
        png=folder/"home.png"
        reason=report.get("error") or result.stderr[-220:].decode("utf8","replace").strip()
        require(result.returncode==0 and report.get("success") and report.get("scene3dReady")==1
                and not report.get("scene3dFailed") and not report.get("scene3dPending") and png.is_file(),
                f"{exe.name} render failed ({result.returncode}): {reason or 'Missing 3D frame'}")
        return png.read_bytes()


def decode(designer,data):
    frame=invoke(designer,mode="photo",data=base64.b64encode(data).decode())
    raw=base64.b64decode(frame["rgba"],validate=True)
    w,h=frame["width"],frame["height"]
    require(w*h*4==len(raw) and min(w,h)>8,"Invalid image size")
    return w,h,raw


def subject(frame):
    # Skip the title, toolbar and corner zoom controls.
    w,h,raw=frame
    offset=4*(w*(h//2)+w//30)
    bg=raw[offset:offset+3]
    cols,rows=[0]*w,[0]*h
    for y in range(int(.10*h),h-2):
        for x in range(int(.05*w),int(.95*w)):
            if x>.81*w and (y<.16*h or y>.92*h):
                continue
            i=4*(y*w+x)
            if max(abs(raw[i+j]-bg[j]) for j in range(3))>13:
                cols[x]+=1
                rows[y]+=1
    def span(counts):
        ids=[i for i,c in enumerate(counts) if c>=3]
        require(ids and ids[-1]-ids[0]>15,"No isolated render silhouette")
        return ids[0]/len(counts),(ids[-1]+1)/len(counts)
    l,r=span(cols)
    t,b=span(rows)
    return [l,t,r,b]


def raster(frame,box):
    w,h,raw=frame
    l,t,r,b=box
    out=[]
    for y in range(N):
        for x in range(N):
            points=[]
            for u,v in ((.25,.25),(.75,.25),(.25,.75),(.75,.75)):
                i=4*(int((t+(b-t)*(y+v)/N)*h)*w+int((l+(r-l)*(x+u)/N)*w))
                points.append(raw[i:i+3])
            out.append(tuple(sum(c)//4 for c in zip(*points)))
    return out


def edges(rgb):
    strengths=[]
    for y in range(1,N-1):
        for x in range(1,N-1):
            i=y*N+x
            strength=max(math.dist(rgb[i-k],rgb[i+k]) for k in (1,N))
            strengths.append((strength,i))
    # Two chamfer passes give the distance to a strong edge in either image.
    mask=[i for v,i in sorted(strengths,reverse=True)[:N*N//6] if v>=23]
    require(len(mask)>15,"Insufficient visible edges for refinement")
    dist=[5.]*(N*N)
    for i in mask:
        dist[i]=0
    for sign in (1,-1):
        for _,i in (strengths if sign==1 else reversed(strengths)):
            dist[i]=min(dist[i],1+dist[i-sign],1+dist[i-sign*N],
                        1.414+dist[i-sign*(N-1)],1.414+dist[i-sign*(N+1)])
    return mask,dist


def loss(target,current):
    def mean_dist(a,b):
        return sum(b[1][i] for i in a[0])/len(a[0])
    return round((mean_dist(target,current)+mean_dist(current,target))/2,6)


def propose(views,reference,actual,gain):
    """Move visible boundaries toward local image correspondences, within the annotated box."""
    proposal=copy.deepcopy(views)
    main=next(v for v in proposal if v.get("parts"))
    contacts=scene_parts.contact_planes(main["parts"])
    l,t,r,b=main["box"]
    changes=[]
    for key,box in main["regions"].items():
        x,y,u,z=box
        limits=[(x-l)/(r-l),(y-t)/(b-t),(u-l)/(r-l),(z-t)/(b-t)]
        row=main["parts"][key]
        if min(limits)<-.05 or max(limits)>1.05:
            continue
        x1,y1,x2,y2=[round(k*N) for k in limits]
        subset=[i for i in actual[0] if x1-1<=i%N<=x2+1 and y1-1<=i//N<=y2+1]
        if len(subset)<4:
            continue
        def cost(delta):
            dx,dy=delta
            distances=[reference[1][i+dy*N+dx] if 0<i%N+dx<N-1 and 0<i//N+dy<N-1 else 5
                       for i in subset]
            return sum(distances)/len(distances)+.042*(abs(dx)+abs(dy))
        dx,dy=min(((i,j) for i in range(-3,4) for j in range(-3,4)),key=cost)
        old=row[1:5]
        for j,(a,c) in enumerate(((0,2),(1,3))):
            shift=(dx,dy)[j]*100/N
            delta=[limits[k]*100-old[k] for k in (a,c)]
            if max(map(abs,delta))>13:
                continue
            for k,error in zip((a,c),delta):
                if k in contacts[key] or old[k]<=1 or old[k]>=99:
                    continue
                movement=.62*shift+.38*error
                row[k+1]=round(max(0,min(100,old[k]+gain*max(-3,min(3,movement)))),4)
            if row[c+1]-row[a+1]<max(.11,.78*(old[c]-old[a])) or row[c+1]-row[a+1]>1.22*(old[c]-old[a]):
                row[a+1],row[c+1]=old[a],old[c]
        if old!=row[1:5]:
            changes.append(key)
    return proposal,changes


def refine(designer,root,views,size,photos,mesh,rounds,prior=None,inspect_depth=False,guard=None,inspect=None,engine=None,components=False):
    main=next(v for v in views if v.get("parts"))
    camera=main.get("camera",[0,0])
    require(main["view"] in ("front","oblique"),"Select a complete front or oblique view for parts")
    def target(view):
        original=photos[view["image"].casefold()]
        frame=decode(designer,original.read_bytes())
        require(hashlib.sha256(frame[2]).hexdigest()==view["pixelsSha256"],"Source changed during fitting")
        return edges(raster(frame,view["box"]))
    reference=target(main)
    # Use a second full view for cross-checking. A close-up cannot qualify
    # solely because it contains several visible parts.
    choices=[]
    for v in views:
        if v is main:
            continue
        pose=scene_parts.oblique_camera(views,v)
        if not pose or abs(pose[0]-camera[0])<25:
            continue
        l,t,r,b=v["box"]
        common=len(main["regions"].keys() & v["regions"].keys())
        if common>=3 and min(l,t,1-r,1-b)>.005:
            choices.append((common,v["image"],pose,v))
    check=None
    if choices:
        _,_,pose,aux=max(choices,key=lambda c:c[:2])
        check=target(aux)
    root.mkdir()
    history=[]
    def evaluate(candidate,action,changed,override=None):
        parts=multi.build(candidate,size) if override is None else override
        native=parts
        if components:
            import scene_components
            parts=scene_components.decorate(parts)
            native=scene_components.grouped(parts,main)
        glb=mesh(designer,native)
        png=render(designer,root,glb,camera)
        image=decode(designer,png)
        crop=subject(image)
        measured=edges(raster(image,crop))
        name=f"round{len(history)}.png"
        (root/name).write_bytes(png)
        score=loss(reference,measured)
        extra={}
        if check is not None:
            other=render(designer,root,glb,pose)
            side=decode(designer,other)
            distance=loss(check,edges(raster(side,subject(side))))
            aux_name=f"angle{len(history)}.png"
            (root/aux_name).write_bytes(other)
            extra=dict(primaryDistance=score,angleDistance=distance,angleFrame=aux_name)
            score=round(.7*score+.3*distance,6)
        if guard and inspect:
            extra["check"]=inspect(parts,next(v for v in candidate if v.get("parts")))
        history.append(dict(action=action,frame=name,edgeDistance=score,changed=changed,
                            bounds=crop,meshSha256=hashlib.sha256(glb).hexdigest(),**extra))
        return score,candidate,measured,parts,glb
    baseline=views
    if prior is not None:
        baseline=copy.deepcopy(views)
        require(len(prior)==len(views) and all(isinstance(v,dict) and isinstance(v.get("image"),str)
                for v in prior),"Invalid prior views")
        by_name={v["image"]:v for v in prior}
        require(set(by_name)=={v["image"] for v in views},"Different baseline photos")
        for v in baseline:
            old=by_name[v["image"]]
            require(all(v.get(k)==old.get(k) for k in ("pixelsSha256","box","view","camera","regions")),
                    "Keep source landmarks and camera fixed for comparison")
            for field in ("parts","profiles","links","materials"):
                v.pop(field,None)
                if field in old:
                    v[field]=old[field]
        scene_parts.validate(baseline)
        require(next(v["image"] for v in baseline if v.get("parts"))==main["image"],"Main photo changed")
        # Recompute faceplate details from trusted input pixels if a proposed
        # new part type would otherwise affect both sides of the comparison.
        def panels(group):
            return {k for v in group for k,p in v.get("parts",{}).items() if p[0]=="console"}
        if panels(baseline)!=panels(views):
            for v in baseline:
                v.pop("details",None)
                v["image"]=v["image"].casefold()
            baseline=multi.fuse(designer,photos,baseline)
    best=evaluate(baseline,"baseline",[])
    history[0]["accepted"]=True
    best_index=0
    reconstruction=None
    if engine is not None:
        # Only the first comparison can spend a pass on landmark registration.
        # The depth pass always starts from the best retained mechanical assembly.
        rounds=1
    gain=.82
    for i in range(rounds+int(prior is not None)):
        if prior is not None and i==0:
            candidate,changed=views,sorted(main["parts"])
            action="agent"
        else:
            candidate,changed=propose(best[1],reference,best[2],gain)
            if not changed:
                break
            action="register"
        try:
            trial=evaluate(candidate,action,changed)
        except ValueError as exc:
            if action!="register":
                raise
            history.append(dict(action=action,changed=changed,accepted=False,error=str(exc)[:200]))
            gain*=.45
            continue
        accepted=improved(best[0],trial[0])
        if accepted and guard:
            issues=guard(history[-1],history[best_index])
            if issues:
                history[-1]["regressions"]=issues
                accepted=False
        history[-1]["accepted"]=accepted
        if accepted:
            best,best_index=trial,len(history)-1
        else:
            gain*=.45
    if engine is not None:
        try:
            changes,reconstruction=engine.reconstruct(best[3],best[1],photos,designer)
            if changes:
                trial=evaluate(best[1],"depthVolume",sorted(changes),{**best[3],**changes})
                record=history[-1]
                issues=guard(record,history[best_index]) if guard else []
                record["accepted"]=not issues and improved(best[0],trial[0])
                if record["accepted"]:
                    best,best_index=trial,len(history)-1
                else:
                    record["regressions"]=issues or ["insufficientGain"]
            else:
                reconstruction.setdefault("fallback","noReliableDepthRegions")
        except (ValueError,RuntimeError,OSError,ImportError) as exc:
            # A failed optional backend must not remove the accepted native baseline.
            reconstruction=dict(fallback="depthCandidateUnavailable",reason=type(exc).__name__)
    info=dict(reference=main["image"],camera=camera,metric="symmetricEdgeDistance64",
              selected=best_index,history=history)
    if reconstruction is not None:
        info["reconstruction"]=dict(reconstruction,selected=history[best_index]["action"]=="depthVolume")
    if check is not None:
        info.update(angleReference=aux["image"],angleCamera=pose,angleWeight=.3)
        (root/"angle.png").write_bytes((root/history[best_index]["angleFrame"]).read_bytes())
    elif inspect_depth:
        # Inspection only. No photo supports a second score here.
        pose=[camera[0]-65 if camera[0]>=0 else camera[0]+65,22]
        kinds={row[0] for row in main["parts"].values()}
        if kinds & {"cup","duct"}:
            pose[1]=52
        elif kinds & {"cupX","ductX"}:
            pose=[64,18]
        elif kinds & {"cupZ","ductZ"}:
            pose=[20,14]
        (root/"depth.png").write_bytes(render(designer,root,best[4],pose))
        info["inspectionCamera"]=pose
    (root/"best.png").write_bytes((root/history[best_index]["frame"]).read_bytes())
    final=best[3]
    if components:
        import scene_components
        final=scene_components.grouped(final,main)
        info["componentRoots"]=[k for k,v in final.items() if v["shape"]=="anchor"]
    compose.write_json(root/"fit.json",info)
    return best[1],final,best[4],info


def improved(best,candidate):
    return candidate+.002<best
