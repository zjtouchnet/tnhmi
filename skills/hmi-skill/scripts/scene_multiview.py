"""Fuse labelled regions from uncalibrated industrial views into editable parts."""
import base64
from collections import defaultdict
import hashlib
import math
from statistics import median

import scene_parts
from scene_native import invoke
from scene_sources import require


REGIONS = {
    "mill": {"body", "base", "tower", "opening", "panel", "window", "cabinet", "auger"},
    "robot": {"base", "link", "arm", "wrist", "motor", "hose", "elbow"},
    "press": {"base", "platen", "bars", "ram", "tank", "bridge", "hose"},
}
SIZES = {"mill": (3, 3, 2.5), "robot": (3, 2.8, 1), "press": (6, 3, 2), "freeform": (1,1,1)}
STEEL, DARK, TRIM = "#9CAAB4", "#263340", "#536575"


def normalized(box):
    return (isinstance(box, list) and len(box)==4 and all(type(x) in (float,int) for x in box)
            and 0<=box[0]<box[2]<=1 and 0<=box[1]<box[3]<=1
            and box[2]-box[0]>=.001 and box[3]-box[1]>=.001)


def observations(item, photos, component_size=None):
    views = []
    for ev in item["evidence"]:
        name = ev.get("image","").casefold()
        tags = ev.get("extra",{})
        if not name or not tags.get("assembly"):
            continue
        require(name in photos,"Missing assembly photo: "+name)
        family = tags["assembly"]
        require(isinstance(family,str) and family in SIZES, "Unknown assembly")
        view, box = tags.get("view"), ev.get("box")
        require(view in ("front","side","rear","oblique","detail") and normalized(box),
                "Expected view and normalized subject box: "+name)
        regions = tags.get("regions")
        require(isinstance(regions,dict) and 1<=len(regions)<=64
                and (family=="freeform" or set(regions)<=REGIONS[family])
                and all(normalized(b) for b in regions.values()), "Check regions: "+name)
        views.append(dict(image=name, assembly=family, view=view, box=box, regions=regions))
        if family=="freeform":
            require(component_size or "depthCopies" not in tags,
                    "Use --reconstruct --components for repeated depth rows")
            require("depthCopies" not in tags or "parts" in tags,"Put depthCopies with parts")
            if component_size and "parts" in tags:
                from scene_components import prepare
                tags=prepare(tags,component_size,item["review"])
            for field in ("parts","profiles","links","materials","camera"):
                if field in tags:
                    views[-1][field]=tags[field]
            if "camera" in tags:
                camera=tags["camera"]
                require(isinstance(camera,list) and len(camera)==2
                        and all(type(x) in (int,float) for x in camera)
                        and -180<=camera[0]<=180 and 0<=camera[1]<=90,
                        f"{name}: Invalid camera [yaw,pitch]. Use yaw -180..180, pitch 0..90 "
                        "(positive looking down). For a low-angle detail omit camera and use detail.")
    if not views:
        return []
    require(len({v["assembly"] for v in views})==1, "Conflicting assembly types")
    require(len(views)<=12 and len({v["image"] for v in views})==len(views), "Use up to 12 distinct views")
    if views[0]["assembly"]=="freeform":
        require(len(views)>=2,"Supply at least two photos for freeform")
        scene_parts.validate(views)
    if len(views)<2:
        item["review"].append("needMoreViews")
        return []
    return sorted(views, key=lambda v:v["image"])


def sample(raw,w,h,box,family,key):
    # Bound work independently of source resolution. Favour painted surfaces
    # over the grey background only when enough pixels support them.
    x,y,r,b = box
    points = []
    for j in range(24):
        for i in range(24):
            k = 4*(int((y+(b-y)*(j+.5)/24)*h)*w + int((x+(r-x)*(i+.5)/24)*w))
            if raw[k+3]>=128:
                points.append(raw[k:k+3])
    require(points,"Empty region")
    # Floor plates under an arm and the head above a mill are often
    # surrounded by much brighter surfaces. Use a supported neutral mode.
    if (family,key) in (("robot","base"),("mill","tower")):
        dark = [p for p in points if max(p)<102 and max(p)-min(p)<26]
        if len(dark)>.12*len(points):
            points=dark
    elif family=="mill" and key in ("body","cabinet"):
        neutral = [p for p in points if min(p)>113 and max(p)-min(p)<32]
        if len(neutral)>.12*len(points):
            points=neutral
    else:
        paint = [p for p in points if max(p)-min(p)>65 and max(p)>110]
        if len(paint)>.22*len(points):
            points=paint
    return tuple(round(median(channel)) for channel in zip(*points))


