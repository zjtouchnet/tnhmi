"""Industrial geometry built from independent, editable native shapes."""
import math
import re

from scene_sources import require

TURNED={"turned","turnedX","turnedZ"}
OPEN={"cup","cupX","cupZ"}
THROUGH={"duct","ductX","ductZ"}
LOFT={"loft","loftX","loftZ"} | OPEN | THROUGH
SHAPES={"vessel","capsule","hopper","motor","flange","coupling","volute","handwheel"} | TURNED | LOFT
FACES={"left":(-1,0,0),"right":(1,0,0),"top":(0,1,0),"bottom":(0,-1,0),
       "front":(0,0,1),"back":(0,0,-1)}


# Bound specular weight under the standard unprobed scene lights. Keep the finish independent of the observed base colour.
FINISHES={"steel":(.42,.38),"stainless":(.44,.27),"brushed":(.38,.45),
          "aluminum":(.35,.32),"copper":(.48,.29),"brass":(.46,.26),
          "chrome":(.5,.19),"paint":(.06,.38),"rubber":(.01,.83)}


def finish(part,name):
    part["metallic"],part["roughness"]=FINISHES[name]


def validate(master):
    parts=master["parts"]
    materials=master.get("materials",{})
    require(isinstance(materials,dict),"Expected keyed materials")
    for key,value in materials.items():
        require(key in parts and isinstance(value,str) and value in FINISHES,
                f"materials[{key[:40]}] needs an existing part and one finish: "+", ".join(FINISHES))
    profiles=master.get("profiles",{})
    require(isinstance(profiles,dict) and set(profiles)=={k for k,v in parts.items() if v[0] in TURNED|LOFT},
            "Each turned or loft part needs its own profile")
    for key,profile in profiles.items():
        if parts[key][0] in LOFT:
            require(isinstance(profile,list) and 2<=len(profile)<=16
                    and all(isinstance(p,list) and len(p) in (3,5)
                            and all(type(v) in (int,float) and 0<=v<=100 for v in p)
                            and min(p[1:3])>0 and (len(p)==3 or
                                all(d/2<=c<=100-d/2 for d,c in zip(p[1:3],p[3:]))) for p in profile)
                    and profile[0][0]==0 and profile[-1][0]==100
                    and all(a[0]<b[0] for a,b in zip(profile,profile[1:])),
                    "Use 2..16 ascending [station%,diameterU%,diameterV%,optional centerU%,centerV%] within bounds: "+key)
            continue
        require(isinstance(profile,list) and 2<=len(profile)<=32
                and all(isinstance(pt,list) and len(pt)==2 and
                        all(type(x) in (int,float) and 0<=x<=100 for x in pt) for pt in profile)
                and profile[0][0]==0 and profile[-1][0]==100
                and all(a[0]<b[0] for a,b in zip(profile,profile[1:]))
                and max(p[1] for p in profile)>0,"Use ascending [height%,radius%] from 0 to 100: "+key)
    links=master.get("links",[])
    require(isinstance(links,list) and len(links)<=16,"Expected up to 16 pipe links")
    for i,row in enumerate(links):
        require(isinstance(row,list) and 6<=len(row)<=9 and all(isinstance(v,str) for v in row[:4])
                and row[0]!=row[2] and row[0] in parts and row[2] in parts
                and row[1] in FACES and row[3] in FACES and type(row[4]) in (int,float)
                and .1<=row[4]<=15 and isinstance(row[5],str) and re.fullmatch("#[0-9a-fA-F]{6}",row[5]),
                f"links[{i}] needs two named parts, faces, diameter percent and colour")
        if len(row)>6:
            require(isinstance(row[6],list) and len(row[6])<=8 and all(
                isinstance(p,list) and len(p)==3 and all(type(x) in (float,int) and 0<=x<=100 for x in p)
                for p in row[6]),f"links[{i}] needs 0..8 [right%,down%,front%] waypoints")
        if len(row)>7:
            require(row[7] in ("flange","sleeve","union"),f"links[{i}] needs flange, sleeve or union")
        if len(row)>8:
            require(isinstance(row[8],str) and row[8] in FINISHES,f"Invalid material at links[{i}]")


