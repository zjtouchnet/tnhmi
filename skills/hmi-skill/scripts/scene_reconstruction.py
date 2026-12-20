"""Optional local depth inference and part-local orthographic volume reconstruction."""
import hashlib
import math
import os
from pathlib import Path
import struct

from scene_sources import require

MODEL = "depth-anything-v2-small.onnx"
DIGEST = "afb6a5c28f3b6bf1618c6e43f02073ef9dfdc70e937502d51603e57b0a1df10c"


def read_stl(path):
    """Binary CAD export, millimetres, Z up. Rotate to Y up without mirroring."""
    require(84 < path.stat().st_size <= 84+50000*50, "Expected binary STL up to 50000 triangles")
    data=path.read_bytes()
    count=struct.unpack_from("<I",data,80)[0]
    require(len(data)==84+50*count and count>0,"Invalid binary STL size")
    index={}
    triangles=[]
    for row in struct.iter_unpack("<12fH",data[84:]):
        for i in (3,6,9):
            x,y,z=row[i:i+3]
            require(all(math.isfinite(a) and abs(a)<1e8 for a in (x,y,z)),"Invalid CAD coordinates")
            triangles.append(index.setdefault((x,z,-y),len(index)))
    ranges=[(min(axis),max(axis)) for axis in zip(*index)]
    size=[(b-a)*.001 for a,b in ranges]
    require(min(size)>0 and max(size)<=1000,"Invalid STL extents (expected mm)")
    center=[(a+b)/2 for a,b in ranges]
    vertices=[[(x-c)*.001 for x,c in zip(point,center)] for point in index]
    return {"CAD":dict(shape="mesh",vertices=vertices,indices=triangles,size=size,
                       position=[0,size[1]/2,0],color="#AEBAC1",metallic=.42,roughness=.38)}


def assets(files):
    result={}
    for file in files:
        key=file.stem.casefold()
        require(key and key not in result and file.suffix.lower() in (".glb",".stl")
                and file.is_file() and not file.is_symlink(),"Supply distinct local GLB or binary STL files")
        result[key]=file
    return result


def model_path():
    home=Path(os.environ.get("LOCALAPPDATA",Path.home()/".local/share"))
    return home/"Touchnet"/"TN-HMI"/"models"/MODEL


class Engine:
    """One lazy session per job, never install packages or load a model from project data."""
    def __init__(self):
        self.session=None
        self.problem=None

    def open(self):
        if self.problem or self.session is not None:
            return
        path=model_path()
        if not path.is_file():
            self.problem="missingDepthModel"
            return
        try:
            require(path.stat().st_size==99060839,"Invalid depth model size")
            blob=path.read_bytes()
            require(hashlib.sha256(blob).hexdigest()==DIGEST,"Invalid depth model digest")
        except (ValueError,OSError):
            self.problem="unverifiedDepthModel"
            return
        try:
            import numpy
            import onnxruntime as rt
            options=rt.SessionOptions()
            options.intra_op_num_threads=min(6,os.cpu_count() or 1)
            self.session=rt.InferenceSession(blob,options,providers=["CPUExecutionProvider"])
        except Exception as exc:
            self.problem="depthRuntimeUnavailable:"+type(exc).__name__

    def depth(self,frame):
        try:
            return self._infer(frame)
        except Exception as exc:
            # The ONNX backend also raises provider-specific exception types.
            raise ValueError("Depth inference failed: "+type(exc).__name__) from exc

    def _infer(self,frame):
        import numpy as np
        w,h,rgba=frame
        rgb=np.frombuffer(rgba,dtype=np.uint8).reshape(h,w,4)[:,:,:3]
        scale=min(518/min(w,h),896/max(w,h))
        H,W=[max(14,round(n*scale/14)*14) for n in (h,w)]
        y,x=np.mgrid[:H,:W]
        a=sample(np,rgb,(x+.5)/W,(y+.5)/H)
        a=((a/255.-[.485,.456,.406])/[.229,.224,.225]).astype(np.float32)
        result=self.session.run(["predicted_depth"],{"pixel_values":a.transpose(2,0,1)[None]})[0][0]
        require(result.shape==(H,W) and np.isfinite(result).all(),"Invalid relative depth")
        return result

    def reconstruct(self,parts,views,photos,designer):
        import scene_refine
        self.open()
        if self.problem:
            return {},dict(fallback=self.problem)
        import numpy as np
        master=next(v for v in views if v.get("parts"))
        protected={row[j] for row in master.get("links",[]) for j in (0,2)}
        maps=[]
        for v in views:
            if v["view"]=="detail":
                continue
            pose=v.get("camera",{"front":[0,0],"rear":[180,0],"side":[-90,0]}.get(v["view"]))
            if pose is None:
                continue
            frame=scene_refine.decode(designer,photos[v["image"].casefold()].read_bytes())
            require(hashlib.sha256(frame[2]).hexdigest()==v["pixelsSha256"],"Source changed before reconstruction")
            maps.append((v,pose,self.depth(frame)))
        changed={}
        used={}
        # Do not carve connectors, supported feet or already modelled turned/open parts.
        for name,p in sorted(parts.items(),key=lambda kv:-math.prod(kv[1]["size"])):
            key,_,suffix=name.rpartition("__")
            if (p["shape"]!="box" or suffix!="body" or any(p.get("rotation",()))
                    or p["position"][1]-p["size"][1]/2<.003 or min(p["size"])<.01):
                continue
            # Leave dimensioned contact surfaces and narrow rails intact.
            if key in protected or min(p["size"])<.13*max(p["size"]):
                continue
            signals=[]
            for v,pose,depth in maps:
                box=v["regions"].get(key)
                if not box:
                    continue
                l,t,r,b=box
                h,w=depth.shape
                if min((r-l)*w,(b-t)*h)<14:
                    continue
                crop=depth[int(t*h):int(b*h),int(l*w):int(r*w)]
                lo,hi=np.percentile(crop,[8,95])
                if hi-lo<max(.001,.015*float(np.ptp(depth))):
                    continue
                signals.append((pose,np.clip((hi-crop)/(hi-lo),0,1),v["image"]))
            if not signals:
                continue
            surface=carve(np,p,signals)
            if surface:
                changed[name]=surface
                used[name]=[s[2] for s in signals]
            if len(changed)>=10:
                break
        return changed,dict(model=MODEL,sha256=DIGEST,method="relativeDepthVolume",views=used,
                            inferredBack=True,frames=len(maps))


