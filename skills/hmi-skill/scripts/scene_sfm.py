"""Offline, explicitly requested COLMAP 4.2.1 capture. No project-supplied commands."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import struct
import subprocess
import time

import scene_compose as compose
from scene_sources import require

EXECUTABLE_SHA256="9418a14c93d4a5eec5eb33ebf48a917403b5faa7ab5d2232f23e50c206d9e427"


def equipment_folders(paths):
    result={}
    for folder in paths:
        key=folder.name.casefold()
        require(key and folder.is_dir() and not folder.is_symlink() and key not in result,
                "Expected distinct local capture folders named by equipment ID or model")
        result[key]=folder
    return result


def executable():
    base=os.environ.get("LOCALAPPDATA")
    require(base and Path(base).is_absolute(),"missingColmap")
    binary=Path(base)/"Touchnet/TN-HMI/tools/colmap-4.2.1/bin/colmap.exe"
    require(binary.is_file() and not binary.is_symlink(),"missingColmap")
    with binary.open("rb") as f:
        require(hashlib.file_digest(f,"sha256").hexdigest()==EXECUTABLE_SHA256,"unverifiedColmap")
    return binary


def stage(folder,root,report):
    images=root/"images"
    images.mkdir()
    entries=[]
    for item in folder.iterdir():
        if item.suffix.lower() in (".jpg",".jpeg",".png"):
            require(item.is_file() and not item.is_symlink(),"invalidCaptureFile")
            entries.append(item)
            require(len(entries)<=120,"splitCaptureOver120")
    report["photos"]=len(entries)
    require(len(entries)>=12,"insufficientCaptureViews")
    total=0
    seen=set()
    signature=hashlib.sha256()
    for i,item in enumerate(sorted(entries,key=lambda p:p.name.casefold())):
        size=item.stat().st_size
        total+=size
        require(0<size<=32*1048576 and total<=1536*1048576,"oversizedCapture")
        data=item.read_bytes()
        require(len(data)==size and data.startswith((b"\xff\xd8\xff",b"\x89PNG\r\n\x1a\n")),"invalidCaptureFile")
        digest=hashlib.sha256(data).digest()
        if digest in seen:
            continue
        signature.update(digest)
        seen.add(digest)
        (images/(f"{i:04d}"+item.suffix.lower())).write_bytes(data)
    report.update(uniquePhotos=len(seen),imagesSha256=signature.hexdigest())
    require(len(seen)>=12,"insufficientDistinctViews")


def qualify(report,log):
    for field,key in (("Registered images","registered"),("Points","points"),
                      ("Mean reprojection error","reprojectionPx"),("Mean track length","trackLength")):
        match=re.search(re.escape(field)+r": ([0-9.]+)",log)
        require(match,"invalidReconstructionReport")
        report[key]=(int if key in ("registered","points") else float)(match[1])
    require(report["registered"]>=max(10,.75*report["uniquePhotos"]),"lowRegistration")
    require(report["points"]>=400 and report["trackLength"]>=2.5,"weakFeatureTracks")
    require(report["reprojectionPx"]<=1.5,"largeReprojectionError")


def runner(root,binary,report):
    deadline=time.monotonic()+1800
    def run(command,*argv):
        started=time.monotonic()
        require(started<deadline,"captureTimeLimit")
        report["stage"]=command
        with (root/"step.log").open("w+b") as log:
            p=subprocess.run([str(binary),command,"--log_target","stderr",*argv],cwd=root,
                             stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,
                             timeout=deadline-started,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            require(p.returncode==0,command+"Failed")
            log.seek(max(0,log.tell()-4096))
            return log.read().decode("utf8",errors="replace")
    return run


def measure(root,run,report):
    (root/"sparse").mkdir()
    db=["--database_path","sfm.db"]
    run("feature_extractor",*db,"--image_path","images","--ImageReader.single_camera","1",
        "--FeatureExtraction.max_image_size","1600","--FeatureExtraction.num_threads","6")
    run("exhaustive_matcher",*db,"--FeatureMatching.num_threads","6")
    run("mapper",*db,"--image_path","images","--output_path","sparse","--Mapper.num_threads","7",
        "--Mapper.multiple_models","0","--Mapper.min_model_size","6","--Mapper.random_seed","0")
    require((root/"sparse/0/images.bin").is_file(),"noRegisteredModel")
    qualify(report,run("model_analyzer","--path","sparse/0"))
    run("image_undistorter","--input_path","sparse/0","--image_path","images","--output_path","dense",
        "--max_image_size","1152","--num_patch_match_src_images","7","--num_threads","6")
    run("model_converter","--input_path","dense/sparse","--output_path","dense","--output_type","TXT")
    import numpy as np
    cameras,rotations,_=camera_table(np,root/"dense")
    orientation(np,cameras,rotations)
    run("patch_match_stereo","--workspace_path","dense","--PatchMatchStereo.num_samples","8",
        "--PatchMatchStereo.num_iterations","3","--PatchMatchStereo.window_step","2",
        "--PatchMatchStereo.num_threads","5")
    run("stereo_fusion","--workspace_path","dense","--output_path","cloud.ply",
        "--StereoFusion.min_num_pixels","3","--StereoFusion.num_threads","6")


def camera_table(np,root):
    centers=[]
    rotations=[]
    names=[]
    with (root/'images.txt').open(encoding='utf8') as f:
        for row in f:
            if row.startswith('#'):continue
            fields=row.split()
            next(f)
            w,x,y,z,tx,ty,tz=map(float,fields[1:8])
            R=np.array([[1-2*(y*y+z*z),2*(x*y-w*z),2*(x*z+w*y)],
                        [2*(x*y+w*z),1-2*(x*x+z*z),2*(y*z-w*x)],
                        [2*(x*z-w*y),2*(y*z+w*x),1-2*(x*x+y*y)]])
            centers.append(-R.T@[tx,ty,tz])
            rotations.append(R)
            names.append(fields[9])
    return np.array(centers),np.array(rotations),names

def orientation(np,c,r):
    # Optical right axes remain horizontal even if the lens pitches down.
    up=np.linalg.svd(r[:,0],full_matrices=False)[2][-1]
    if up@np.mean(r[:,1],axis=0)>0:up=-up
    require(np.median(np.abs(r[:,0]@up))<.15,"excessiveCameraRoll")
    def flat(v):return v-np.outer(v@up,up)
    rays=flat(r[:,2])
    lengths=np.linalg.norm(rays,axis=1,keepdims=True)
    require(lengths.min()>.05,"verticalCapture")
    rays/=lengths
    side=np.cross(up,rays)
    mid=np.linalg.lstsq(side,(side*c).sum(axis=1),rcond=None)[0]
    mid+=np.median(c@up)*up
    pos=flat(c-mid)
    _,_,vh=np.linalg.svd(pos,full_matrices=False)
    right=vh[0]
    azimuth=np.sort(np.arctan2(pos@vh[0],pos@vh[1]))
    require(np.max(np.diff(np.r_[azimuth,azimuth[0]+2*np.pi]))<np.pi*.85,"incompleteOrbit")
    if right@r[0,0]<0:right=-right
    return mid,np.stack([right,up,np.cross(right,up)],axis=1)


def header(path):
    with path.open("rb") as f:
        data=f.read(4096)
    end=data.find(b"end_header")
    require(end>0 and b"format binary_little_endian 1.0" in data[:end],"invalidPly")
    head=data[:data.index(b"\n",end)+1]
    def count(key):
        found=re.search(b"element "+key+rb" (\d+)\r?\n",head)
        return int(found[1]) if found else 0
    return head,count(b"vertex"),count(b"face")


def cluster(np,points,radius):
    """Find the dominant above-floor footprint, retaining thin attached pipes."""
    sample=points[::max(1,len(points)//150000)]
    cells=np.rint(sample[:,[0,2]]*(50/radius)).astype(int)
    occupied,counts=np.unique(cells,axis=0,return_counts=True)
    grid={tuple(p):n for p,n in zip(occupied,counts) if n>=max(2,len(sample)//30000)}
    best=[]
    score=0
    while grid:
        p,n=grid.popitem()
        group=[p]
        for x,z in group:
            for i in range(x-1,x+2):
                for j in range(z-1,z+2):
                    weight=grid.pop((i,j),0)
                    if weight:
                        n+=weight
                        group.append((i,j))
        if n>score:
            best,score=group,n
    require(len(best)>=35 and score>.18*len(sample),"ambiguousSubject")
    xy=np.array(best)*(radius/50)
    center=xy.mean(axis=0)
    basis=np.linalg.svd(xy-center,full_matrices=False)[2][0]
    if basis[0]<0:basis=-basis
    x,z=basis
    axes=np.array([[x,0,-z],[0,1,0],[z,0,x]])
    bounds=(xy-center)@axes[[0,2]][:,[0,2]]
    coords=(points-[center[0],0,center[1]])@axes
    lower,upper=np.percentile(bounds,[.2,99.8],axis=0)
    mask=np.all((coords[:,[0,2]]>=lower-radius*.035)&(coords[:,[0,2]]<=upper+radius*.035),axis=1)
    return axes,mask


def floor_plane(np,level):
    """Deterministic robust fit of the dominant plane below the lens."""
    rng=np.random.default_rng(137)
    level=level[::max(1,len(level)//15000)]
    best=len(level)*.25
    model=None
    for _ in range(96):
        a,b,c=level[rng.choice(len(level),3,replace=False)]
        axis=np.cross(b-a,c-a)
        if abs(axis[1])<=.95*np.linalg.norm(axis):
            continue
        axis/=axis[1]
        offset=a@axis
        hits=np.abs(level@axis-offset)<.009
        if hits.sum()>best:
            best=hits.sum()
            model=level[hits]
    if model is None:
        return None
    uv=model[:,[0,2]]
    if np.linalg.svd(uv-uv.mean(axis=0),compute_uv=False)[-1]<.06*math.sqrt(len(model)):
        return None
    x,z,offset=np.linalg.lstsq(np.c_[uv,np.ones(len(model))],model[:,1],rcond=None)[0]
    return np.array([-x,1,-z]),offset


def isolate(np,root,report):
    cameras,rotations,_=camera_table(np,root/"dense")
    mid,axes=orientation(np,cameras,rotations)
    c=(cameras-mid)@axes
    radius=np.median(np.linalg.norm(c[:,[0,2]],axis=1))
    require(radius>1e-6,"degenerateOrbit")
    path=root/"cloud.ply"
    head,n,_=header(path)
    report["densePoints"]=n
    require(6000<=n<=15000000 and len(head)+27*n==path.stat().st_size,"invalidCloud")
    dtype=[("p","<f4",3),("normal","<f4",3),("rgb","u1",3)]
    raw=np.fromfile(path,dtype=dtype,count=n,offset=len(head))
    # Limit the reconstruction to the inside of the capture path.
    sample=(raw["p"]-mid).astype("f")@axes.astype("f")
    indices=np.flatnonzero((np.abs(sample)<radius*1.8).all(axis=1))
    for a in np.arange(16)*math.pi/8:
        x,z=math.cos(a),math.sin(a)
        limit=np.percentile(c[:,0]*x+c[:,2]*z,96)*.93
        row=sample[indices]
        indices=indices[row[:,0]*x+row[:,2]*z<limit]
    require(len(indices)>5000,"sparseInterior")
    pts=sample[indices]
    level=pts[(np.abs(raw["normal"][indices]@axes[:,1])>.91)&(pts[:,1]<-.05*radius)]
    floor=floor_plane(np,level/radius) if len(level)>max(200,.025*len(pts)) else None
    report["groundRemoved"]=floor is not None
    if floor is not None:
        axis,offset=floor
        indices=indices[pts@axis>radius*(offset+.014)]
        up=axis/np.linalg.norm(axis)
        forward=np.cross([1,0,0],up)
        forward/=np.linalg.norm(forward)
        axes=axes@np.stack([np.cross(up,forward),up,forward],axis=1)
        sample=(raw["p"]-mid).astype("f")@axes.astype("f")
    require(len(indices)>4500,"tooFewForegroundPoints")
    transform,inside=cluster(np,sample[indices],radius)
    axes=axes@transform
    keep=indices[inside]
    require(len(keep)>=4500,"poorCapture")
    report["objectPoints"]=len(keep)
    with (root/"object.ply").open("wb") as f:
        f.write(head.replace(b"vertex %d"%n,b"vertex %d"%len(keep)))
        raw[keep].tofile(f)
    return axes


SURFACES={"paint":(.08,.54),"steel":(.74,.34),"brushed":(.64,.46),"mixed":(.18,.5)}


def textured(np,root,axes,width,material,report):
    folder=root/"atlas"
    path=folder/"mesh.ply"
    head,n,m=header(path)
    require(400<=n<=500000 and 800<=m<=250000 and b"texcoord" in head
            and len(head)+n*12+m*38==path.stat().st_size,"invalidAtlasMesh")
    vertices=np.fromfile(path,dtype="<f4",count=3*n,offset=len(head)).reshape(-1,3)@axes
    dtype=[("count","u1"),("face","<i4",3),("size","u1"),("uv","<f4",(3,2))]
    faces=np.fromfile(path,dtype=dtype,count=m,offset=len(head)+n*12)
    ids=faces["face"]
    uv=faces["uv"].copy()
    require(np.all(faces["count"]==3) and np.all(faces["size"]==6)
            and ids.min()>=0 and ids.max()<n and np.isfinite(vertices).all()
            and np.isfinite(uv).all() and uv.min()>=-.001 and uv.max()<=1.001,"invalidMeshData")
    extent=np.ptp(vertices,axis=0)
    require(extent.min()>1e-7 and width>0 and width<=1000,"invalidScanScale")
    vertices-=(vertices.max(axis=0)+vertices.min(axis=0))/2
    vertices[:,1]+=extent[1]/2
    vertices*=width/extent[0]
    require(np.ptp(vertices,axis=0).max()<=1000,"invalidScanScale")
    # Smooth connected surfaces before splitting UV seams. Preserve sharp panel transitions.
    a,b,c=vertices[ids].transpose(1,0,2)
    normal=np.cross(b-a,c-a)
    lengths=np.linalg.norm(normal,axis=1)
    good=lengths>width*width*1e-13
    require(good.mean()>.97,"degenerateMesh")
    ids,uv,normal=ids[good],uv[good],normal[good]
    weights=lengths[good]
    normal/=weights[:,None]
    averaged=np.zeros_like(vertices)
    for row in ids.T:
        np.add.at(averaged,row,normal*np.sqrt(weights[:,None]))
    averaged/=np.maximum(1e-20,np.linalg.norm(averaged,axis=1,keepdims=True))
    norms=averaged[ids]
    norms=np.where((norms*normal[:,None,:]).sum(axis=2,keepdims=True)>.72,norms,normal[:,None,:])
    coverage=float(weights[np.ptp(uv,axis=1).max(axis=1)>1e-7].sum()/weights.sum())
    require(coverage>.65,"poorTextureCoverage")
    uv[:,:,1]=1-uv[:,:,1]  # COLMAP writes bottom-left PLY UVs. glTF starts at the top.
    atlas=folder/"texture.png"
    require(atlas.stat().st_size<64*1048576,"atlasTooLarge")
    image=atlas.read_bytes()
    require(image.startswith(b"\x89PNG\r\n\x1a\n") and len(image)>32,"invalidTexture")
    shape=struct.unpack_from(">II",image,16)
    require(min(shape)>0 and max(shape)<=8192,"atlasTooLarge")
    report.update(triangles=len(ids),texturePixels=shape,textureCoverage=round(coverage,5),
                  material=material,widthM=width,dimensionsM=np.ptp(vertices,axis=0).round(5).tolist())
    return glb(np,vertices[ids],norms,uv,image,material)


def glb(np,points,normals,uv,image,material):
    binary=bytearray()
    views=[]
    accessors=[]
    def append(data):
        views.append(dict(buffer=0,byteOffset=len(binary),byteLength=len(data)))
        binary.extend(data)
        binary.extend(b"\0"*(-len(binary)%4))
    for array in (points,normals,uv):
        values=array.astype("<f4").reshape(-1,array.shape[-1])
        acc=dict(bufferView=len(views),componentType=5126,count=len(values),type="VEC"+str(values.shape[1]))
        if not accessors:
            acc.update(min=values.min(axis=0).tolist(),max=values.max(axis=0).tolist())
        accessors.append(acc)
        append(values.tobytes())
    append(image)
    metal,rough=SURFACES[material]
    pbr=dict(baseColorTexture=dict(index=0),metallicFactor=metal,roughnessFactor=rough)
    primitive=dict(attributes=dict(POSITION=0,NORMAL=1,TEXCOORD_0=2),material=0)
    doc=dict(asset=dict(version="2.0"),scene=0,scenes=[dict(nodes=[0])],nodes=[dict(mesh=0,name="Survey")],
             meshes=[dict(primitives=[primitive])],materials=[dict(name=material,doubleSided=True,pbrMetallicRoughness=pbr)],
             images=[dict(bufferView=3,mimeType="image/png")],textures=[dict(source=0)],
             buffers=[dict(byteLength=len(binary))],bufferViews=views,accessors=accessors)
    meta=json.dumps(doc,allow_nan=False,separators=(",",":")).encode()
    meta+=b" "*(-len(meta)%4)
    return (struct.pack("<4sIII4s",b"glTF",2,28+len(meta)+len(binary),len(meta),b"JSON")
            +meta+struct.pack("<I4s",len(binary),b"BIN\0")+binary)


def finish(np,root,run,width,material,report):
    axes=isolate(np,root,report)
    run("poisson_mesher","--input_path","object.ply","--output_path","raw.ply",
        "--PoissonMeshing.depth","10","--PoissonMeshing.trim","7","--PoissonMeshing.num_threads","7")
    _,_,count=header(root/"raw.ply")
    require(800<=count<=12000000,"invalidSurface")
    surface="raw.ply"
    if count>160000:
        run("mesh_simplifier","--input_path",surface,"--output_path","surface-lite.ply",
            "--MeshSimplification.target_face_ratio",str(160000/count),"--MeshSimplification.num_threads","6")
        surface="surface-lite.ply"
    run("mesh_texturer","--workspace_path","dense","--input_path",surface,"--output_path","atlas",
        "--MeshTextureMapping.num_threads","6","--MeshTextureMapping.texture_scale_factor","0.85")
    data=textured(np,root,axes,width,material,report)
    compose.validate_glb(data)
    return data


def capture(folder,path,width,material):
    report=dict(method="COLMAP-4.2.1",selected=False,stage="input",assumedScale=not width)
    start=time.monotonic()
    try:
        width=float(width or 1)
        require(math.isfinite(width) and 0<width<=1000,"invalidScanScale")
        require(material in SURFACES,"unknownSurface")
        with compose.staging(path.parent,".sfm-") as root:
            stage(folder,root,report)
            binary=executable()
            import numpy as np
            run=runner(root,binary,report)
            measure(root,run,report)
            data=finish(np,root,run,width,material,report)
        path.write_bytes(data)
        report.update(selected=True,stage="complete",meshSha256=hashlib.sha256(data).hexdigest())
    except (ValueError,ImportError,RuntimeError,OSError,subprocess.TimeoutExpired) as exc:
        report["fallback"]=str(exc)[:80] if type(exc) is ValueError else type(exc).__name__
    report["seconds"]=round(time.monotonic()-start,2)
    return report
