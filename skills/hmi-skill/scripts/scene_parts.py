"""Editable, category-independent assemblies from matched photographic landmarks."""
from collections import defaultdict
import math
import re
from statistics import median

import scene_mechanical as mechanical
from scene_sources import require


SHAPES = {"box", "pair", "frame", "door", "vent", "grid", "console", "disc", "wheel",
          "roller", "post", "rail", "up", "down", "light", "tube"} | mechanical.SHAPES
NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,38}")


def validate(views):
    masters = [v for v in views if v.get("parts")]
    require(len(masters)==1, "Provide parts on one primary photo per object")
    parts = masters[0]["parts"]
    require(isinstance(parts,dict) and 1<=len(parts)<=64,"Expected 1..64 parts")
    short=[k for k,v in parts.items() if isinstance(v,list) and len(v)==7]
    require(not short,"Missing field 8 (#RRGGBB). Check ALL equipment parts: "
            "[shape,left,top,right,bottom,back,front,\"#RRGGBB\"]. "
            "Reuse unchanged colours from the selected geometry. First keys: "+", ".join(short[:5])[:120])
    for key,row in parts.items():
        require(NAME.fullmatch(key) and isinstance(row,list) and len(row)==8 and
                isinstance(row[0],str) and row[0] in SHAPES and isinstance(row[7],str)
                and re.fullmatch("#[A-Fa-f0-9]{6}",row[7]),"Invalid part: "+key)
        require(all(type(x) in (float,int) and 0<=x<=100 for x in row[1:7])
                and all(row[b]-row[a]>=.1 for a,b in ((1,3),(2,4),(5,6))),
                "Use [shape,left,top,right,bottom,back,front,#RRGGBB] percentages: "+key)
    for v in views:
        if v is not masters[0]:
            require(not any(k in v for k in ("profiles","links","materials")),"Put profiles, links and materials with parts")
        unknown = set(v["regions"])-set(parts)
        require(not unknown,"Unmatched region on "+v["image"]+": "+", ".join(sorted(unknown))[:120])
    mechanical.validate(masters[0])


def chips(raw,w,h,box):
    # Sample the actual faceplate. The tile medians let the local modeller
    # recover displays, switches and key clusters without storing the photograph.
    l,t,r,b=box
    rows=[]
    for j in range(16):
        row=[]
        for i in range(24):
            pixels=[]
            for u,v in ((.25,.25),(.75,.25),(.5,.5),(.25,.75),(.75,.75)):
                x=int((l+(i+u)/24*(r-l))*w)
                y=int((t+(j+v)/16*(b-t))*h)
                pos=(y*w+x)*4
                pixels.append(raw[pos:pos+3])
            row.append(tuple(median(c) for c in zip(*pixels)))
        rows.append(row)
    return rows


def face_details(raw,w,h,box):
    grid=chips(raw,w,h,box)
    # Segment contrasting islands on the instrument face, keeping only
    # bounded components. A cropped highlight touching the edge isn't a key.
    lum=lambda c: (c[0]+2*c[1]+c[2])/4
    background=median(lum(p) for row in grid for p in row)
    marked={}
    for y,row in enumerate(grid):
        for x,c in enumerate(row):
            delta=lum(c)-background
            if max(c)-min(c)>68 and max(c)>115:
                marked[x,y]=1+c.index(max(c))
            elif abs(delta)>42:
                marked[x,y]=4 if delta>0 else 5
    details=[]
    while marked:
        start,kind=marked.popitem()
        group=[start]
        for x,y in group:
            for p in ((x-1,y),(x+1,y),(x,y-1),(x,y+1)):
                if marked.get(p)==kind:
                    group.append(p)
                    del marked[p]
        xx,yy=zip(*group)
        l,t,r,b=min(xx),min(yy),max(xx)+1,max(yy)+1
        if (len(group)<2 or l==0 or t==0 or r==24 or b==16
                or len(group)<.46*(r-l)*(b-t) or len(group)>140):
            continue
        color=tuple(round(median(c)) for c in zip(*(grid[y][x] for x,y in group)))
        details.append([l/24,t/16,r/24,b/16,"#%02X%02X%02X"%color])
    return sorted(details,key=lambda p:-(p[2]-p[0])*(p[3]-p[1]))[:12]


def material(hint,observed):
    # A region may contain a wall, a bright reflection or a neighbouring part.
    # Limit its influence and retain the annotated finish in deep shadow.
    ref=bytes.fromhex(hint[1:])
    close=[rgb for rgb in observed if math.dist(ref,rgb)<123]
    if not close:
        return hint
    return "#%02X%02X%02X"%tuple(round(.4*c+.6*median(values))
                                 for c,values in zip(ref,zip(*close)))