def sample(np,a,u,v):
    """Bilinear interpolation at normalized pixel centres."""
    h,w=a.shape[:2]
    x,y=np.clip(u*w-.5,0,w-1),np.clip(v*h-.5,0,h-1)
    i,j=x.astype(int),y.astype(int)
    k,l=np.minimum(w-1,i+1),np.minimum(h-1,j+1)
    dx,dy=x-i,y-j
    if a.ndim==3:
        dx,dy=dx[...,None],dy[...,None]
    return ((1-dx)*a[j,i]+dx*a[j,k])*(1-dy)+((1-dx)*a[l,i]+dx*a[l,k])*dy


def carve(np,part,signals):
    """Intersect projected depth constraints in a part's local metric volume.

    Relative disparity is not a distance. Anchor it to the observed envelope,
    bound relief and keep the central core. Never excavate unseen cavities.
    """
    dims=np.asarray(part["size"])
    resolution=48 if any(len(s)>3 for s in signals) else 24
    cells=np.maximum(9,np.rint(resolution*dims/dims.max()).astype(int))
    step=dims/cells
    axes=[(np.arange(n+2)-(n+1)/2)*d for n,d in zip(cells,step)]
    pts=np.stack(np.meshgrid(*axes,indexing="ij"),axis=-1)
    field=(np.abs(pts)-dims*.5).max(axis=-1)
    for (yaw,pitch),depth,_,*masks in signals:
        a,b=math.radians(yaw),math.radians(pitch)
        ca,sa,cb,sb=math.cos(a),math.sin(a),math.cos(b),math.sin(b)
        basis=np.array([[ca,0,-sa],[-sa*sb,cb,-ca*sb],[sa*cb,sb,ca*cb]])
        u,v,_=np.moveaxis(pts@basis.T,-1,0)
        w,h,d=np.abs(basis)@dims
        disparity=sample(np,depth,.5+u/w,.5-v/h)
        # The closest face along a slanted ray differs from the front
        # supporting plane. Use the slab intersection to avoid clipping corners.
        normal=basis[2]
        travel=np.min([(dim*.5-np.sign(n)*pts[...,i])/abs(n)
                       for i,(dim,n) in enumerate(zip(dims,normal)) if abs(n)>1e-6],axis=0)
        recess=np.maximum(disparity-.08,0)*min(.28*d,.40*dims.min())
        field=np.maximum(field,recess-travel)
        if masks:
            silhouette=sample(np,masks[0],.5+u/w,.5-v/h)
            field=np.maximum(field,(.5-silhouette)*step.min())
    vertices,indices=nets(np,regularize(np,field),step)
    if not indices:
        return None
    # Preserve face anchors and dimensioned extents after carving.
    span=np.ptp(vertices,axis=0)
    if np.any(span<.65*dims):
        return None
    vertices=((vertices-vertices.min(axis=0))/span-.5)*dims
    vertices=vertices.round(7)
    if not closed(np,vertices,indices):
        return None
    result=dict(part,shape="mesh",vertices=vertices.tolist(),indices=indices)
    result.pop("modifiers",None)
    return result


def regularize(np,field):
    """Resolve diagonal-only contacts before emitting dual faces.

    Four crossings of the same grid square would give one edge four
    incident faces. Join the nearer corner, never altering the outside rim.
    """
    field=field.copy()
    epsilon=max(1e-12,float(np.max(np.abs(field)))*1e-5)
    for _ in range(8):
        changed=False
        for axis in range(3):
            f=np.moveaxis(field,axis,0)
            a,b,c,d=f[:,:-1,:-1],f[:,1:,:-1],f[:,1:,1:],f[:,:-1,1:]
            saddle=((a<0)==(c<0)) & ((b<0)==(d<0)) & ((a<0)!=(b<0))
            if not saddle.any():
                continue
            changed=True
            loc=np.nonzero(saddle)
            values=np.stack([p[loc] for p in (a,b,c,d)])
            selected=np.argmin(np.where(values>=0,values,np.inf),axis=0)
            for i,p in enumerate((a,b,c,d)):
                p[tuple(index[selected==i] for index in loc)]=-epsilon
        if not changed:
            break
    return field