def loft(model,key,axis,center,dims,color,profile,kind):
    # Interpolate section *bounds* together. Cubic Bezier inner controls
    # stay inside the endpoint envelope, even for short, offset shoulders.
    rings=[]
    for p in profile:
        u,v=p[3:] or (50,50)
        rings.append([p[0],u-p[1]/2,u+p[1]/2,v-p[2]/2,v+p[2]/2])
    def control(i,j):
        p,q=rings[i],rings[j]
        if i in (0,len(rings)-1):
            return [(2*x+y)/3 for x,y in zip(p,q)]
        prev,nxt=rings[i-1],rings[i+1]
        scale=(q[0]-p[0])/(nxt[0]-prev[0])/3
        ctrl=[p[0]+(q[0]-p[0])/3]
        for j in (1,3):
            # Limit the two edges together so they can never cross.
            delta=[(nxt[k]-prev[k])*scale for k in (j,j+1)]
            factor=min([1]+[max(0,(q[k]-p[k])/d) for k,d in enumerate(delta,j) if d])
            if delta[0]>delta[1]:
                factor=min(factor,.9*(p[j+1]-p[j])/(delta[0]-delta[1]))
            ctrl.extend(p[k]+factor*d for k,d in enumerate(delta,j))
        return ctrl
    samples=[rings[0]]
    for i,(a,b) in enumerate(zip(rings,rings[1:])):
        c,d=control(i,i+1),control(i+1,i)
        for j in range(1,5):
            t=j/4
            samples.append([x*(1-t)**3+3*u*t*(1-t)**2+3*v*t*t*(1-t)+y*t**3
                            for x,u,v,y in zip(a,c,d,b)])
    vertices,indices=[],[]
    n=32
    def vertex(s,u,v):
        xyz=(s,u,v) if axis=="x" else (u,v,s) if axis=="z" else (u,s,v)
        vertices.append([(p/100-.5)*size for p,size in zip(xyz,dims)])
    def ring(section,inset=0):
        s,l,r,b,f=section
        start=len(vertices)
        for j in range(n):
            theta=math.tau*j/n*(-1 if axis=="y" else 1)
            vertex(s,(l+r+(r-l)*(1-inset)*math.cos(theta))/2,
                   (b+f+(f-b)*(1-inset)*math.sin(theta))/2)
        return start
    def bridge(a,b):
        for j in range(n):
            k=(j+1)%n
            indices.extend((a+j,a+k,b+j,b+j,a+k,b+k))
    def seal(section,start,reverse):
        s,l,r,b,f=section
        cap=len(vertices)
        vertex(s,(l+r)/2,(b+f)/2)
        for j in range(n):
            x,y=start+j,start+(j+1)%n
            indices.extend((cap,y,x) if reverse else (cap,x,y))
    # The inner surface runs back from the lip. Interpolate a floor station
    # in the same section interval to keep the base inside tapered shells.
    floor=0
    if kind in OPEN:
        floor=next(i for i,p in enumerate(samples) if p[0]>=5)
        if samples[floor][0]>5:
            a,b=samples[floor-1:floor+1]
            samples.insert(floor,[x+(y-x)*(5-a[0])/(b[0]-a[0]) for x,y in zip(a,b)])
    outer=[ring(p) for p in samples]
    for a,b in zip(outer,outer[1:]):
        bridge(a,b)
    if kind not in THROUGH:
        seal(samples[0],outer[0],True)
    if kind in OPEN|THROUGH:
        last=outer[-1]
        for p in reversed(samples[floor:]):
            inner=ring(p,.065)
            bridge(last,inner)
            last=inner
        if kind in THROUGH:
            bridge(last,outer[0])
        else:
            seal(samples[floor],last,False)
    else:
        seal(samples[-1],outer[-1],False)
    model.parts[key+"__shell"]=dict(shape="mesh",position=center,size=dims,color=color,
                                    vertices=vertices,indices=indices,roughness=.4,metallic=.46)