def fuse(designer, photos, views):
    seen, sources = set(), []
    consoles={key for v in views for key,row in v.get("parts",{}).items() if row[0]=="console"}
    for v in views:
        path = photos[v["image"]]
        require(path.stat().st_size<=32*1024*1024,"Photo exceeds 32 MiB")
        data = invoke(designer,mode="photo",data=base64.b64encode(path.read_bytes()).decode())
        raw = base64.b64decode(data["rgba"],validate=True)
        w,h = data["width"], data["height"]
        require(len(raw)==4*w*h,"Invalid pixels")
        digest = hashlib.sha256(raw).hexdigest()
        require(digest not in seen,"Duplicate photo content: "+path.name)
        seen.add(digest)
        colors = {k:sample(raw,w,h,b,v["assembly"],k) for k,b in v["regions"].items()}
        sources.append(dict(v,image=path.name,pixelsSha256=digest,colors=colors))
        for key in sorted(consoles.intersection(v["regions"])):
            trace=scene_parts.face_details(raw,w,h,v["regions"][key])
            if trace:
                sources[-1].setdefault("details",{})[key]=trace
    return sources


class Assembly:
    def __init__(self, sources, size):
        self.sources = sources
        self.parts = {}
        self.w,self.h,self.d = size
        self.colors = defaultdict(list)
        self.measurements = defaultdict(list)
        for v in sources:
            l,t,r,b = v["box"]
            for key,(x,y,u,z) in v["regions"].items():
                self.colors[key].append(v["colors"][key])
                if v["view"]!="detail":
                    self.measurements[key].append((v["view"], (u-x)/(r-l), (z-y)/(b-t),
                                                   ((x+u)/2-l)/(r-l), (b-(y+z)/2)/(b-t)))

    def measure(self,key,index,default,lo,hi,views=("front","side","oblique","rear")):
        values = [m[index] for m in self.measurements[key] if m[0] in views]
        return max(lo,min(hi,median(values))) if values else default

    def paint(self,key,default):
        colors = self.colors.get(key)
        if not colors:
            return default
        rgb = [median(c) for c in zip(*colors)]
        # Compensate underexposure on painted frames.
        gain = max(1,min(1.55,190/max(1,max(rgb))))
        return "#%02X%02X%02X"%tuple(min(245,round(v*gain)) for v in rgb)

    def add(self,name,color,x,y,z,w,h,d,axis=None,tilt=0):
        size = [w*self.w,h*self.h,d*self.d]
        angles = [0,0,tilt]
        if axis=="x":
            size[0],size[1] = size[1],size[0]
            angles[2] = -90
        if axis=="z":
            size[1],size[2] = size[2],size[1]
            angles[0] = 90
        part = dict(shape="cylinder" if axis else "box",color=color,rotation=angles,
                    size=size,position=[x*self.w,y*self.h,z*self.d],roughness=.56,metallic=.18)
        if not axis and min(size)>.04:
            part["modifiers"] = [dict(type="BEVEL",width=min(.028,min(size)*.15),segments=2)]
        self.parts[name] = part

    def beam(self,name,color,start,end,radius,z,depth,round_bar=False):
        x,y = start
        u,v = end
        dx,dy = (u-x)*self.w,(v-y)*self.h
        self.add(name,color,(x+u)/2,(y+v)/2,z,radius,math.hypot(dx,dy)/self.h,depth,
                 "y" if round_bar else None,-math.degrees(math.atan2(dx,dy)))

    def mill(self):
        put = self.add
        white = self.paint("body","#DADCD7")
        base = self.measure("base",2,.16,.11,.20)
        tower = self.measure("tower",2,.29,.16,.32,("front","side"))
        top = 1-tower
        span = self.measure("opening",1,.42,.28,.51,("front",))
        offset = self.measure("opening",3,.50,.43,.55,("front",))-.5
        put("Plinth",DARK,0,.027,0,.86,.054,.84)
        put("Bed",self.paint("base",TRIM),0,base/2+.045,0,.96,base,.95)
        put("RearWall",white,0,(top+base)/2,-.28,.92,top-base,.09)
        put("TopCover",white,0,top-.016,.027,.929,.035,.763)
        put("Bellows",TRIM,offset,top+.027,-.034,.242,.055,.514)
        for i in range(7):
            put("Fold"+str(i),DARK,offset,top+.058,-.248+i*.063,.239,.009,.015)
        put("Column",TRIM,offset,.48,-.15,.24,.53,.18)
        put("Head",self.paint("tower",DARK),offset,1-tower/2,0,.145,tower,.36)
        put("SpindleHousing",TRIM,offset,top-.053,.185,.155,.095,.232)
        put("Spindle",STEEL,offset,top-.125,.189,.081,.072,.099,"y")
        put("Chuck",DARK,offset,top-.175,.189,.044,.031,.055,"y")
        put("Bit",STEEL,offset,top-.207,.189,.009,.042,.012,"y")
        put("Table",STEEL,0,base+.085,.06,.68,.08,.47)
        put("Sill",STEEL,offset,base+.05,.399,span,.038,.129)
        put("SplashGuard",TRIM,offset,base+.021,.458,span,.052,.027)
        for i in range(6):
            put("Slot"+str(i),DARK,0,base+.127,-.105+i*.067,.65,.006,.012)
        put("Header",white,0,top-.035,.405,.93,.076,.09)
        put("Lintel",DARK,offset,top-.078,.43,span,.015,.07)
        put("WindowFrame",TRIM,offset,top-.045,.455,span,.05,.013)
        put("InspectionLight","#FFD79D",offset,top-.05,.464,span*.81,.021,.012)
        put("Badge","#C33034",-.32,top-.03,.454,.10,.038,.012)
        put("HeadBadge","#BD2D37",offset,.948,.182,.081,.04,.01)
        put("BeaconStand",TRIM,.32,top+.066,-.185,.018,.14,.02,"y")
        put("Beacon","#EB8D2B",.32,top+.155,-.185,.037,.065,.044,"y")
        for sign,side in ((-1,"L"),(1,"R")):
            inner = offset+sign*span/2
            width = abs(sign*.46-inner)
            put(side+"Front",white,(sign*.46+inner)/2,(base+top)/2,.398,width,top-base,.099)
            put(side+"Post",DARK,inner,(base+top)/2,.46,.021,top-base,.042)
            put(side+"Handle",STEEL,inner+sign*.032,(base+top)/2,.47,.014,.17,.033,"y")
            put(side+"Side",white,sign*.433,(base+top)/2,.055,.05,top-base,.67)
            if "window" in self.colors:
                window = self.measure("window",1,.34,.26,.51,("side",))
                put(side+"Gasket",DARK,sign*.461,(base+top)/2,.045,.014,(top-base)*.61,window)
                put(side+"Glass","#40627A",sign*.47,(base+top)/2,.045,.01,(top-base)*.55,window-.04)
        if "panel" in self.colors:
            x = .389 if self.measure("panel",3,.86,0,1,("front",))>.5 else -.389
            pw = self.measure("panel",1,.18,.13,.215,("front",))
            put("Console",TRIM,x,top-.13,.491,pw,.265,.105)
            put("ScreenBezel",DARK,x,top-.075,.545,pw*.89,.106,.008)
            put("Screen","#538DB9",x,top-.075,.551,pw*.78,.089,.008)
            for i in range(3):
                put("Readout"+str(i),"#C7E5FE",x-.011,top-.051-i*.019,.556,pw*(.61-.09*i),.006,.005)
            for i in range(5):
                put("KeyRow"+str(i),STEEL,x,top-.15-i*.018,.547,pw*.77,.01,.01)
            put("Stop","#EE4A39",x+pw*.34,top-.244,.55,.021,.021,.02,"z")
            put("JogWheel",DARK,x-pw*.21,top-.228,.557,.048,.05,.026,"z")
            put("ConsoleSupport",TRIM,x,base+.102,.465,.042,.21,.058)
            tray=-.365 if x>0 else .365
            put("Shelf",STEEL,tray,base+.086,.485,.19,.021,.176)
            put("WorkLight","#9ED8F5",tray,base+.205,.454,.18,.158,.014)
        if "cabinet" in self.colors:
            put("ControlCabinet",self.paint("cabinet",white),.085,.428,-.391,.59,.612,.194)
            for i in range(5):
                put("Vent"+str(i),TRIM,.205,.56+i*.016,-.49,.22,.008,.01)
        if "auger" in self.colors:
            self.beam("Auger",DARK,(-.39,.09),(-.61,.36),.069,.15,.09,True)

    def robot(self):
        put = self.add
        yellow = self.paint("link",self.paint("arm","#F7BF21"))
        arm = self.paint("arm",yellow)
        # Use relative left/right order within the same photo; close-ups
        # need not include the base or the whole kinematic chain.
        directions,slopes = [],[]
        for v in self.sources:
            r = v["regions"]
            if "wrist" in r and "arm" in r:
                if v["view"] in ("front","side","oblique"):
                    directions.append(1 if sum(r["wrist"][::2])>sum(r["arm"][::2]) else -1)
                    if "elbow" in r:
                        slopes.append((sum(r["elbow"][1::2])-sum(r["wrist"][1::2]))/2)
        direction = 1 if sum(directions)>0 else -1
        a = -direction
        x = .27*a
        shoulder = (x,.216)
        reach = self.measure("arm",1,.57,.47,.655)
        elbow = ((reach-.35)*a,self.measure("elbow",4,.825,.705,.872))
        rise=max(-.18,min(.064,median(slopes))) if slopes else .042
        wrist = (-.35*a,elbow[1]+rise)
        put("Foot",self.paint("base",DARK),x,.038,0,.375,.076,.99)
        put("SlewRing",TRIM,x,.09,0,.297,.06,.85,"y")
        put("Turret",yellow,x,.15,0,.267,.121,.741,"y")
        put("Shoulder",yellow,x,.216,0,.22,.227,.67,"z")
        self.beam("LowerArm",yellow,shoulder,elbow,.136,0,.41)
        self.beam("Web",yellow,shoulder,(x*.49+elbow[0]*.51,.216*.49+elbow[1]*.51),.164,0,.449)
        self.beam("Ridge",yellow,shoulder,elbow,.076,.213,.044)
        self.beam("Balance",TRIM,(x+.11*a,.201),(elbow[0]+.073*a,elbow[1]-.113),.045,-.061,.128,True)
        self.beam("Piston",STEEL,(x+.11*a,.201),(elbow[0]+.097*a,.56),.061,-.061,.164,True)
        put("Elbow",self.paint("elbow",yellow),*elbow,0,.2,.212,.566,"z")
        for key,pt in (("J2",shoulder),("J3",elbow)):
            for sign,suffix in ((-1,"Rear"),(1,"Front")):
                put(key+suffix+"Ring",DARK,*pt,sign*.329,.161,.17,.043,"z")
                put(key+suffix+"Cap",yellow,*pt,sign*.354,.127,.134,.041,"z")
                for j in range(6):
                    angle = math.pi*j/3
                    put(key+suffix+"Bolt"+str(j),TRIM,pt[0]+.052*math.sin(angle),
                        pt[1]+.055*math.cos(angle),sign*.379,.011,.012,.017,"z")
        self.beam("Forearm",arm,elbow,wrist,.108,0,.303,True)
        self.beam("UpperLoom",DARK,(elbow[0]+a*.006,elbow[1]+.061),
                  (-.271*a,wrist[1]+.044),.017,-.091,.06,True)
        put("Cuff",arm,-a*.274,wrist[1]-.008,0,.035,.137,.38,"x")
        put("WristBand",DARK,-a*.234,wrist[1]-.2*rise,0,.033,.131,.353,"x")
        put("Wrist",self.paint("wrist",arm),*wrist,0,.17,.135,.37,"z")
        put("WristBearing",TRIM,*wrist,.188,.076,.083,.027,"z")
        put("WristCap",arm,*wrist,.212,.06,.066,.031,"z")
        put("Flange",DARK,-a*.452,wrist[1],0,.075,.105,.282,"x")
        put("ToolPlate",STEEL,-a*.491,wrist[1],0,.018,.092,.247,"x")
        if "motor" in self.colors:
            cap = self.paint("motor","#C43A38")
            for i,(u,v) in enumerate(((x,.22),(elbow[0]+a*.046,elbow[1]+.064),
                                      (elbow[0]-.06*a,elbow[1]+.071))):
                put("Motor"+str(i),DARK,u,v,-.32,.094,.094,.29,"z")
                put("EndCap"+str(i),cap,u,v,-.48,.088,.088,.041,"z")
        if "hose" in self.colors:
            previous = None
            for i in range(15):
                f = i/14
                pt = (-a*(.355-.287*f),wrist[1]-.025-rise*.49*f-.235*math.sin(math.pi*f))
                if previous:
                    self.beam("Conduit"+str(i),DARK,previous,pt,.031,.12,.084,True)
                    put("Coupler"+str(i),DARK,*pt,.12,.034,.036,.092,"y")
                previous = pt

    def press(self):
        put = self.add
        frame = self.paint("platen","#D6DBDD")
        blue = self.paint("base","#198EBE")
        base = self.measure("base",2,.216,.15,.265)
        gap = self.measure("bars",1,.354,.285,.44)
        left,right = -.054-gap/2,-.054+gap/2
        mid = (base+.706)/2
        put("Bed",blue,0,base/2,0,.979,base,.887)
        put("LowerRail",TRIM,0,.029,0,.991,.058,.922)
        for side in (-1,1):
            put("Guide"+str(side),STEEL,0,base+.012,.344*side,.954,.032,.078)
        for i in range(6):
            put("Rib"+str(i),blue,-.445+i*.175,base/2,.45,.016,base,.052)
        for i,x in enumerate((left,right,.389)):
            put("Platen"+str(i),frame,x,mid,0,.077,.756-base,.825)
            for j in range(4):
                put("Stud%d_%d"%(i,j),TRIM,x,mid-.12+j*.081,.42,.016,.032,.036,"z")
        if "bars" in self.colors:
            for i,y in enumerate((base+.075,.628)):
                for j,z in enumerate((-.302,.302)):
                    put("Tie%d%d"%(i,j),self.paint("bars",STEEL),.055,y,z,.791,.052,.081,"x")
                    for k,x in enumerate((left-.05,.442)):
                        put("Nut%d%d%d"%(i,j,k),TRIM,x,y,z,.032,.084,.133,"x")
        put("Injection",frame,(left-.48)/2,mid,0,.48+left,.192,.308,"x")
        put("PumpSupport",blue,-.417,(base+mid)/2,0,.069,mid-base,.337)
        put("PumpRing",TRIM,-.46,mid,0,.024,.205,.334,"x")
        put("Drive",DARK,-.477,mid,0,.042,.128,.225,"x")
        put("Coupling",STEEL,left-.099,mid,0,.06,.208,.327,"x")
        put("Hydraulics",frame,.272,mid,0,.273,.226,.36,"x")
        if "ram" in self.colors:
            put("Rod",self.paint("ram",STEEL),-.054,mid,0,gap,.076,.126,"x")
            put("Sleeve",frame,right-.092,mid,0,.196,.136,.213,"x")
        if "tank" in self.colors:
            for j in range(3):
                put("Accumulator"+str(j),self.paint("tank",frame),.459,.508,-.239+.23*j,.068,.616,.198,"y")
                put("Valve"+str(j),TRIM,.459,.84,-.239+.23*j,.022,.061,.068,"y")
        if "bridge" in self.colors:
            color = self.paint("bridge",blue)
            put("Mast",color,left,.81,-.221,.04,.306,.137)
            put("Crossslide",color,left+.084,.943,-.172,.259,.082,.233)
            put("Carriage",TRIM,left+.162,.876,-.172,.066,.067,.215)
            put("Tool",STEEL,left+.162,.791,-.172,.019,.13,.059,"y")
        if "hose" in self.colors:
            put("Distribution",frame,left-.082,.652,.327,.132,.09,.253)
            put("HydraulicBlock",TRIM,right+.09,base+.057,-.398,.11,.092,.169)
            for i in range(3):
                self.beam("OilLine"+str(i),TRIM,(left-.04,.612+i*.026),
                          (right+.09,base+.086+i*.026),.009,-.439,.029,True)
            put("Return",TRIM,left-.146,.153,.443,.114,.078,.102)
            for i in range(3):
                x = left-.063-i*.021
                self.beam("Feed"+str(i),self.paint("hose",DARK),(x,.658),(x-.067,.16),.011,.449,.035,True)
                put("Manifold"+str(i),TRIM,x,.652,.449,.019,.053,.058,"y")


def build(sources,size):
    model = Assembly(sources,size)
    family = sources[0]["assembly"]
    if family=="freeform":
        return scene_parts.build(model)
    {"robot":model.robot,"mill":model.mill,"press":model.press}[family]()
    return model.parts
