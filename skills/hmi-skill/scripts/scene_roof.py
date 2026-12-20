"""Reversible, opt-in roof hypothesis for native survey GLBs. Never seal arbitrary holes."""
import hashlib
import json
import struct

import scene_compose as compose
from scene_sources import require


def strips(np,vertices,interval):
    """Find opposed upper rim tracks with a persistent void between them."""
    low=vertices.min(0)
    extent=np.ptp(vertices,axis=0)
    require(np.isfinite(vertices).all() and min(extent)>1e-5,"Invalid survey extents")
    length,across=(0,2) if extent[0]>=extent[2] else (2,0)
    norm=(vertices-low)/extent
    high=norm[norm[:,1]>.72][:,[length,1,across]]
    count=96
    samples=[]
    for i in range(count+1):
        x=i/count
        if not interval[0]<=x<=interval[1]:
            continue
        band=high[abs(high[:,0]-x)<1.4/count]
        if len(band)<18:
            continue
        sides=[]
        for mask in (band[:,2]<.39,band[:,2]>.61):
            edge=band[mask]
            if len(edge)<5:
                break
            y=np.quantile(edge[:,1],.97)
            rim=edge[edge[:,1]>=y-.045]
            sides.append((y,np.median(rim[:,2])))
        if len(sides)!=2:
            continue
        (a,l),(b,r)=sides
        if min(a,b)<.79 or abs(a-b)>.14 or r-l<.3:
            continue
        middle=band[(band[:,2]>l+.2*(r-l))&(band[:,2]<r-.2*(r-l))]
        occupied=len(set((middle[middle[:,1]>min(a,b)-.06,2]*20).astype(int)))
        samples.append((i,a,l,b,r,occupied<3))
    # Dampen scan noise locally, without smoothing over a change in section.
    def smooth(row):
        close=[s[1:5] for s in samples if abs(s[0]-row[0])<=2 and
               max(abs(s[k]-row[k]) for k in range(1,5))<.09]
        return (row[0],*np.mean(close,axis=0),row[5])
    samples=list(map(smooth,samples))
    faces=[]
    for j in range(len(samples)-1):
        s,t=samples[j:j+2]
        if t[0]-s[0]>3 or max(abs(s[k]-t[k]) for k in range(1,5))>.16:
            continue
        near=samples[max(0,j-2):j+4]
        if sum(v[5] and abs(v[0]-s[0])<=3 for v in near)<2:
            continue
        # Lower the inferred surface below measured edges. Retain steps in the roofline.
        def section(row):
            u,a,l,b,r,_=row
            points=[]
            for h,z in ((a,l),((a+b)*.5+.014,(l+r)*.5),(b,r)):
                pt=np.zeros(3)
                pt[length],pt[1],pt[across]=u/count,h-.012,z
                points.append(pt*extent+low)
            return points
        left,right=section(s),section(t)
        for k in range(2):
            faces.extend([[left[k],left[k+1],right[k]],[right[k],left[k+1],right[k+1]]])
    return np.asarray(faces,dtype="<f4").reshape(-1,3,3)


def close(data,designer,interval):
    try:
        import numpy as np
    except ImportError as exc:
        raise ValueError("Survey repair requires the optional NumPy capture environment") from exc
    import scene_sfm
    import scene_refine
    doc=compose.validate_glb(data)
    binary=data[28+struct.unpack_from("<I",data,12)[0]:]
    invalid="Use an unmodified native Survey GLB for --closed-top"
    require(doc["nodes"]==[dict(mesh=0,name="Survey")] and len(binary)>0,invalid)
    try:
        count=doc["accessors"][0]["count"]
        size=doc["bufferViews"][3]["byteLength"]
        material=doc["materials"][0]["name"]
    except (KeyError,IndexError,TypeError) as exc:
        raise ValueError(invalid) from exc
    require(type(count) is int and 2400<=count<=750000 and count%3==0 and len(binary)>32*count,invalid)
    points=np.frombuffer(binary,"<f4",count=count*3).reshape(-1,3)
    normals=np.frombuffer(binary,"<f4",count=count*3,offset=count*12).reshape(-1,3)
    uv=np.frombuffer(binary,"<f4",count=count*2,offset=count*24).reshape(-1,2)
    require(type(size) is int and size>32 and size<=len(binary)-32*count,invalid)
    atlas=binary[32*count:32*count+size]
    require(isinstance(material,str) and material in scene_sfm.SURFACES and np.isfinite(uv).all() and np.isfinite(normals).all()
            and np.isfinite(points).all() and atlas.startswith(b"\x89PNG\r\n\x1a\n")
            and max(struct.unpack_from(">II",atlas,16))<=8192
            and scene_sfm.glb(np,points,normals,uv,atlas,material)==data,invalid)
    report=dict(sourceSha256=hashlib.sha256(data).hexdigest(),addedTriangles=0,inferred=False,interval=interval)
    faces=strips(np,points,interval)
    if not len(faces):
        return data,dict(report,reason="insufficientOpposingRimsOrAlreadyCovered")
    w,h,raw=scene_refine.decode(designer,atlas)
    axis=0 if np.ptp(points[:,0])>=np.ptp(points[:,2]) else 2
    region=(points[:,axis]>=faces[:,:,axis].min())&(points[:,axis]<=faces[:,:,axis].max())
    require(region.any(),"No roof samples")
    top=uv[region&(points[:,1]>=np.quantile(points[region,1],.94))].clip(0,1)
    pixels=np.frombuffer(raw,"u1").reshape(h,w,4)
    rgb=np.median(pixels[(top[:,1]*(h-1)).astype(int),(top[:,0]*(w-1)).astype(int),:3],axis=0)/255
    color=np.power(rgb,2.2).round(5).tolist()+[1.]
    normal=np.cross(faces[:,1]-faces[:,0],faces[:,2]-faces[:,0])
    normal/=np.linalg.norm(normal,axis=1,keepdims=True)
    normal[normal[:,1]<0]*=-1
    for values in (faces.reshape(-1,3),np.repeat(normal,3,axis=0)):
        chunk=values.astype("<f4").tobytes()
        doc["accessors"].append(dict(bufferView=len(doc["bufferViews"]),componentType=5126,
             count=len(values),type="VEC3",min=values.min(0).tolist(),max=values.max(0).tolist()))
        doc["bufferViews"].append(dict(buffer=0,byteOffset=len(binary),byteLength=len(chunk)))
        binary+=chunk
    doc["buffers"][0]["byteLength"]=len(binary)
    doc["materials"].append(dict(doubleSided=True,pbrMetallicRoughness=dict(
        baseColorFactor=color,metallicFactor=.16,roughnessFactor=.52)))
    doc["meshes"].append(dict(primitives=[dict(attributes=dict(POSITION=3,NORMAL=4),material=1)]))
    doc["nodes"].append(dict(mesh=1,name="InferredRoof",extras=dict(inferred=True)))
    doc["scenes"][0]["nodes"].append(1)
    meta=json.dumps(doc,allow_nan=False,separators=(",",":")).encode()
    meta+=b" "*(-len(meta)%4)
    result=(struct.pack("<4sIII4s",b"glTF",2,28+len(meta)+len(binary),len(meta),b"JSON")
            +meta+struct.pack("<I4s",len(binary),b"BIN\0")+binary)
    compose.validate_glb(result)
    return result,dict(report,addedTriangles=len(faces),inferred=True,sha256=hashlib.sha256(result).hexdigest())