def turned(model,key,kind,coords,color,profile):
    l,t,r,b,back,front=coords
    x,y,z=(l+r-1)/2,1-(t+b)/2,(back+front-1)/2
    w,h,d=r-l,b-t,front-back
    axis="x" if kind.endswith("X") or kind in ("motor","capsule","coupling") else "z" if kind.endswith("Z") or kind in ("volute","flange","handwheel") else "y"
    if kind in LOFT:
        return loft(model,key,axis,[x*model.w,y*model.h,z*model.d],
                    [w*model.w,h*model.h,d*model.d],color,profile,kind)
    metal,dark="#93A2AE","#394955"
    def add(name,c,offset,length,radius,shape="cylinder"):
        if axis=="x":
            values=x+w*offset,y,z,w*length,h*radius,d*radius
        elif axis=="z":
            values=x,y,z+d*offset,w*radius,h*radius,d*length
        else:
            values=x,y+h*offset,z,w*radius,h*length,d*radius
        model.add(key+"__"+name,c,*values,axis)
        p=model.parts[key+"__"+name]
        p.update(shape=shape,segments=40,roughness=.4,metallic=.46)
        return p
    if kind in TURNED or kind in ("vessel","capsule","hopper","volute","motor"):
        if kind in TURNED:
            curve=[[radius/100,level/50-1] for level,radius in profile]
        elif kind=="hopper":
            curve=[[.18,-1],[.18,-.84],[.97,.33],[.97,1]]
        else:
            radius=.9 if kind=="motor" else .96
            shoulder={"vessel":.76,"capsule":.72,"motor":.69,"volute":.29}[kind]
            curve=[]
            for side in (-1,1):
                for i in (range(10) if side<0 else reversed(range(10))):
                    angle=i*math.pi/18
                    curve.append([radius*math.sin(angle),side*(shoulder+(1-shoulder)*math.cos(angle))])
        if curve[0][0]:
            curve.insert(0,[0,-1])
        if curve[-1][0]:
            curve.append([0,1])
        add("shell",color,0,1,1,"lathe")["profile"]=curve
        if kind=="motor":
            for i in range(18):
                a=i*math.pi/9
                model.add(key+f"__fin{i}",color,x,y+.461*h*math.cos(a),z+.461*d*math.sin(a),
                          .635*w,.071*h,.029*d)
                model.parts[key+f"__fin{i}"]["rotation"]=[math.degrees(a),0,0]
            add("endbell",color,-.339,.075,.98)
            add("collar",dark,.358,.045,.94)
        if kind in ("vessel","capsule","hopper"):
            for i,level in enumerate((-.36,.36) if kind!="hopper" else (.2,.47)):
                add(f"seam{i}",color,level,.018,1)
        if kind not in ("volute",):
            return
    if kind=="handwheel":
        # Open rim and spokes, recessed boss, eccentric projecting grip.
        diameter=min(w*model.w,h*model.h)
        w,h=diameter/model.w,diameter/model.h
        add("rim",color,-.2,.24,1,"tube")["bore"]=.83
        add("hub",metal,-.21,.58,.26)
        add("cap",dark,.1,.07,.14)
        for j in range(3):
            a=math.tau*j/3
            model.add(key+f"__spoke{j}",color,x+.25*w*math.cos(a),y+.25*h*math.sin(a),
                      z-.2*d,.44*w,.065*h,.13*d,tilt=120*j)
        model.add(key+"__grip",dark,x+.45*w,y,z+.195*d,.1*w,.1*h,.61*d,"z")
        return
    if kind=="coupling":
        add("shaft",metal,0,1,.45)
        for i,side in enumerate((-1,1)):
            add(f"hub{i}",color,.176*side,.26,.74)
            add(f"ring{i}",metal,.076*side,.092,1)
        add("insert",dark,0,.061,.91)
        return
    if kind=="flange":
        add("neck",color,-.095,.81,.61,"tube")["bore"]=.75
        add("plate",color,.308,.22,1,"tube")["bore"]=.46
        add("lip",metal,.432,.06,.556,"tube")["bore"]=.828
    else:
        add("cover",color,.27,.12,.94)
        add("intake",color,.371,.22,.49,"tube")["bore"]=.75
    for i in range(8):
        a=i*math.pi/4
        model.add(key+f"__bolt{i}",metal,x+.39*w*math.cos(a),y+.39*h*math.sin(a),
                  z+d*(.451 if kind=="flange" else .348),.074*w,.074*h,.089*d,"z")


