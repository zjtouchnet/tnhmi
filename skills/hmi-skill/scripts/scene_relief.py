"""Recover recessed rectangular panels from an oriented plane, in image fractions."""
from statistics import median


def edges(gray, n, m, stride, row):
    # Long edges must be supported across the panel, not just by one dark mark.
    return [sum(abs(gray[i*stride+k*row]-gray[(i-1)*stride+k*row]) >= 16
                for k in range(m//8, m-m//8))/(m-2*(m//8)) for i in range(1,n)]


def recess(rect):
    if not rect:
        return
    w,h,pixels = rect
    gray = [sum(c)//3 for c in pixels]
    frame = []
    for n,m,stride,row in ((w,h,1,w),(h,w,w,1)):
        strength = [0]+edges(gray,n,m,stride,row)
        for end in (False,True):
            # Prefer the first continuous transition inwards from the rim.
            indices = [n-i if end else i for i in range(max(4,n//32),n//5)]
            candidates = [i for i in indices if strength[i] >= .37]
            if not candidates:
                return
            first = candidates[0]
            frame.append(max((i for i in candidates if abs(i-first)<=2),key=strength.__getitem__))
    l,r,t,b = frame
    center = median(gray[y*w+x] for x in range(w//3,2*w//3) for y in range(h//3,2*h//3))
    rim = median(gray[(t//2)*w+x] for x in range(l,r))
    # Solid dark display windows must stay inserts, not become inferred cavities.
    if abs(center-rim)>54 or center<48:
        return
    shadows = []
    for line in ([gray[y*w+x] for y in range(t,b) for x in range(l,l+5)],
                 [gray[y*w+x] for y in range(t,b) for x in range(r-5,r)],
                 [gray[y*w+x] for y in range(t,t+5) for x in range(l,r)],
                 [gray[y*w+x] for y in range(b-5,b) for x in range(l,r)]):
        shadows.append(median(line)<center-24)
    if sum(shadows)>=2:
        return frame


def build(view,width,depth):
    from scene_photo import rgb,color,regions,bounds
    w,h,pixels = view['w'],view['h'],view['pixels']
    l,r,t,b = view['recess']
    unit = width/w
    back,front = -depth/2,depth/2
    floor = back+depth*.21
    gray = [sum(c)//3 for c in pixels]
    parts = {}
    base = rgb(pixels)
    def tint(factor):
        return color(tuple(min(255,round(k*factor)) for k in base))
    def block(name,x,y,x1,y1,z,z1,shade=1,bevel=0):
        if x1<=x or y1<=y:
            return
        size=[(x1-x)*unit,(y1-y)*unit,z1-z]
        part=dict(shape='box',size=size,position=[((x+x1-w)*.5)*unit,(h-(y+y1)*.5)*unit,(z+z1)*.5],
                  color=tint(shade),roughness=.72)
        if bevel:
            part['modifiers']=[dict(type='BEVEL',width=min(min(size)*.24,bevel*unit),segments=2)]
        parts[name]=part
    block('Body',l,t,r,b,back,floor,1.07)
    # Subdivide the rim around each detected slot. These are open from both sides.
    for name,x0,y0,x1,y1 in [('Top',0,0,w,t),('Bottom',0,b,w,h),('Left',0,t,l,b),('Right',r,t,w,b)]:
        a=x1-x0
        mask=[]
        for y in range(y0,y1):
            for x in range(x0,x1):
                lum=gray[y*w+x]
                mask.append(1 if lum < min(100,median(gray[y*w+max(0,x-8):y*w+min(w,x+9)])*.7)
                            or lum < 55 else None)
        holes=[]
        for group in regions(mask,a):
            x,y,u,v=bounds(group,a)
            if min(x,y,a-u,y1-y0-v)<2 or min(u-x,v-y)<2 or len(group)<5:
                continue
            if min(x+x0,y+y0,w-u-x0,h-v-y0)<min(w,h)*.027:
                continue
            if (u-x)*(v-y)>a*(y1-y0)*.12:
                continue
            if u-x<v-y:
                x=max(1,u-(v-y))
            holes.append((x+x0,y+y0,u+x0,v+y0))
        holes=sorted(holes)[:8]
        if not holes:
            block('Rim'+name,x0,y0,x1,y1,back,front,1.09,.8)
            continue
        cuts=sorted({x0,x1,*(q for x,_,u,_ in holes for q in (x,u))})
        for i,(x,u) in enumerate(zip(cuts,cuts[1:])):
            cursor=y0
            for y,v in sorted((y,v) for X,y,U,v in holes if X<=x and U>=u):
                block(f'Rim{name}_{i}_{cursor}',x,cursor,u,y,back,front,1.09)
                cursor=max(cursor,v)
            block(f'Rim{name}_{i}_{cursor}',x,cursor,u,y1,back,front,1.09)
        view.setdefault('slots',[]).extend(holes)
        # Recess the dark inside edge without covering the opening.
        for j,(x,y,u,v) in enumerate(holes):
            e=min(.75,(v-y)*.15)
            block(f'Slot{name}{j}Edge',x,y,u,y+e,back,front,.35)
            block(f'Slot{name}{j}Side',u-e,y+e,u,v,back,front,.45)

    for name,x,y,u,v in [('Top',1,1,w-1,1.65),('Base',1,h-1.65,w-1,h-1),
                         ('Left',1,1.65,1.65,h-1.65),('Right',w-1.65,1.65,w-1,h-1.65)]:
        block('Bead'+name,x,y,u,v,front-unit*.15,front+unit*.2,.65)

    # Trace longitudinal ribs and seams from local contrast. Group contiguous
    # dark valleys so a wide shadow creates one edge, not dozens of parts.
    def valley(stride,row,lo,hi,start,end):
        points=[]
        for x in range(lo+2,hi-2):
            delta=[max(gray[y*row+(x-2)*stride],gray[y*row+(x+2)*stride])-gray[y*row+x*stride]
                   for y in range(start,end)]
            if sum(d>=10 for d in delta)>.43*len(delta):
                if points and points[-1][-1]==x-1:
                    points[-1].append(x)
                else:
                    points.append([x])
        return [(g[0]+g[-1])/2 for g in points[:24]]
    lines=valley(1,w,l,r,t+4,b-4)
    seams=valley(w,1,t,b,l+4,r-4)
    for i,y in enumerate(seams):
        block(f'Seam{i:02}',l,y-.45,r,y+.45,floor,floor+depth*.03,.52)
    inset=[l,r]
    for side in ('Left','Right'):
        near=[x for x in lines if 0 < (x-l if side=='Left' else r-x)<(r-l)*.18]
        # A raised rail lies between grooves. Exclude the broad dark troughs.
        spans=[]
        for x,u in zip(near,near[1:]):
            if .018*w<u-x<.1*w:
                mid=int((x+u)/2)
                light=median(gray[y*w+mid] for y in range(t+3,b-3))
                if light>sum(base)*.25:
                    spans.append((light,x,u))
        if not spans:
            continue
        _,x,u=max(spans)
        inset[int(side=='Right')]=u if side=='Left' else x
        block('Rail'+side,x,t,u,b,floor,front-depth*.09,1.17,.6)
        block('Trough'+side,min(near)-1,t,max(near)+1,b,floor,floor+depth*.06,.48)
        for j,edge in enumerate((x,u)):
            block(f'Lip{side}{j}',edge-.45,t,edge+.45,b,floor,front-depth*.07,.8)
        # Follow visible diagonal grooves only. Local contrast suppresses the
        # broad illumination gradient on slanted photographs.
        for direction in (-1,1):
            span=int(u-x)-2
            last=t-span
            for y in range(t+2,b-span-2):
                offsets=[(y+(i if direction>0 else span-1-i))*w+int(x)+1+i for i in range(span)]
                if y-last<span*.55 or sum(gray[k-2*w]+gray[k+2*w]-2*gray[k]>11
                                         for k in offsets)<span*.42:
                    continue
                last=y
                name=f'Groove{side}{direction}_{y}'
                mid=(x+u)/2
                block(name,mid-span*.7,y+span*.5-.23,mid+span*.7,y+span*.5+.23,
                      front-depth*.095,front-depth*.08,.65)
                parts[name]['rotation']=[0,0,-45*direction]
    for i,x in enumerate(lines):
        if inset[0]+1<x<inset[1]-1:
            block(f'Channel{i:02}',x-.38,t,x+.38,b,floor,floor+depth*.035,.56)
    for i,y in enumerate(seams):
        if not (.08*(b-t)<b-y<.24*(b-t)):
            continue
        # Preserve the span of a horizontal ledge, rather than filling the panel.
        row=int(y)
        hits=[x for x in range(int(inset[0]),int(inset[1]))
              if max(gray[k*w+x] for k in range(row-2,row+3))-
                 min(gray[k*w+x] for k in range(row-2,row+3))>16]
        if len(hits)>.25*w:
            block(f'Ledge{i}',hits[len(hits)//18],y,hits[-len(hits)//18],b,floor,front-depth*.4,.95,1.2)
    # Compact inset details retain their individual positions and remain editable.
    mask=[]
    for i,lum in enumerate(gray):
        x,y=i%w,i//w
        inside=inset[0]+4<x<inset[1]-4 and t+4<y<b-4
        mask.append(1 if inside and max(gray[i-3],gray[i+3],gray[i-3*w],gray[i+3*w])-lum>36 else None)
    details=[]
    for group in regions(mask,w):
        x,y,u,v=bounds(group,w)
        if 6<=len(group) and max(u-x,v-y)<min(w,h)*.22 and min(u-x,v-y)>=3:
            details.append((len(group),x,y,u,v))
    # Group nearby cutouts into a single raised carrier while retaining
    # isolated round fastening features as separate parts.
    clusters=[]
    for _,x,y,u,v in sorted(details,reverse=True)[:40]:
        nearby=[q for q in details if abs(q[1]+q[3]-x-u)<.22*w and abs(q[2]+q[4]-y-v)<.29*h]
        if len(nearby)<4:
            continue
        rect=min(q[1] for q in nearby)-1,min(q[2] for q in nearby)-1,max(q[3] for q in nearby)+1,max(q[4] for q in nearby)+1
        if any(min(rect[2],c)>max(rect[0],a) and min(rect[3],d)>max(rect[1],b0) for a,b0,c,d in clusters):
            continue
        block(f'Carrier{len(clusters)}',*rect,floor,floor+depth*.29,1.19,1)
        clusters.append(rect)
    for i,(_,x,y,u,v) in enumerate(sorted(details,reverse=True)[:40]):
        if any(x-1<=z<=u+1 for z in lines) or any(y<=z<=v for z in seams):
            continue
        if any(a<=x and b0<=y and c>=u and d>=v for a,b0,c,d in clusters):
            block(f'Cutout{i:02}',x,y,u,v,floor+depth*.29,floor+depth*.3,.4)
            continue
        block(f'Inset{i:02}',x,y,u,v,floor,floor+depth*.12,.61,.35)
        if max(u-x,v-y)<.04*w and .45<(u-x)/(v-y)<2.2:
            block(f'Boss{i:02}',x+.45,y+.45,u-.2,v-.2,floor+depth*.12,floor+depth*.47,1.12,1)
            boss=parts[f'Boss{i:02}']
            boss.pop('modifiers')
            boss['size'][1],boss['size'][2]=boss['size'][2],boss['size'][1]
            boss.update(shape='cylinder',rotation=[90,0,0],segments=16)
    return parts
