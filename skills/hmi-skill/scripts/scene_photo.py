"""Local photo to editable geometry. Keep source pixels out of the project."""
import base64
import hashlib
from pathlib import Path
from statistics import median

from scene_compose import staging, validate_glb, write_json
from scene_native import invoke
from scene_sources import require


def add_arguments(parser):
    parser.add_argument("front", type=Path)
    parser.add_argument("directory", type=Path, help="New folder for GLB, parts and measurement report")
    parser.add_argument("--side", type=Path, help="Upright orthogonal side photo, right edge faces front")
    parser.add_argument("--width", type=float, help="Overall width in metres")
    parser.add_argument("--depth", type=float, help="Overall depth in metres")
    parser.add_argument("--crop", nargs=4, type=float, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"),
                        help="Optional front crop, fractions of oriented image size")
    parser.add_argument("--designer", type=Path)


def regions(grid, w):
    # Connected regions of a single colour class, without diagonal bridging.
    for start, key in enumerate(grid):
        if key is None:
            continue
        grid[start] = None
        group = [start]
        for i in group:
            x = i % w
            for j in (i-w, i+w, i-1 if x else -1, i+1 if x+1 < w else -1):
                if 0 <= j < len(grid) and grid[j] == key:
                    grid[j] = None
                    group.append(j)
        yield group


def bounds(group, w):
    xs = [i % w for i in group]
    return min(xs), min(group)//w, max(xs)+1, max(group)//w+1


def rgb(samples):
    return tuple(int(median(c)) for c in zip(*samples))


def color(c):
    return "#%02x%02x%02x" % c