def oblique_camera(sources,v):
    if v["view"]!="oblique" or "camera" not in v:
        return None
    yaw,pitch=v["camera"]
    if not 25<=min(abs(yaw),180-abs(yaw))<=78 or abs(pitch)>30:
        return None
    # A rear three-quarter view is often labelled with the acute angle.
    # Only correct it when several separated landmarks reverse lateral order.
    front=next((s for s in sources if s.get("parts") and s["view"]=="front"),None)
    if front and abs(yaw)<90:
        def mid(view,key):
            l,_,r,_=view["box"]
            a,_,c,_=view["regions"][key]
            return ((a+c)/2-l)/(r-l)
        pairs=[(mid(front,k),mid(v,k)) for k in sorted(front["regions"].keys() & v["regions"].keys())]
        votes=[(a-c)*(b-d)<0 for i,(a,b) in enumerate(pairs) for c,d in pairs[:i]
               if abs(a-c)>.22 and abs(b-d)>.15]
        if len(votes)>=3 and sum(votes)>=.8*len(votes):
            yaw=math.copysign(180-abs(yaw),yaw)
    return [yaw,pitch]


def contact_planes(parts):
    """Do not split authored joints during per-photo fitting."""
    planes=defaultdict(set)
    bounds=((0,2),(1,3),(4,5))
    rows=list(parts.items())
    for i,(name,row) in enumerate(rows):
        for other,peer in rows[:i]:
            for lo,hi in bounds:
                if row[lo+1]==peer[hi+1]:
                    a,b=lo,hi
                elif row[hi+1]==peer[lo+1]:
                    a,b=hi,lo
                else:
                    continue
                if all(max(row[u+1],peer[u+1])<min(row[v+1],peer[v+1])
                       for u,v in bounds if u!=lo):
                    planes[name].add(a)
                    planes[other].add(b)
    return planes


def depth_offset(parts,view,horizontal,depth):
    """Estimate a common image translation using distributed part centres."""
    l,_,r,_=view["box"]
    breadth=abs(horizontal)+abs(depth)
    pairs=[]
    for key,(x,_,u,_) in view["regions"].items():
        if x<=l or u>=r:
            continue
        _,a,_,b,_,c,d,_=parts[key]
        seen=((x+u)/2-l)/(r-l)
        predicted=.5+(((a+b)/200-.5)*horizontal+((c+d)/200-.5)*depth)/breadth
        pairs.append((seen,seen-predicted))
    if len(pairs)<4:
        return None
    offset=median(d for _,d in pairs)
    inliers=[x for x,d in pairs if abs(d-offset)<.035]
    if (len(inliers)<max(3,.65*len(pairs)) or max(inliers)-min(inliers)<.28
            or abs(offset)>.085):
        return None
    return offset


def fit(sources,size=None):
    parts=next(v["parts"] for v in sources if v.get("parts"))
    contacts=contact_planes(parts)
    coordinates=defaultdict(lambda:[[] for _ in range(6)])
    colors=defaultdict(list)
    detail={}
    for v in sources:
        view=v["view"]
        l,t,r,b=v["box"]
        camera=oblique_camera(sources,v) if size else None
        if camera:
            yaw=math.radians(camera[0])
            horizontal=size[0]*math.cos(yaw)
            depth=-size[2]*math.sin(yaw)
            breadth=abs(horizontal)+abs(depth)
            shift=depth_offset(parts,v,horizontal,depth)
        for key,(x,y,u,z) in v["regions"].items():
            colors[key].append(v["colors"][key])
            trace=v.get("details",{}).get(key,[])
            if len(trace)>len(detail.get(key,[])):
                detail[key]=trace
            a,c=(x-l)/(r-l),(u-l)/(r-l)
            if view=="oblique":
                if camera:
                    # Orthographic approximation. Reject poorly conditioned
                    # views and constrain only the depth of observed parts.
                    _,left,_,right,*_=parts[key]
                    center=.5+(((a+c)/2-.5-(shift or 0))*breadth-((left+right)/200-.5)*horizontal)/depth
                    projected=(c-a)*breadth
                    width=(right-left)/100*abs(horizontal)
                    # Ellipses project by quadrature, unlike rectangular solids.
                    if parts[key][0] in ("turned","post","vessel","loft"):
                        extent=math.sqrt(max(0,projected**2-width**2))/abs(depth)
                    else:
                        extent=(projected-width)/abs(depth)
                    lo,hi=(p/100 for p in parts[key][5:7])
                    if 0<extent<=1 and 0<=center<=1:
                        # Partially occluded ends can underestimate thickness.
                        # Retain the authored span if only the midpoint agrees.
                        if (.35*(hi-lo)<extent<.55*(hi-lo) and abs(center-(lo+hi)/2)<.08
                                and (hi-lo)/2<=center<=1-(hi-lo)/2):
                            extent=hi-lo
                        coordinates[key][4].append(center-extent/2)
                        coordinates[key][5].append(center+extent/2)
                continue
            if view not in ("front","rear","side"):
                continue
            if view=="rear":
                a,c=1-c,1-a
            offset=4 if view=="side" else 0
            for i,value in ((offset,a),(offset+(1 if offset else 2),c),(1,(y-t)/(b-t)),(3,(z-t)/(b-t))):
                coordinates[key][i].append(value)
    for key,row in sorted(parts.items()):
        coords=[v/100 for v in row[1:7]]
        for left,right in ((0,2),(1,3),(4,5)):
            lo,hi=coords[left],coords[right]
            if not coordinates[key][left]:
                continue
            a,b=median(coordinates[key][left]),median(coordinates[key][right])
            # Preserve shared contact planes, ground contacts and thin shells.
            # Reject implausible sides rather than shrinking a part to a close-up.
            if (.55*(hi-lo)<b-a<1.55*(hi-lo) and max(abs(a-lo),abs(b-hi))<.12):
                for i,value in ((left,a),(right,b)):
                    if .001<coords[i]<.999 and i not in contacts[key]:
                        coords[i]+=.35*(value-coords[i])
                if coords[right]-coords[left]<.55*(hi-lo):
                    coords[left],coords[right]=lo,hi
        yield key,row[0],coords,material(row[7],colors[key]),detail.get(key,[])