def routed(points,diameter,index):
    """Straight runs with tangent quadratic bends, in physical coordinates."""
    path=[points[0]]
    for jnt,(a,b,c) in enumerate(zip(points,points[1:],points[2:])):
        before,after=math.dist(a,b),math.dist(b,c)
        require(min(before,after)>diameter*.25,
                f"links[{index}] has coincident or crowded waypoints at [{jnt}], omit the ports")
        incoming=[(y-x)/before for x,y in zip(a,b)]
        outgoing=[(z-y)/after for y,z in zip(b,c)]
        require(sum(x*y for x,y in zip(incoming,outgoing))>-.965,
                f"links[{index}] doubles back at waypoint [{jnt}], check waypoint order and face centres")
        reach=min(2*diameter,.42*before,.42*after)
        for j in range(9):
            t=j/8
            path.append([y+reach*(t*t*v-(1-t)**2*u) for y,u,v in zip(b,incoming,outgoing)])
    path.append(points[-1])
    return path


def connector(model,name,anchor,face,diameter,style):
    size=(model.w,model.h,model.d)
    axis=next(j for j,v in enumerate(FACES[face]) if v)
    def add(suffix,center,width,length,color,bore=0):
        dims=[diameter*width]*3
        dims[axis]=diameter*length
        model.add(name+suffix,color,*(x/m for x,m in zip(center,size)),
                  *(x/m for x,m in zip(dims,size)),"xyz"[axis])
        if bore:
            model.parts[name+suffix].update(shape="tube",bore=bore,segments=32,metallic=.54)
    def offset(amount):
        return [x+n*diameter*amount for x,n in zip(anchor,FACES[face])]
    if style=="union":
        add("",offset(.15),1.44,.36,"#A7B0BA",.68)
        add("__nut",offset(.48),1.79,.4,"#B9C0C5",.54)
        model.parts[name+"__nut"].update(segments=6,roughness=.27,metallic=.46)
        add("__seat",offset(.76),1.27,.18,"#7B858C",.77)
        return
    if style!="flange":
        add("",anchor,1.58,.59,"#9DA9B3",.62 if style else 0)
        return
    add("",offset(.15),2.2,.3,"#98A4AF",.44)
    add("__hub",offset(.4),1.32,.25,"#778591",.74)
    for j in range(6):
        pos=offset(.35)
        angle=math.tau*j/6
        pos[(axis+1)%3]+=diameter*.87*math.cos(angle)
        pos[(axis+2)%3]+=diameter*.87*math.sin(angle)
        add(f"__bolt{j}",pos,.23,.15,"#485763")


def port_warnings(parts,links):
    """Review both actual exits, including curved runs returning into a port."""
    warnings=[]
    for i,row in enumerate(links):
        vertices=parts[f"Pipe{i}__bend"]["vertices"]
        centers=[[sum(col)/12 for col in zip(*vertices[j:j+12])] for j in range(0,len(vertices),12)]
        for name,face,path in ((row[0],row[1],centers),(row[2],row[3],centers[::-1])):
            normal=FACES[face]
            projections=[sum((b-a)*d for a,b,d in zip(path[0],p,normal)) for p in path[1:]]
            if projections[0]<.7*math.dist(path[0],path[1]) or min(projections[:5])<-.001:
                warnings.append(f"links[{i}] {name}.{face}")
    return warnings


