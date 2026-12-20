"""Measured front details and bodies of revolution for editable photo drafts."""
import math
from statistics import median

from scene_sources import require, vector


def top_projections(view,width,depth,extrude):
    """Split narrow posts from a full-width housing instead of giving them its entire depth."""
    from scene_photo import bounds, color, regions, rgb
    w,h,p=view["w"],view["h"],view["pixels"]
    counts=[sum(bool(v) for v in p[i:i+w]) for i in range(0,w*h,w)]
    t=next((j for j,v in enumerate(counts) if v>.8*w),0)
    if (not 4<=t<.28*h or max(counts[:t])>.45*w or
            sum(v>.84*w for v in counts[t:])<.95*(h-t)):
        return
    u=width/w
    posts={}
    for group in regions([1 if c else None for c in p[:w*t]],w):
        x,y,r,s=bounds(group,w)
        if s!=t or len(group)<t*.5:
            continue
        if r-x>.39*w or len(posts)>=8:
            return
        posts["Post"+str(len(posts)+1)]=dict(shape="cylinder",color=color(rgb([p[i] for i in group])),
            position=[((x+r)/2-w/2)*u,(h-(y+s)/2)*u,0],size=[(r-x)*u,(s-y)*u,min(depth,(r-x)*u)])
    if posts:
        parts=extrude(dict(w=w,h=h-t,pixels=p[t*w:]),None,width,depth)
        view["flags"].append("estimatedPosts")
        return {**parts,**posts}


def barrel(view):
    """Look for stable, coloured sidewalls ending in a narrower shoulder."""
    w,h,p = view["w"],view["h"],view["pixels"]
    if h<w or min(w,h)<32:
        return
    # Compare both outside edges of the coloured band, ignoring central graphics.
    strong = [c for c in p if c and max(c)-min(c)>60]
    if len(strong)<.13*w*h:
        return
    axis = max(range(3),key=lambda i: sum(c[i] for c in strong))
    rows = {}
    for y in range(h):
        xs=[x for x,c in enumerate(p[y*w:y*w+w]) if c and c[axis]>=max(c)-10 and c[axis]-min(c)>52]
        if len(xs)>.18*w and len(xs)>.34*(xs[-1]-xs[0]):
            rows[y]=(xs[0],xs[-1]+1)
    if len(rows)<.45*h:
        return
    l,r=[round(median(s[i] for s in rows.values())) for i in (0,1)]
    d=r-l
    stable=[y for y,(a,b) in rows.items() if max(abs(a-l),abs(b-r))<=.07*d]
    if d<.32*w or len(stable)<max(.4*h,d) or stable[0]<.045*h or stable[-1]<.75*h:
        return
    # A rectangular housing with a coloured face must not turn into a bottle.
    shoulder=[y for y,(a,b) in rows.items() if stable[0]-.28*d<=y<stable[0]
              and .32*d<b-a<.9*d and abs(a+b-l-r)<.22*d]
    if len(shoulder)<max(3,.035*d):
        return
    bottom=stable[-1]+1
    if "clipped" in view["flags"] and bottom>.85*h:
        bottom=h
    return l,r,min(shoulder),stable[0],bottom