def resolve(model):
    """Keep visible details on their carrier and paired running wheels level."""
    rows=list(fit(model.sources,(model.w,model.h,model.d)))
    visible={k for v in model.sources if v["view"] in ("front","oblique","detail")
             for k in v["regions"]}
    wheels=[p for _,kind,p,_,_ in rows if kind=="wheel" and p[3]>=.78]
    if len(wheels)>1:
        # The lowest rim defines the common support plane. Do not force a
        # machine elevated on a frame to the floor.
        ground=max(p[3] for p in wheels)
        for p in wheels:
            if ground-p[3]<.09:
                p[1]+=ground-p[3]
                p[3]=ground
    def area(row):
        l,t,r,b,_,_=row[2]
        return (r-l)*(b-t)

    # Work from large carriers toward small attachments. Preserve deliberate
    # recesses, rear-only features and physical dimensions of structural parts.
    ordered=sorted(rows,key=area,reverse=True)
    for i,row in enumerate(ordered):
        key,kind,p,_,_=row
        if key not in visible or kind not in ("box","console","disc","light","vent","door"):
            continue
        l,t,r,b,back,front=p
        # A small surface detail can end up suspended in front of a panel
        # when each view estimates depth separately. Snap only shallow gaps
        # with majority overlap and keep a thin raised face on the support.
        if kind=="box" and area(row)<=.02 and front-back<=.21 and front>=.8:
            supports=[]
            for carrier in ordered[:i]:
                if carrier[1] not in ("box","post","door","console","pair"):
                    continue
                x,y,u,v,z0,z1=carrier[2]
                if not 0<back-z1<=.05 or (back-z1)*model.d>.05:
                    continue
                overlap=max(0,min(r,u)-max(l,x))*max(0,min(b,v)-max(t,y))
                if overlap>area(row)*.5:
                    supports.append(z1)
            if supports:
                face=max(supports)
                p[4]=max(0,face-.003)
                p[5]=face+min(front-back,.012)
                continue
        if kind=="box" and front-back>.18:
            continue
        height=front
        for carrier in ordered[:i]:
            if carrier[1] not in ("box","console","door"):
                continue
            x,y,u,v,z0,z1=carrier[2]
            cover=max(0,min(r,u)-max(l,x))*max(0,min(b,v)-max(t,y))
            if cover<area(row)*.67 or front<z1-.065 or back>=z1:
                continue
            clearance={"door":.035,"console":.085}.get(carrier[1],0)
            face=z1+clearance*(z1-z0)
            if front<=face+.002:
                height=max(height,face+min(.04,.35*(front-back))+.003)
        p[5]=height
    return rows