def connect(model,rows,links):
    # Named face anchors are resolved after the fit, so connections follow edits.
    size=(model.w,model.h,model.d)
    boxes={k:((l+r-1,2-t-b,back+front-1),(r-l,b-t,front-back))
           for k,_,(l,t,r,b,back,front),_,_ in rows}
    def port(key,face):
        center,span=boxes[key]
        return tuple((v+s*n)*m/2 for v,s,n,m in zip(center,span,FACES[face],size))
    for i,(a,af,b,bf,dia,color,*options) in enumerate(links):
        start,end=port(a,af),port(b,bf)
        diameter=min(size)*dia/100
        length=math.dist(start,end)
        require(length>diameter*.5,
                f"Pipe anchors are too close: links[{i}] {a}.{af} -> {b}.{bf}, "
                f"gap {length*1000:.2f} mm, need > {diameter*500:.2f} mm. "
                "Use links only for visible pipes, not direct support contacts.")
        reach=min(.48*length,max(.22*length,2*diameter))
        p1=[x+v*reach for x,v in zip(start,FACES[af])]
        p2=[x+v*reach for x,v in zip(end,FACES[bf])]
        def point(t):
            u=1-t
            return [u**3*x+3*u*u*t*y+3*u*t*t*z+t**3*w for x,y,z,w in zip(start,p1,p2,end)]
        # Turn a circular section along the cubic centreline with parallel transport.
        verts,indices=[],[]
        def unit(v):
            mag=math.hypot(*v)
            require(mag>1e-10,"Degenerate pipe tangent")
            return [x/mag for x in v]
        def cross(u,v):
            return [u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]]
        center=[(x+y)/2 for x,y in zip(start,end)]
        if options and options[0]:
            waypoints=[((x/100-.5)*size[0],(1-y/100)*size[1],(z/100-.5)*size[2])
                       for x,y,z in options[0]]
            # Detailed lines leave each fitting on its axis before turning.
            # Never silently reroute old geometry or a path reversing into the face.
            if len(options)>2 or (len(options)>1 and options[1]=="union"):
                def lead(anchor,face,via):
                    delta=[v-a for v,a in zip(via,anchor)]
                    dist=math.hypot(*delta)
                    forward=sum(x*n for x,n in zip(delta,FACES[face]))
                    if dist>=3*diameter and -.05*dist<=forward<.965*dist:
                        reach=min(2.4*diameter,.44*dist)
                        return [[a+reach*n for a,n in zip(anchor,FACES[face])]]
                    return []
                waypoints=[*lead(start,af,waypoints[0]),*waypoints,*lead(end,bf,waypoints[-1])]
            path=routed([start,*waypoints,end],diameter,i)
        else:
            path=[point(j/24) for j in range(25)]
        for j,position in enumerate(path):
            if options and options[0]:
                tangent=unit([x-y for x,y in zip(path[min(j+1,len(path)-1)],path[max(0,j-1)])])
            else:
                t=j/24
                tangent=unit([x-y for x,y in zip(point(t+.0001),point(t-.0001))])
            if not j:
                normal=[1,0,0] if abs(tangent[0])<.8 else [0,1,0]
            side=unit(cross(tangent,normal))
            normal=unit(cross(side,tangent))
            for k in range(12):
                angle=k*math.pi/6
                verts.append([x-c+diameter*.5*(u*math.cos(angle)+v*math.sin(angle))
                              for x,c,u,v in zip(position,center,normal,side)])
                if j:
                    s=j*12+k
                    e=j*12+(k+1)%12
                    indices.extend([s-12,e-12,s,s,e-12,e])
        span=[max(v)-min(v) for v in zip(*verts)]
        name=f"Pipe{i}"
        model.parts[name+"__bend"]=dict(shape="mesh",position=center,size=span,
                                        color=color,vertices=verts,indices=indices,metallic=.38)
        if len(options)>2:
            finish(model.parts[name+"__bend"],options[2])
        style=options[1] if len(options)>1 else "sleeve" if options else None
        for n,(anchor,face) in enumerate(((start,af),(end,bf))):
            connector(model,name+f"__ferrule{n}",anchor,face,diameter,style)