def rounded_body(view, band, width, depth, extrude):
    from scene_photo import color, rgb
    w,h,p=view["w"],view["h"],view["pixels"]
    l,r,t,start,end=band
    u=width/w
    cx=((l+r-w)/2)*u
    diameter=(r-l)*u
    height=(end-t)*u
    samples=[c for y in range(start,end) for c in p[y*w+l:y*w+r] if c and max(c)-min(c)>52]
    shoulder=2*(start-t)/(end-t)
    parts={"Body":dict(shape="lathe",position=[cx,(h-(t+end)/2)*u,0],
                        size=[diameter,height,depth],color=color(rgb(samples)),segments=40,
                        profile=[[0,-1],[.91,-1],[1,-.96],[1,1-shoulder],[.86,1-shoulder*.48],
                                 [.52,1-shoulder*.12],[.28,1],[0,1]])}
    # Keep a dark foot, if visible. Thin protrusions are independent of the body depth.
    foot=[c for y in range(end,h) for c in p[y*w+l:y*w+r] if c and max(c)<90]
    if len(foot)>.5*(h-end)*(r-l) and h-end>.02*h:
        parts["Foot"]=dict(shape="cylinder",position=[cx,(h-end)*u/2,0],
                           size=[diameter*1.02,(h-end)*u,depth*1.02],color=color(rgb(foot)))
    rest=[c if c and (i//w<t or i%w<l-2 or i%w>=r+2) else None for i,c in enumerate(p)]
    if "clipped" in view["flags"]:
        # A wall shadow touching the photograph border can be connected to
        # a hose. Keep the dark accessory, not the whole low-chroma shadow.
        rest=[c if c and (i//w<t or sum(c)<300 or max(c)-min(c)>70) else None
              for i,c in enumerate(rest)]
    if sum(bool(c) for c in rest)>.008*w*h:
        # Remove detached specks and keep the handle, pipe and other connected accessories.
        from scene_photo import regions
        classes=[(2 if i//w<t and max(c)-min(c)>75 else 1) if c else None for i,c in enumerate(rest)]
        for n,group in enumerate(sorted(regions(classes,w),key=len,reverse=True)[:6]):
            if len(group)<.002*w*h:
                continue
            mask=[None]*len(p)
            for i in group:
                mask[i]=p[i]
            try:
                part=extrude(dict(w=w,h=h,pixels=mask,accessory=True),None,width,depth*.14)["Body"]
            except ValueError:
                continue
            part["color"]=color(rgb([p[i] for i in group]))
            parts[f"Accessory{n+1}"]=part
    # Split off high-contrast circumferential label bands only where actually observed.
    light=[]
    for y in range(start,end):
        row=[c for c in p[y*w+l:y*w+r] if c and min(c)>140]
        if len(row)>.41*(r-l):
            light.append((y,row))
    for n,group in enumerate(regions_by_row(light)):
        if len(group)<.035*h:
            continue
        a,b=group[0][0],group[-1][0]+1
        parts[f"Band{n+1}"]=dict(shape="cylinder",size=[diameter*1.01,(b-a)*u,depth*1.01],
              position=[cx,(h-(a+b)/2)*u,0],color=color(rgb([c for _,row in group for c in row])))
    return parts


def regions_by_row(rows):
    group=[]
    for y,row in rows:
        if group and y>group[-1][0]+2:
            yield group
            group=[]
        group.append((y,row))
    if group:
        yield group


def screen_details(view, parts, glass, thickness):
    """Group conspicuous screen markings by tint. No image, labels or live values are embedded."""
    from scene_photo import color, rgb
    w,h,p=view["w"],view["h"],view["pixels"]
    if min(w,h)<96:
        return
    dx,dy,_=glass["size"]
    cx,cy,z=glass["position"]
    cols=64
    rows=round(cols*h/w)
    groups={}
    for j in range(rows):
        for i in range(cols):
            # Measure inside the bezel. Ignore pale background and the UI rails,
            # which already have their own editable rectangular inserts.
            x0,x1=[round((.07+.86*k/cols)*w) for k in (i,i+1)]
            y0,y1=[round((.1+.8*k/rows)*h) for k in (j,j+1)]
            cells=[c for y in range(y0,y1) for c in p[y*w+x0:y*w+x1] if c]
            ink=[c for c in cells if sum(c)<520]
            if not ink or len(ink)<.25*len(cells):
                continue
            tint=rgb(ink)
            key=max(range(3),key=lambda k:tint[k]) if max(tint)-min(tint)>36 else 3+int(sum(tint)>295)
            groups.setdefault(key,[]).append((i,j,tint))
    if sum(map(len,groups.values()))>.65*cols*rows:
        return
    for key,items in groups.items():
        if len(items)<3:
            continue
        points,indices=[],[]
        for i,j,_ in items:
            n=len(points)
            points.extend([[dx*(x/cols-.5),dy*(.5-y/rows),0] for x,y in
                           ((i,j),(i,j+1),(i+1,j+1),(i+1,j))])
            indices.extend([n,n+1,n+2,n,n+2,n+3])
        parts[f"ScreenMarks{key}"]=dict(shape="mesh",color=color(rgb([v for _,_,v in items])),
              vertices=points,indices=indices,size=[dx,dy,0],position=[cx,cy,z+thickness*.52])


def dial_circle(view):
    """Require an edge of consistent polarity around most of a complete ring."""
    w,h,p=view["w"],view["h"],view["pixels"]
    if min(w,h)<60 or view["coverage"]<.86 or max(w,h)>2.8*min(w,h):
        return
    scale=min(w,h)/64
    gray=[sum(c)//3 if c else -1 for c in p]
    angles=[(math.cos(i*math.pi/16),math.sin(i*math.pi/16)) for i in range(32)]
    best=(0,)
    for r in range(10,28):
        offsets=[[round(x*scale*radius)+w*round(y*scale*radius) for radius in (r-1.4,r+1.4)]
                 for x,y in angles]
        for j in range(r+2,round(h/scale)-r-2,2):
            for i in range(r+2,round(w/scale)-r-2,2):
                k=round(j*scale)*w+round(i*scale)
                edges=[gray[k+b]-gray[k+a] for a,b in offsets if min(gray[k+a],gray[k+b])>=0]
                support=sum(v>24 for v in edges)
                if support>=24:
                    best=max(best,(support*3+sum(min(60,max(0,v)) for v in edges)/32,i,j,r))
    if len(best)>1:
        _,x,y,r=best
        a,b,c,d=view["box"]
        return [a+(x-r)*scale*(c-a)/w,b+(y-r)*scale*(d-b)/h,
                a+(x+r)*scale*(c-a)/w,b+(y+r)*scale*(d-b)/h]


def align(view,features):
    circle=dial_circle(view)
    if not circle:
        return features
    dials=[f for f in features if isinstance(f,dict) and f.get("kind")=="dial"]
    if not dials:
        view["flags"].append("alignedDial")
        return [dict(kind="dial",box=circle),*features]
    if len(dials)!=1:
        # Align only the unique matching candidate. Secondary suggestions
        # still go through overlap checks against measured sockets.
        x,y,r,s=circle
        matches=[]
        for f in dials:
            try:
                a,b,c,d=vector(f.get("box"),4)
            except (TypeError,ValueError):
                continue
            if (0<=a<c<=1 and 0<=b<d<=1 and abs(a+c-x-r)<.4*(r-x)
                    and abs(b+d-y-s)<.4*(s-y) and .5<(c-a)/(r-x)<1.6 and .5<(d-b)/(s-y)<1.6):
                matches.append(f)
        if len(matches)==1:
            view["flags"].append("alignedDial")
            return [dict(kind="dial",box=circle) if f is matches[0] else f for f in features]
        return features
    try:
        a,b,c,d=vector(dials[0].get("box"),4)
    except (ValueError,TypeError):
        return features
    if not 0<=a<c<=1 or not 0<=b<d<=1:
        return features
    sx,sy=(circle[2]-circle[0])/(c-a),(circle[3]-circle[1])/(d-b)
    if not (.45<=sx<=2.5 and .45<=sy<=2.5 and .65<sx/sy<1.55):
        return features
    # Never stretch a whole set on a size disagreement alone. Assist models
    # using resized image dimensions only when both axes agree about origin.
    rescale=abs(a*sx-circle[0])<.07 and abs(b*sy-circle[1])<.07 and abs(sx-1)>.26 and abs(sy-1)>.26
    out=[]
    for f in features:
        if f is dials[0]:
            out.append(dict(kind="dial",box=circle))
        elif rescale and isinstance(f,dict):
            try:
                x,y,X,Y=vector(f.get("box"),4)
                out.append(dict(f,box=[x*sx,y*sy,X*sx,Y*sy]))
            except (ValueError,TypeError):
                out.append(f)
        else:
            out.append(f)
    view["flags"].append("alignedDial")
    return out


def measured_details(view,features):
    from scene_photo import bounds, regions
    w,h,p=view["w"],view["h"],view["pixels"]
    a,b,c,d=view["box"]
    def feature(kind,x,y,r,s):
        return dict(kind=kind,box=[a+(c-a)*x/w,b+(d-b)*y/h,a+(c-a)*r/w,b+(d-b)*s/h])
    details=[]
    if "alignedDial" in view["flags"]:
        # A light LCD inset surrounded by dark housing. Require continuous
        # top/bottom rails to avoid treating printed text as a display.
        candidates=[]
        for value in (80,105,130):
            for group in regions([1 if v and sum(v)>3*value else None for v in p],w):
                if len(group)<w*h*.018:
                    continue
                x,y,r,s=bounds(group,w)
                if not (r-x>w*.42 and r-x>2*(s-y) and s-y>.045*h and y>=3 and s<h-3
                        and len(group)>.74*(r-x)*(s-y)):
                    continue
                if all(sum(1 for v in p[j*w+x:j*w+r] if v and sum(v)<value*3)>.75*(r-x) for j in (y-3,s+2)):
                    candidates.append((len(group),x,y,r,s))
        if candidates:
            _,x,y,r,s=max(candidates)
            details.append(feature("display",max(0,x-4),y-3,min(w,r+4),s+3))
            features=[f for f in features if not isinstance(f,dict) or f.get("kind")!="display"]
        # Coloured sockets are more reliable than a language model's guessed grid.
        sockets=[]
        for group in regions([1 if v and (v[0]>max(95,v[1]*1.5) or
                              min(v[0],v[1])>max(125,1.5*v[2])) else None for v in p],w):
            if len(group)<.0009*w*h:
                continue
            x,y,r,s=bounds(group,w)
            if 2<x<r<w-2 and 2<y<s<h-2 and .07*w<r-x<.23*w and .75<(r-x)/(s-y)<1.45:
                details.append(feature("port",x,y,r,s))
                sockets.append((x,y,r,s))
        if len(sockets)>=2:
            # Do not duplicate a measured column with differently scaled guesses.
            for x,y,r,s in sockets:
                above=[t for l,t,R,S in sockets if abs(l-x)<=3 and abs(R-r)<=3 and s-y<y-t<3*(s-y)]
                if not above:
                    continue
                gap=y-max(above)
                if s+gap<h:
                    core=[v for j in range(y+gap,s+gap) for v in p[j*w+x:j*w+r] if v]
                    rim=[v for j in range(y+gap,s+gap) for v in p[j*w+x-3:j*w+x]+p[j*w+r:j*w+r+3] if v]
                    if (rim and len(core)>.75*(s-y)*(r-x) and sum(sum(v)<145 for v in core)>.5*len(core)
                            and median(map(sum,rim))-median(map(sum,core))>30):
                        details.append(feature("port",x,y+gap,r,s+gap))
            features=[f for f in features if not isinstance(f,dict) or f.get("kind")!="port"]
    elif view.get("method")=="bezel":
        # Prefer the measured bezel to overlapping display/panel guesses.
        details.append(feature("display",w*.025,h*.03,w*.975,h*.97))
        features=[f for f in features if not isinstance(f,dict) or f.get("kind") not in ("panel","display")]
    elif h>w*2.2 and view["coverage"]>.8:
        # Repeated bright slots on a narrow dark control face.
        slots=[]
        for group in regions([1 if v and sum(v)>315 else None for v in p],w):
            x,y,r,s=bounds(group,w)
            if .055*w<r-x<.34*w and s-y>=4 and r-x>1.4*(s-y) and len(group)>.22*(r-x)*(s-y):
                slots.append((x,y,r,s))
        for x,y,r,s in slots[:32]:
            if any(abs(t-y)<=2 and abs(l-x)>r-x and abs((u-l)-(r-x))<3 for l,t,u,_ in slots):
                details.append(feature("panel",x,y,r,s))
    elif w>1.8*h and view["coverage"]>.65:
        # Dark connector openings aligned along the same edge of a light case.
        slots=[]
        for group in regions([1 if v and sum(v)<300 else None for v in p],w):
            x,y,r,s=bounds(group,w)
            if (.018*w<r-x<.18*w and 3<=s-y<.14*h and 2<y<s<h-2 and len(group)>.38*(r-x)*(s-y)
                    and sum(1 for v in p[(y-2)*w+x:(y-2)*w+r] if v and sum(v)>360)>.5*(r-x)):
                slots.append((x,y,r,s))
        for x,y,r,s in slots[:32]:
            if sum(abs(t-y)<.065*h for _,t,_,_ in slots)>=3:
                details.append(feature("panel",x,y,r,s))
    return details+features


def fittings(view, features, parts, width, depth):
    """Only consume bounded observations. Positions refer to the full oriented photo."""
    from scene_photo import color, rgb
    require(isinstance(features,list) and len(features)<=48,"Expected at most 48 photo features")
    features=measured_details(view,align(view,features))
    w,h,p=view["w"],view["h"],view["pixels"]
    left,top,right,bottom=view["box"]
    u=width/w
    used=[]
    inserts=[v for k,v in parts.items() if k.startswith("Panel")]
    for n,f in enumerate(features,1):
        if not isinstance(f,dict) or f.get("kind") not in ("dial","port","display","button","indicator","panel"):
            view["flags"].append("checkFeatures")
            continue
        kind=f["kind"]
        try:
            a,b,c,d=vector(f.get("box"),4)
        except (TypeError,ValueError):
            view["flags"].append("checkFeatures")
            continue
        if not (0<=a<c<=1 and 0<=b<d<=1):
            view["flags"].append("checkFeatures")
            continue
        x,r=[round((i-left)/(right-left)*w) for i in (a,c)]
        y,s=[round((i-top)/(bottom-top)*h) for i in (b,d)]
        x,y,r,s=max(x,0),max(y,0),min(r,w),min(s,h)
        area=(r-x)*(s-y)
        if min(r-x,s-y)<2 or area>.94*w*h or any(
                max(0,min(r,R)-max(x,X))*max(0,min(s,S)-max(y,Y))>.75*min(area,(R-X)*(S-Y))
                for X,Y,R,S in used):
            view["flags"].append("checkFeatures")
            continue
        samples=[v for j in range(y,s) for v in p[j*w+x:j*w+r] if v]
        if (len(samples)<.45*area or (kind=="dial" and min(r-x,s-y)<.62*max(r-x,s-y))
                or (kind=="indicator" and min(r-x,s-y)>.17*min(w,h))):
            view["flags"].append("checkFeatures")
            continue
        used.append((x,y,r,s))
        name=("Insert" if kind=="panel" else kind.capitalize())+str(n)
        cx,cy=(x+r-w)*u/2,(h-(y+s)/2)*u
        dx,dy=(r-x)*u,(s-y)*u
        tint=color(rgb(samples))
        z=depth/2
        if kind in ("dial","port","button","indicator"):
            size=min(dx,dy)
            thickness=min(size*.19,depth*.32)
            for suffix,scale,offset,shade in [("Rim",1,0,"#20232e"),("",.79,.48,tint)]:
                if kind=="port":
                    vivid=[v for v in samples if max(v)-min(v)>52 and max(v)>95]
                    if len(vivid)>.2*area:
                        shade=color(rgb(vivid)) if suffix else "#101522"
                parts[name+suffix]=dict(shape="cylinder",rotation=[90,0,0],color=shade,
                      size=[size*scale,thickness,size*scale],position=[cx,cy,z+thickness*offset])
            if kind=="dial":
                parts[name+"Grip"]=dict(shape="box",size=[size*.19,size*.73,thickness*.65],
                     position=[cx,cy,z+thickness*1.26],color="#262b33")
        else:
            thickness=min(width*.009,depth*.07)
            if kind=="panel":
                bright=[v for v in samples if sum(v)>315]
                if .22*area<len(bright)<.5*area and h>w*2.2:
                    tint=color(rgb(bright))
            if kind=="display":
                parts[name+"Frame"]=dict(shape="box",size=[dx,dy,thickness],position=[cx,cy,z+thickness*.45],color="#131b23")
                z+=thickness*.92
                dx,dy=dx*.91,dy*.86
                for part in inserts:
                    px,py,_=part["position"]
                    if abs(px-cx)<dx/2 and abs(py-cy)<dy/2:
                        part["position"][2]=z+thickness
            parts[name]=dict(shape="box",size=[dx,dy,thickness],position=[cx,cy,z+thickness*.45],color=tint)
            if kind=="display" and view.get("method")=="bezel":
                screen_details(view,parts,parts[name],thickness)
                view["flags"].append("staticScreen")
    if used:
        view["flags"].append("estimatedFittings")