def build(model):
    master=next(v for v in model.sources if v.get("parts"))
    rows=resolve(model)
    for key,shape,coords,color,trace in rows:
        if shape in mechanical.SHAPES:
            mechanical.turned(model,key,shape,coords,color,master.get("profiles",{}).get(key))
            continue
        l,t,r,b,back,front=coords
        x,y,z=(l+r-1)/2,1-(t+b)/2,(back+front-1)/2
        w,h,d=r-l,b-t,front-back
        # All trim is specified in the part's local bounds. Keep round features
        # circular in physical units even on long, low or narrow machines.
        def part(suffix,c=color,u=.5,v=.5,s=.5,a=1,e=1,f=1,axis=None):
            model.add(key+"__"+suffix,c,l-.5+u*w,1-b+v*h,back-.5+s*d,
                      w*a,h*e,d*f,axis)
        dark,metal="#222B35","#A7B4C1"
        if shape in ("up","down"):
            radius=min(w*model.w,h*model.h,d*model.d)*.48
            dx=(w-radius/model.w)/2
            dy=(h-radius/model.h)/2*(1 if shape=="up" else -1)
            model.beam(key+"__beam",color,(x-dx,y-dy),(x+dx,y+dy),radius/model.w,z,d)
        elif shape=="post" and d*model.d>3*w*model.w:
            fraction=w*model.w/(d*model.d)
            for i,s in enumerate((fraction/2,1-fraction/2)):
                part("post"+str(i),s=s,f=fraction,axis="y")
        elif shape in ("pair","rail"):
            for i,u in enumerate((.07,.93)):
                part(str(i),s=u,f=.14,axis="x" if shape=="rail" else None)
        elif shape in ("frame","grid"):
            rim=min(w*model.w,h*model.h)*.065
            a,e=rim/(w*model.w),rim/(h*model.h)
            for i,sign in enumerate((-1,1)):
                part("upright"+str(i),u=.5+sign*(1-a)/2,a=a)
                part("rim"+str(i),v=.5+sign*(1-e)/2,e=e,a=1-2*a)
            if shape=="grid":
                for i in range(1,9):
                    part("slat"+str(i),u=i/9,a=a*.41,e=1-2*e,f=.56)
                for i in range(1,4):
                    part("brace"+str(i),v=i/4,a=1-2*a,e=e*.45,f=.65)
        elif shape in ("disc","wheel"):
            diam=min(w*model.w,h*model.h)
            a,e=diam/(w*model.w),diam/(h*model.h)
            center=e/2 if shape=="wheel" else .5
            if shape=="wheel":
                part("shaft",dark,v=center,a=.2*a,e=.2*e,f=.93,axis="z")
            for i,sign in enumerate((-1,1) if shape=="wheel" else (1,)):
                thick=min(.32,.34*diam/(d*model.d)) if shape=="wheel" else min(.87,.37*diam/(d*model.d))
                edge=.5+sign*(.5+.12*thick)
                def ring(label,c,s,scale,f):
                    part(label+str(i),c,.5,center,s,a*scale,e*scale,f,"z")
                ring("rim",color,edge-sign*.45*thick,1,.88*thick)
                ring("inset",dark,edge,.78,.08*thick)
                ring("hub",metal if shape=="wheel" else color,edge+sign*.034*thick,.54,.06*thick)
                ring("axle",dark,edge+sign*.072*thick,.24,.075*thick)
                for j in range(6):
                    angle=j*math.pi/3
                    part("stud%d_%d"%(i,j),metal,.5+.19*a*math.cos(angle),
                         center+.19*e*math.sin(angle),edge+sign*.082*thick,.048*a,.048*e,.055*thick,"z")
        elif shape=="vent":
            part("rim")
            part("well",dark,s=.99,a=.94,e=.92,f=.06)
            for i in range(10):
                part("louver"+str(i),color,v=.09+.09*i,s=1.04,a=.92,e=.035,f=.09)
        elif shape=="door":
            part("seal",dark)
            part("skin",s=.94,a=.984,e=.986,f=.18)
            for i in range(2):
                part("latch"+str(i),dark,u=.89,v=.12+.76*i,s=1.05,a=.046,e=.024,f=.11,axis="z")
        elif shape=="console":
            part("case")
            part("face",dark,s=.99,a=.94,e=.92,f=.047)
            for i,(lx,ty,rx,by,c) in enumerate(trace):
                ratio=(rx-lx)*w*model.w/((by-ty)*h*model.h)
                part("detail"+str(i),c,(lx+rx)/2,1-(ty+by)/2,1.04,
                     rx-lx,by-ty,.087,"z" if .67<ratio<1.44 else None)
        else:
            part("body",axis={"roller":"x","post":"y","light":"z","tube":"z"}.get(shape))
            if shape=="tube":
                model.parts[key+"__body"].update(shape="tube",bore=.68)
    for name,part in model.parts.items():
        key=name.rsplit("__",1)[0]
        finish=master.get("materials",{}).get(key)
        if finish:
            mechanical.finish(part,finish)
    mechanical.connect(model,rows,master.get("links",[]))
    require(len(model.parts)<=768,"Split complex assemblies into multiple objects")
    return model.parts
