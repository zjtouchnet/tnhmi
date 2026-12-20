"""Native mechanical assemblies for a small number of uncalibrated views."""
import copy

from scene_sources import require


def prepare(raw,size,notes):
    """Interpret centre-plane annotations only in the explicit component mode."""
    row=copy.deepcopy(raw)
    if not isinstance(row,dict) or not isinstance(row.get("parts"),dict):
        return row
    width,height,depth=size
    copies=row.get("depthCopies",{})
    require(isinstance(copies,dict) and set(copies)<=set(row["parts"]) and
            all(type(n) is int and 2<=n<=8 for n in copies.values()) and
            len(row["parts"])+sum(n-1 for n in copies.values())<=64,
            "Use 2..8 observed cylinders per depth row, 64 parts total")
    extras={}
    for key,p in row["parts"].items():
        if not (isinstance(p,list) and len(p)==8 and isinstance(p[0],str)
                and all(type(v) in (int,float) and 0<=v<=100 for v in p[1:7])
                and p[3]>p[1] and p[4]>p[2] and p[6]>=p[5]):
            require(key not in copies,"Invalid cylinder row: "+key)
            continue
        w,h,d=(p[3]-p[1])*width,(p[4]-p[2])*height,(p[6]-p[5])*depth
        if key in copies:
            # Count is visual evidence, never inferred just from available space.
            # Preserve the front ID so existing observations and links keep their target.
            count=copies[key]
            require(p[0] in ("capsule","roller") and d>=count*h,
                    "Need a horizontal cylinder bank with enough depth: "+key)
            diameter=h/depth
            step=(p[6]-p[5]-diameter)/(count-1)
            for j in range(1,count):
                label=key+"_D"+str(j+1)
                require(label not in row["parts"] and len(label)<=39,"Ambiguous repeated part: "+label)
                other=p.copy()
                other[6]=round(p[6]-j*step,6)
                other[5]=round(p[6]-j*step-diameter,6)
                extras[label]=other
                if isinstance(row.get("materials"),dict) and key in row["materials"]:
                    row["materials"][label]=row["materials"][key]
            p[5]=round(p[6]-diameter,6)
            notes.append("estimatedPitch:"+key)
            continue
        def thickness(value):
            span=min(100,max(.11,value/depth))
            lower=max(0,min(100-span,(p[5]+p[6]-span)*.5))
            p[5],p[6]=round(lower,5),round(lower+span,5)
        if d==0:
            thickness(min(w,h))
            notes.append("estimatedThickness:"+key)
        if p[0]=="rail" and d>max(w,h)*2.4:
            p[0]="box"
            notes.append("depthBeam:"+key)
        elif p[0]=="rail" and d<h*2:
            p[0]="roller"
            thickness(h)
            notes.append("singleRail:"+key)
        if p[0]=="disc" and w>3*h and .65*w<d<1.5*w:
            p[0]="post"
            thickness(w)
            notes.append("horizontalDisc:"+key)
        elif p[0]=="tube" and max(w,h)>2.4*min(w,h) and max(w,h)>d*1.25:
            # A pipe parallel to the image plane must not face the viewer.
            p[0]="roller" if w>h else "post"
            thickness(min(w,h))
            notes.append("estimatedAxis:"+key)
        elif p[0] in ("vessel","capsule","roller","post","motor") and not (p[0]=="post" and d>3*w):
            diameter=w if p[0] in ("vessel","post") else h
            if d>diameter*1.65 or d<diameter*.6:
                thickness(diameter)
                notes.append("roundSection:"+key)
    row["parts"].update(extras)
    finishes=row.get("materials")
    if isinstance(finishes,dict):
        for k,v in finishes.items():
            if v in ("glass","plastic"):
                finishes[k]="paint"
                notes.append("approximateFinish:"+k)
    return row


def grouped(parts,master):
    """A native anchor rotates a whole pump, valve or line about its own centre."""
    import scene_iteration
    sets={}
    keys=sorted(master["parts"],key=len,reverse=True)
    for name,p in parts.items():
        key=next((k for k in keys if name.startswith(k+"__")),None)
        if key is None:
            key=name.split("__",1)[0]
        sets.setdefault(key,[]).append(name)
    require(len(parts)+len(sets)<=2048,"Split large assemblies before grouping")
    result={}
    for key,names in sets.items():
        bounds=list(zip(*(scene_iteration.bounds(parts[n]) for n in names)))
        pivot=[round((min(a for a,b in dim)+max(b for a,b in dim))/2,7) for dim in bounds]
        label="Part_"+key
        require(label not in parts,"Ambiguous mechanical group: "+label)
        result[label]=dict(shape="anchor",position=pivot,custom_properties={"part":key})
        for n in names:
            local=[v-c for v,c in zip(parts[n]["position"],pivot)]
            result[n]=dict(parts[n],position=local,parent=label)
    return result


def decorate(parts):
    """Preserve small curves and seat a near-ground assembly as a unit."""
    import scene_iteration
    result=copy.deepcopy(parts)
    vertical=[scene_iteration.bounds(p)[1] for p in result.values()]
    floor=min(lo for lo,hi in vertical)
    height=max(hi for lo,hi in vertical)-floor
    for p in result.values():
        if .0001<abs(floor)<.08*height:
            p["position"][1]-=floor
        if p["shape"] in ("lathe","cylinder","tube") and p.get("segments",32)>8:
            p.update(segments=max(32,p.get("segments",24)))
        # The default preview has no reflection probe. Avoid black steel in shadow.
        if p.get("metallic",0)>.3:
            p.update(metallic=.29,roughness=max(.29,p.get("roughness",.4)))
    return result