def enclosure(pixels, w, h):
    """Recover a centred enclosure against a cluttered table from four supported edges."""
    gray = [(p[0]+2*p[1]+p[2])//4 for p in pixels]

    def pair(width, height, stride, row):
        # Vote in slope/intercept space across the middle half of the image.
        scan = range(height//4, 3*height//4, max(1, height//100))
        edges = []
        for y in scan:
            start = row*y
            edges.append([x for x in range(2, width-2) if
                          abs(gray[start+(x-1)*stride]-gray[start+(x+1)*stride]) >= 20])
        candidates = [[], []]
        for k in range(-20, 21):
            slope = k/50
            votes = [0]*width
            for y, points in zip(scan, edges):
                offset = round(slope*(y-height/2))
                for x in {p-offset for p in points}:
                    if 0 <= x < width:
                        votes[x] += 1
            for x, count in enumerate(votes):
                if count >= .52*len(scan) and .14 < abs(x/width-.5) < .47:
                    candidates[int(x > width/2)].append((count/len(scan)+abs(x/width-.5)*.65, x, slope))
        return [max(group)[1:] for group in candidates if group]

    cols = pair(w, h, 1, w)
    rows = pair(h, w, w, 1)
    if len(cols) != 2 or len(rows) != 2:
        return [], []
    (l, dl), (r, dr) = cols
    (t, dt), (b, db) = rows
    def corner(x, dx, y, dy):
        xx = (x+dx*(y-h/2-dy*w/2))/(1-dx*dy)
        return xx, y+dy*(xx-w/2)
    quad = [corner(x, dx, y, dy) for x, dx, y, dy in
            ((l,dl,t,dt),(r,dr,t,dt),(r,dr,b,db),(l,dl,b,db))]
    return [y*w+x for y in range(h) for x in range(w)
            if l+dl*(y-h/2) <= x <= r+dr*(y-h/2) and t+dt*(x-w/2) <= y <= b+db*(x-w/2)], quad


def rectify(quad, pixels, w, h):
    """Map a unit square to the measured plane, keeping straight edges straight."""
    from math import dist
    if any(not (0 <= x < w and 0 <= y < h) for x,y in quad):
        return
    a,b,c,d = quad
    width = round((dist(a,b)+dist(d,c))/2)
    height = round((dist(a,d)+dist(b,c))/2)
    if min(width,height) < 48:
        return
    def cross(u, v):
        return u[0]*v[1]-u[1]*v[0]
    u,v = [[p[k]-c[k] for k in (0,1)] for p in (b,d)]
    delta = [a[k]-b[k]+c[k]-d[k] for k in (0,1)]
    det = cross(u,v)
    if abs(det) < width*height*.3:
        return
    g,j = cross(delta,v)/det,cross(u,delta)/det
    if min(1+g,1+j,1+g+j) < .35:
        return
    def index(x,y):
        den = 1+g*x+j*y
        px,py = [round(((1-x-y)*a[k]+(1+g)*x*b[k]+(1+j)*y*d[k])/den) for k in (0,1)]
        return min(h-1,max(0,py))*w+min(w-1,max(0,px))
    return width,height,[pixels[index((x+.5)/width,(y+.5)/height)][:3]
                         for y in range(height) for x in range(width)]


def segment(data, crop=None, detect_recess=False):
    w, h = data["width"], data["height"]
    raw = base64.b64decode(data["rgba"], validate=True)
    require(len(raw) == w*h*4 and 0 < w <= 768 and 0 < h <= 768, "Invalid decoded photo")
    left, top, right, bottom = crop or (0, 0, 1, 1)
    require(0 <= left < right <= 1 and 0 <= top < bottom <= 1, "Invalid crop")
    # Bound the connected-component search irrespective of original photo resolution.
    pitch = max(1, round(max((right-left)*w, (bottom-top)*h)/320))
    cols, rows = range(int(left*w), int(right*w), pitch), range(int(top*h), int(bottom*h), pitch)
    pixels = [raw[i:i+4] for y in rows for x in cols for i in [4*(y*w+x)]]
    w, h = len(cols), len(rows)
    require(min(w, h) >= 16, "Photo is too small")
    border = [p for i, p in enumerate(pixels) if i % w in (0, w-1) or i//w in (0, h-1)]
    alpha = sum(p[3] < 128 for p in border) > len(border)*.6
    bg = rgb([p[:3] for p in border])

    def distance(p):
        return max(abs(p[c]-bg[c]) for c in range(3))

    noise = median(map(distance, border))
    threshold = max(18, min(95, noise*3+10))
    mask = [1 if p[3] >= 128 and (alpha or distance(p) > threshold) else None for p in pixels]
    groups = sorted(regions(mask, w), key=len, reverse=True)
    method = "alpha" if alpha else "borderContrast"
    subject = groups[0] if groups else []
    flags = []
    # Light backgrounds can bleed through white inserts. Recover a dark,
    # continuous rectangular bezel and exclude a pale pedestal below it.
    if detect_recess and not alpha and min(bg)>210 and len(subject)>.25*w*h:
        dark=[1 if max(c[:3])<92 and c[3]>=128 else None for c in pixels]
        frame=max(regions(dark,w),key=len,default=[])
        if frame:
            l,t,r,b=bounds(frame,w)
            if r-l>b-t and (r-l)*(b-t)>.34*w*h and .06<len(frame)/((r-l)*(b-t))<.65:
                edges=[set() for _ in range(4)]
                for i in frame:
                    x,y=i%w,i//w
                    for j,v in enumerate((x-l,r-1-x,y-t,b-1-y)):
                        if v<3:
                            edges[j].add(y if j<2 else x)
                if all(len(s)>.84*(b-t if j<2 else r-l) for j,s in enumerate(edges)):
                    subject=[y*w+x for y in range(t,b) for x in range(l,r)]
                    method="bezel"
                    flags.append("checkBezel")
    if not alpha and (noise > 15 or len(subject) < w*h*.08):
        outline, quad = enclosure(pixels, w, h)
        if len(outline) > w*h*.12 and len(outline) > len(subject)*.8:
            method = "fourEdges"
            subject = outline
            flags.append("checkPerspective")
    require(len(subject) >= w*h*.015, "No distinct foreground. Crop one object with a clear border")
    x0, y0, x1, y1 = bounds(subject, w)
    a, b = x1-x0, y1-y0
    if detect_recess and method=="borderContrast" and a>1.8*b and len(subject)>.77*a*b:
        # A short, faint cast shadow below a broad straight edge should not
        # turn the whole case into a stair-stepped strip mesh.
        counts=[0]*b
        for i in subject:
            counts[i//w-y0]+=1
        last=max(j for j,n in enumerate(counts) if n>.75*a)
        if .91*b<=last<b-1 and min(counts[last-2:last+1])>.9*a and max(counts[last+1:])<.25*a:
            y1=y0+last+1
            subject=[i for i in subject if i//w<y1]
            b=y1-y0
            flags.append("checkLowerEdge")
    require(min(a, b) >= 10 and len(subject) > a*b*.08, "Insufficient foreground detail")
    touches = sum((x0 == 0, y0 == 0, x1 == w, y1 == h))
    require(touches < 3, "Foreground reaches several image edges. Supply a wider crop")
    if touches:
        flags.append("clipped")
    if not alpha and noise > 15:
        flags.append("unevenBackground")
    if len(groups) > 1 and len(groups[1]) > len(subject)*.15:
        flags.append("multipleObjects")
    local = [None]*(a*b)
    for i in subject:
        local[(i//w-y0)*a+i%w-x0] = pixels[i][:3]
    result = dict(w=a, h=b, pixels=local, coverage=round(len(subject)/(a*b), 4),
                flags=flags, method=method,
                box=[cols[x0]/data["width"], rows[y0]/data["height"],
                     min(1, (cols[x1-1]+pitch)/data["width"]), min(1, (rows[y1-1]+pitch)/data["height"])])
    if detect_recess and method!="bezel" and (method == "fourEdges" or not alpha and not touches and len(subject) == a*b):
        import scene_relief
        rect = rectify(quad, pixels, w, h) if method == "fourEdges" else (a,b,local)
        frame = scene_relief.recess(rect)
        if frame:
            result.update(w=rect[0], h=rect[1], pixels=rect[2], recess=frame, method="rectifiedRecess")
            flags.append("inferredRecess")
    return result


def panels(view):
    w, h, pixels = view["w"], view["h"], view["pixels"]
    # Separate low-contrast rectangular inserts even when their luminance matches the enclosure.
    found = []
    for quantum in (8, 32, None):
        if quantum:
            classes = [tuple(v//quantum for v in p) if p else None for p in pixels]
        else:
            classes = [((p[2]-p[0]+2)//5, (p[1]-p[0]+3)//7) if p else None for p in pixels]
        for g in regions(classes, w):
            if len(g) < max(10, .002*w*h):
                continue
            x, y, r, b = bounds(g, w)
            if (min(x, y, w-r, h-b) < 1 or min(r-x, b-y) < 3 or len(g) < .76*(r-x)*(b-y)
                    or (r-x)*(b-y) > .92*w*h):
                continue
            found.append((len(g), (x, y, r, b), rgb([pixels[i] for i in g])))
    selected = []
    for _, box, tint in sorted(found, reverse=True):
        x, y, r, b = box
        if not any(min(r, R) > max(x, X) and min(b, B) > max(y, Y) for (X, Y, R, B), _ in selected):
            selected.append((box, tint))
        if len(selected) == 16:
            break
    return selected


def build_parts(view, side, width, depth):
    w, h, pixels = view["w"], view["h"], view["pixels"]
    height = width*h/w
    require(.001 <= min(width, height, depth) and max(width, height, depth) <= 1000, "Invalid dimensions")
    if "recess" in view and not side:
        import scene_relief
        return scene_relief.build(view, width, depth)
    # Intersect the front silhouette with the measured side envelope at every height.
    # Each strip is a union of runs. Expose only the faces at a change of occupancy.
    resolution=224 if view.get("accessory") else 96
    nx, ny = min(resolution, w), min(resolution, h)
    def sample(i, source, target):
        return min(source-1, int((i+.5)*source/target))

    spans, cells = [], []
    for j in range(ny):
        row = sample(j, h, ny)*w
        cells.append([pixels[row+sample(i, w, nx)] is not None for i in range(nx)])
        lo, hi = -.5, .5
        if side:
            sw = side["w"]
            k = sample(j, side["h"], ny)*sw
            indices = [i for i, p in enumerate(side["pixels"][k:k+sw]) if p]
            require(indices, "Missing side profile")
            lo, hi = min(indices)/sw-.5, (max(indices)+1)/sw-.5
        spans.append((lo*depth, hi*depth))

    vertices, faces, lookup = [], [], {}
    def quad(points, reverse=False):
        ids = []
        for point in points:
            if point not in lookup:
                lookup[point] = len(vertices)
                vertices.append(list(point))
            ids.append(lookup[point])
        a, b, c, d = ids[::-1] if reverse else ids
        faces.extend((a, b, c, a, c, d))

    def runs(row):
        left = None
        for i, active in enumerate(row+[False]):
            if active and left is None:
                left = i
            elif not active and left is not None:
                yield (left/nx-.5)*width, (i/nx-.5)*width
                left = None

    # For a single contiguous section use a continuous loft. Retain a row
    # whenever either edge would deviate by more than one source pixel.
    sections = []
    if not side:
        for j in range(h):
            xs = [i for i, pixel in enumerate(pixels[j*w:(j+1)*w]) if pixel]
            fill=view.get("method")=="borderContrast" and w>1.8*h and view.get("coverage",0)>.77
            if not xs or len(xs) < (xs[-1]-xs[0]+1)*(.88 if fill else 1):
                sections = []
                break
            sections.append((xs[0], xs[-1]+1))
    if sections:
        keep = {0, h-1}
        pending = [(0, h-1)]
        while pending:
            start, end = pending.pop()
            if end-start < 2:
                continue
            def deviation(j):
                fraction = (j-start)/(end-start)
                return max(abs(v-a-(b-a)*fraction) for a,b,v in zip(sections[start],sections[end],sections[j]))
            split = max(range(start+1, end), key=deviation)
            if deviation(split) > 1:
                keep.add(split)
                pending.extend(((start, split), (split, end)))
        previous = None
        for j in sorted(keep):
            a, b = ((x/w-.5)*width for x in sections[j])
            y = (1-j/(h-1))*height
            l, r = -depth/2, depth/2
            ring = [(a,y,l),(a,y,r),(b,y,r),(b,y,l)]
            if previous is None:
                quad(ring)
            else:
                for i in range(4):
                    quad([previous[i-1], ring[i-1], ring[i], previous[i]])
            previous = ring
        quad(previous, True)

    for j, row in enumerate(cells if not sections else ()):
        l, r = spans[j]
        y, bottom = (1-j/ny)*height, (1-(j+1)/ny)*height
        for a, b in runs(row):
            for z in (l, r):
                quad([(a,bottom,z),(b,bottom,z),(b,y,z),(a,y,z)], z == l)
            for x in (a, b):
                quad([(x,bottom,l),(x,y,l),(x,y,r),(x,bottom,r)], x == a)
        for k, level in ((j-1, y), (j+1, bottom)):
            neighbor = cells[k] if 0 <= k < ny else [False]*nx
            lo, hi = spans[k] if 0 <= k < ny else (l, r)
            for start, end, exposed in ((l, min(r, lo), row), (max(l, hi), r, row),
                                        (max(l, lo), min(r, hi), [c and not n for c, n in zip(row, neighbor)])):
                if end > start:
                    for a, b in runs(exposed):
                        quad([(a,level,start),(a,level,end),(b,level,end),(b,level,start)], k > j)
    require(faces, "Silhouette has no usable area")
    inserts = panels(view) if not side and not view.get("accessory") else []
    outer = [p for i, p in enumerate(pixels) if p and min(i%w, w-1-i%w, i//w, h-1-i//w) < min(w,h)*.08]
    base = rgb(outer or [p for p in pixels if p])
    parts = {"Body": dict(shape="mesh", vertices=vertices, indices=faces, color=color(base),
                          position=[0,0,0], size=[width,height,depth])}
    for n, ((x,y,r,b), tint) in enumerate(inserts, 1):
        thickness = min(width*.003, depth*.05)
        parts[f"Panel{n:02}"] = dict(shape="box", color=color(tint),
            position=[((x+r)/2/w-.5)*width, (1-(y+b)/2/h)*height, depth/2+thickness*.45],
            size=[(r-x)*width/w, (b-y)*height/h, thickness])
    return parts


def run(args):
    target = args.directory.absolute()
    require(target.parent.is_dir() and not target.exists() and not target.is_symlink(), "Choose a new asset directory")
    def identify(path, crop=None):
        require(path.is_file() and 0 < path.stat().st_size <= 32*1024*1024, "Expected a photo up to 32 MiB")
        data = path.read_bytes()
        view = segment(invoke(args.designer, mode="photo", data=base64.b64encode(data).decode()), crop,
                       detect_recess=not args.side)
        view["sha256"] = hashlib.sha256(data).hexdigest()
        return view
    front = identify(args.front, args.crop)
    side = identify(args.side) if args.side else None
    width = 1.0 if args.width is None else args.width
    height = width*front["h"]/front["w"]
    import scene_fittings
    band=scene_fittings.barrel(front) if not side and "recess" not in front else None
    ratio = .075 if "recess" in front else .14 if front["method"]=="bezel" else .3
    if band:
        ratio=(band[1]-band[0])/front["w"]
    depth = args.depth if args.depth is not None else (height*side["w"]/side["h"] if side else width*ratio)
    require(.001 <= min(width,height,depth) and max(width,height,depth)<=1000,"Invalid dimensions")
    if band:
        parts=scene_fittings.rounded_body(front,band,width,depth,build_parts)
        front["flags"].append("inferredRotation")
    elif not side and "recess" not in front:
        parts=scene_fittings.top_projections(front,width,depth,build_parts) or build_parts(front,None,width,depth)
    else:
        parts = build_parts(front, side, width, depth)
    features=getattr(args,"features",[])
    if not side and "recess" not in front and not band:
        scene_fittings.fittings(front,features,parts,width,depth)
    elif features:
        front["flags"].append("checkFeatures")
    glb = base64.b64decode(invoke(args.designer, mode="mesh", parts=parts)["glb"], validate=True)
    validate_glb(glb)
    views = [{k:v for k,v in view.items() if k != "pixels"} for view in (front, side) if view]
    review = sorted({flag for view in views for flag in view["flags"]})
    if args.width is None:
        review.append("assumedScale")
    if args.depth is None:
        review.append("sideEstimatedDepth" if side else "assumedDepth")
    report = dict(views=views, dimensions=[width, height, depth], partNames=list(parts), review=review,
                  approximation="visualHull" if side else "recessedFrame" if "recess" in front else
                                "rotationalBody" if band else "frontExtrusion",
                  glbSha256=hashlib.sha256(glb).hexdigest())
    engine=getattr(args,"engine",None)
    if engine is not None and "Body" in parts and "recess" not in front:
        from scene_reconstruction import photo_trial
        try:
            parts,glb,info=photo_trial(engine,args,front,side,parts,glb)
        except (ValueError,RuntimeError,ImportError,OSError) as exc:
            info=dict(fallback="depthCandidateUnavailable",reason=type(exc).__name__)
        report["glbSha256"]=hashlib.sha256(glb).hexdigest()
        report["reconstruction"]=dict(info,dimensions=[width,height,depth])
        if "fallback" in info:
            report["review"].append(info["fallback"])
    return write_asset(target, parts, glb, report)


def write_asset(target, parts, glb, report=None):
    if report is None:
        report = dict(partNames=list(parts), glbSha256=hashlib.sha256(glb).hexdigest())
    with staging(target.parent, ".photo-") as temp:
        folder = Path(temp)/"asset"
        folder.mkdir()
        (folder/"model.glb").write_bytes(glb)
        write_json(folder/"parts.json", parts)
        report["partsSha256"] = hashlib.sha256((folder/"parts.json").read_bytes()).hexdigest()
        write_json(folder/"recognition.json", report)
        folder.rename(target)
    return dict(success=True, asset=str(target), **report)