def closed(np,vertices,indices):
    """Every edge has two opposite uses and each vertex a single fan."""
    triangles=np.asarray(indices).reshape(-1,3)
    a,b,c=vertices[triangles].transpose(1,0,2)
    if not np.all(np.linalg.norm(np.cross(b-a,c-a),axis=1)>0):
        return False
    links=[{} for _ in vertices]
    for i in range(0,len(indices),3):
        x,y,z=indices[i:i+3]
        for v,u,w in ((x,y,z),(y,z,x),(z,x,y)):
            if u in links[v]:
                return False
            links[v][u]=w
    for ring in links:
        if not ring:
            return False
        start=key=next(iter(ring))
        while key in ring:
            key=ring.pop(key)
        if key!=start or ring:
            return False
    return True


def nets(np,field,step):
    """One surface vertex per crossed cell and a consistently wound quad per edge."""
    shape=np.asarray(field.shape)-1
    total=np.zeros((*shape,3))
    counts=np.zeros(shape,dtype=int)
    faces=[]
    for axis in range(3):
        start,end=[slice(None)]*3,[slice(None)]*3
        start[axis],end[axis]=slice(None,-1),slice(1,None)
        a,b=field[tuple(start)],field[tuple(end)]
        xyz=np.argwhere((a<0)!=(b<0))
        loc=tuple(xyz.T)
        points=xyz.astype(float)
        points[:,axis]+=a[loc]/(a[loc]-b[loc])
        u,v=np.eye(3,dtype=int)[[(axis+1)%3,(axis+2)%3]]
        ring=[xyz-u-v,xyz-v,xyz,xyz-u]
        for cell in ring:
            total[tuple(cell.T)]+=points
            counts[tuple(cell.T)]+=1
        faces.append((ring,a[loc]<0))
    active=counts>0
    vertices=(total[active]/counts[active,None]-shape/2)*step
    ids=np.zeros(shape,dtype=int)
    ids[active]=np.arange(len(vertices))
    indices=[]
    for ring,positive in faces:
        quad=np.stack([ids[tuple(cell.T)] for cell in ring],axis=1)
        quad[~positive]=quad[~positive,::-1]
        indices.extend(quad[:,[0,1,2,0,2,3]].ravel().tolist())
    return vertices,indices



def photo_trial(engine,args,front,side,parts,baseline):
    """Intersect segmented front/side silhouettes with inferred surface depths."""
    import scene_create
    import scene_refine as fit
    engine.open()
    if engine.problem:
        return parts,baseline,dict(fallback=engine.problem)
    import numpy as np
    signals=[]
    targets=[]
    for view,path,pose in ((front,args.front,[0,0]),(side,args.side,[-90,0])):
        if not view:
            continue
        raw=path.read_bytes()
        require(hashlib.sha256(raw).hexdigest()==view["sha256"],"Photo changed while reconstructing")
        frame=fit.decode(args.designer,raw)
        depth=engine.depth(frame)
        h,w=depth.shape
        l,t,r,b=view["box"]
        mask=np.array([p is not None for p in view["pixels"]],dtype=float).reshape(view["h"],view["w"])
        y,x=np.mgrid[:view["h"],:view["w"]]
        crop=sample(np,depth,l+(x+.5)/view["w"]*(r-l),t+(y+.5)/view["h"]*(b-t))
        lo,hi=np.percentile(crop[mask>0],[8,95])
        require(hi-lo>1e-5,"Insufficient depth variation")
        signals.append((pose,np.clip((hi-crop)/(hi-lo),0,1),path.name,mask))
        targets.append(fit.edges(fit.raster(frame,view["box"])))
    body=carve(np,parts["Body"],signals)
    require(body and len(body["indices"])<240000,"Unreliable silhouette volume")
    body["position"]=[0,body["size"][1]/2,0]
    trial={**parts,"Body":body}
    mesh=scene_create.mesh(args.designer,trial)
    distances=[]
    for data in (baseline,mesh):
        scores=[]
        for target,signal in zip(targets,signals):
            image=fit.decode(args.designer,fit.render(args.designer,args.directory.parent,data,signal[0]))
            scores.append(fit.loss(target,fit.edges(fit.raster(image,fit.subject(image)))))
        distances.append(scores)
    accepted=(fit.improved(sum(distances[0]),sum(distances[1]))
              and all(b<=a*1.05 for a,b in zip(*distances)))
    info=dict(model=MODEL,sha256=DIGEST,method="silhouetteDepthVolume",inferredBack=True,
              selected=accepted,distances=distances)
    return (trial,mesh,info) if accepted else (parts,baseline,info)
