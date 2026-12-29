"""Optional compact input for new pages. Emit ordinary native widgets only."""
from collections import defaultdict
import json
import re

from example_layout import port_pattern, port_positions

METRIC_WIDTH, METRIC_HEIGHT, METRIC_GAP = 135, 72, 12


def require(test, message):
    if not test:
        raise ValueError(message)


def caption_units(title):
    """Estimated text width shared by automatic label fitting and panel headers."""
    require(isinstance(title, str) and title.strip() and title.isprintable(), "Use a visible one-line caption")
    return sum(1.6 if ord(c) > 127 else .94 for c in title)


def identifier(value):
    require(isinstance(value, str) and re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]{0,47}", value),
            "Use short, stable machine identifiers")
    return value


def metrics(grid, resolve, *, indicators=False):
    require(not set(grid) - {"box", "columns", "items", "theme"}, "Unknown metrics option")
    x, y, w, h = grid["box"]
    cols, items = grid["columns"], grid["items"]
    require(all(type(n) is int for n in (x,y,w,h,cols)) and isinstance(items,list)
            and 1 <= cols <= len(items) <= 512, "Invalid metric grid")
    rows = (len(items)+cols-1)//cols
    width = (w+METRIC_GAP)//cols-METRIC_GAP
    height = (h+METRIC_GAP)//rows-METRIC_GAP
    require(width >= METRIC_WIDTH and height >= METRIC_HEIGHT,
            "Enlarge the metric grid or reduce the number of items")
    palette = {"dark": ("#112B41","#BCD4E4","#5ADEFF"), "light": ("#E6F1FA","#314D63","#015985")}
    bg, muted, accent = palette[grid.get("theme","dark")]
    for i, entry in enumerate(items):
        key, title, ref = entry
        identifier(key)
        require(isinstance(title,str) and title.strip() and "\n" not in title, "Expected a one-line metric title")
        read = resolve(ref, feedback=True) if indicators else resolve(ref)
        if indicators:
            require(read["bitStart"] == -1, "Use a direct scalar for metric cards")
        row_cols = min(cols, len(items)-i//cols*cols) if indicators else cols
        width = (w+METRIC_GAP)//row_cols-METRIC_GAP
        left, top = x+i%cols*(width+METRIC_GAP), y+i//cols*(height+METRIC_GAP)
        label_size = min(15, height//6, int((width-16)/sum(1.45 if ord(c)>127 else .85 for c in title)))
        require(label_size >= 9, "Shorten metric title or widen card: "+key)
        yield dict(id=key+"_panel",type="rect",x=left,y=top,width=width,height=height,z=1,
                   props={"fill":{"color":bg},"border":{"enabled":False},"borderColor":bg})
        yield dict(id=key+"_caption",type="label",x=left+6,y=top+4,width=width-12,height=height//3,z=2,
                   props={"text":title,"textAlign":"center","textStyle":{"color":muted,"size":label_size}})
        if indicators and read["type"] == "BOOL":
            size = min(width-12, height*2//3-10, 96)
            yield dict(id=key, type="bit_lamp", x=left+(width-size)//2,
                       y=top+(height+height//3-size)//2, width=size, height=size, z=2,
                       props={"readDevice":read, "backgroundColor":bg, "borderColor":bg})
            continue
        yield dict(id=key,type="lcd",x=left+6,y=top+height//3+4,width=width-12,height=height*2//3-10,z=2,
                   props={"value":"0","displayStyle":"text","readDevice":read,"backgroundColor":bg,"borderColor":bg,
                          "textStyle":{"color":accent,"backgroundColor":bg,"size":min(32,height//4,width//9)}})


VECTORS = {"left":(-1,0), "right":(1,0), "top":(0,-1), "bottom":(0,1)}
END = {"left":"west", "right":"east", "top":"north", "bottom":"south"}
# Native elbow endpoint ordering and positive flow orientation.
BENDS = {("bottom","left"):"north", ("left","top"):"east",
         ("right","top"):"south", ("right","bottom"):"west"}


def direction(a,b):
    dx,dy=b[0]-a[0],b[1]-a[1]
    require(bool(dx) != bool(dy), "Use distinct orthogonal waypoints")
    return ("right" if dx>0 else "left") if dx else ("bottom" if dy>0 else "top")


def equipment(part):
    """Fit a gallery part and caption within an explicit slot. Keep the slot local to this page."""
    require(isinstance(part,dict) and set(part)=={"id","image","bounds","label"},
            "Each part needs id, image, bounds and label; the caption is generated automatically")
    key,source,box,title=part["id"],part["image"],part["bounds"],part["label"]
    identifier(key)
    x,y,w,h=box
    require(port_pattern(source) and all(type(v) is int for v in box) and w>=64 and h>=96,
            "Expected a measured picture and integer [x,y,width,height] slot")
    yield dict(type="picture",id=key,x=x,y=y,width=w,height=h-36,z=1,
               props={"imageSource":source,"fitMode":"contain"})
    require(isinstance(title,str) and title.strip() and len(title)*13<=w,"Shorten the equipment caption")
    yield dict(type="label",id=key+"_caption",x=x,y=y+h-34,width=w,height=34,z=2,
               props={"text":title,"textAlign":"center","textStyle":{"size":13,"bold":True}})


def route(link, pictures, *, allow_outlet=False):
    require(not set(link)-{"id","from","to","via","diameter","feedback"}, "Unknown route option")
    prefix=identifier(link["id"])
    diameter=link.get("diameter",16)
    require(type(diameter) is int and 8<=diameter<=40 and diameter%2==0, "Use even diameter 8..40")

    def port(ref):
        require(isinstance(ref,list) and len(ref)==2,"Use [pictureId,portIndex]")
        name,index=ref
        item=pictures[name]
        props=item["props"]
        pattern=port_pattern(props.get("imageSource"))
        require(pattern and props.get("fitMode")=="contain" and not props.get("rotation")
                and type(index) is int and 0<=index<len(pattern["ports"]), "Unsupported gallery port: "+name)
        side,x,y=list(port_positions(item,pattern))[index]
        return side,(round(x),round(y))

    start,a=port(link["from"])
    target=link["to"]
    require(isinstance(target, list) and len(target)==2, "Use [pictureId,index] or [x,y]")
    if all(type(v) is int for v in target):
        b=tuple(target)
        bends = link.get("via")
        require(allow_outlet or not bends,"A boundary stub must be straight")
        end=direction(b,bends[-1] if bends else a)
    else:
        end,b=port(target)
    via=link.get("via")
    if via is None:
        via=[]
        if a[0]!=b[0] and a[1]!=b[1]:
            horizontal=VECTORS[start][0]!=0
            if bool(VECTORS[end][0]) != horizontal:
                via=[(b[0],a[1]) if horizontal else (a[0],b[1])]
            elif horizontal:
                mid=(a[0]+b[0])//2
                via=[(mid,a[1]),(mid,b[1])]
            else:
                mid=(a[1]+b[1])//2
                via=[(a[0],mid),(b[0],mid)]
    require(isinstance(via,list) and len(via)<=32 and all(isinstance(p,(list,tuple)) and len(p)==2 and all(type(n) is int for n in p)
            for p in via), "Expected integer [x,y] bend centres")
    nodes=[a,*via,b]
    hint = f"{prefix}: {link['from'][0]} {start} {a} -> {link['to'][0]} {end} {b}"
    require(direction(a,nodes[1])==start and direction(b,nodes[-2])==end,
            hint+" leaves a flange backwards. Reposition the parts or provide via bend centres")
    parts=[]
    radius=diameter
    def add(kind,x,y,w,h,first,last,flow,vertical=False):
        props={"pipe.type":kind, "pipe.rotation.orientation":int(vertical), "pipe.outer_width_override":diameter,
               "pipe.flow_direction":flow,"pipe.flow_particle_length":18,"pipe.flow_particle_spacing":72,
               "pipe.flow_speed":36,"pipe.flow_symbol_color_override":"#51657A",
               "pipe.fluid_color_override":"#51657A","pipe.connections":{},"pipe.enable_flow":False}
        wid=prefix+"_"+str(len(parts)+1)
        if parts:
            prev,peer=parts[-1]
            props["pipe.connections"][first]=dict(peer_id=prev["id"],peer_endpoint=peer)
            prev["props"]["pipe.connections"][peer]=dict(peer_id=wid,peer_endpoint=first)
        parts.append((dict(type="pipe",id=wid,x=x,y=y,width=w,height=h,z=0,props=props),last))

    for i,(p,q) in enumerate(zip(nodes,nodes[1:])):
        side=direction(p,q)
        dx,dy=VECTORS[side]
        length=abs(q[0]-p[0])+abs(q[1]-p[1])-(radius if i else 0)-(radius if i<len(via) else 0)
        require(length>=diameter, hint+f": straight {i+1} needs {diameter-length}px more. Align perpendicular coordinates for direct runs or move the bend")
        x=p[0]+(dx*radius if i else 0)+min(dx,0)*length-abs(dy)*diameter//2
        y=p[1]+(dy*radius if i else 0)+min(dy,0)*length-abs(dx)*diameter//2
        first,last=("start","end") if dx+dy>0 else ("end","start")
        add("straight",x,y,length if dx else diameter,diameter if dx else length,first,last,dx+dy,bool(dy))
        if i<len(via):
            pair=(direction(q,p),direction(q,nodes[i+2]))
            require(pair in BENDS or pair[::-1] in BENDS,"Bends must turn 90 degrees")
            bend=BENDS.get(pair) or BENDS[pair[::-1]]
            add("elbow_"+bend,q[0]-radius,q[1]-radius,2*radius,2*radius,
                END[pair[0]],END[pair[1]],1 if pair in BENDS else -1)
    return [part for part,_ in parts]


def feedback_script(groups, reset=False):
    # One read per distinct feedback point, no writes to equipment.
    lines=["_hmi_pipe_state = {}"] if reset else ["_hmi_pipe_state = _hmi_pipe_state or {}"]
    for (device,segment,address,dtype),ids in groups.items():
        args=",".join(json.dumps(v,ensure_ascii=False) for v in (device,segment,address,dtype))
        lines.extend(["do",f"  local v = ui:read({args},1)",
                      '  local s = string.lower(tostring(v)):match("^%s*(.-)%s*$")',
                      '  local state = (s == "true" or tonumber(s) == 1) and "true" or',
                      '                (s == "false" or tonumber(s) == 0) and "false" or "unknown"',
                      f'  if _hmi_pipe_state["{ids[0]}"] ~= state then',
                      '    local on = state == "true" and "true" or "false"',
                      '    local idle = state == "unknown" and "#DB942D" or "#51657A"',
                      "    local ok = true",
                      "    for _,id in ipairs({"+",".join(map(json.dumps,ids))+"}) do",
                      '      if ui:setProp(id,"pipe.fluid_color_override",on == "true" and "#38BDF8" or idle) ~= 1 then ok=false end',
                      '      if ui:setProp(id,"pipe.flow_symbol_color_override",on == "true" and "#EBFFFF" or idle) ~= 1 then ok=false end',
                      '      if ui:setProp(id,"pipe.enable_flow",on) ~= 1 then ok=false end',
                      "    end", f'    if ok then _hmi_pipe_state["{ids[0]}"] = state end',"  end","end"])
    return "\n".join(lines)


class PageBindings:
    """One immutable device snapshot per composition batch, never across saves."""
    def __init__(self, root):
        self.root = root
        self.snapshot = self.catalog = None
        self.cache = {}
        self.counts = {}

    def __call__(self, ref, *, feedback=False):
        from project_objects import Snapshot, Catalog
        from object_binding import _NUMERIC_TYPES, _point_binding
        from hmi_tasks import TaskError
        require(isinstance(ref,list) and len(ref)==2,"Use [deviceId,pointId]")
        device,point=ref
        require(all(isinstance(v,str) and v for v in (device,point)), "Use saved [deviceId,pointId] strings")
        key=(device,point)
        if key not in self.cache:
            try:
                if self.snapshot is None:
                    self.snapshot = Snapshot(self.root)
                    self.catalog = Catalog(self.snapshot)
                self.cache[key] = _point_binding(self.snapshot, self.catalog,
                    dict(kind="point", deviceId=device, id=point), counts=self.counts)
            except TaskError as error:
                raise ValueError(str(error)) from error
        read=self.cache[key]
        require(feedback or (read["type"] in _NUMERIC_TYPES and read["bitStart"] == -1),
                "Use numeric points for readings and levels; use indicators for states")
        return read


def expand(spec, root, *, bindings=None, indicators=False, bottom=0, scene=None, local_cycle=False, local_timer=False):
    page=spec["page"]
    require(isinstance(page,dict) and isinstance(spec.get("widgets",[]),list)
            and all(isinstance(w,dict) for w in spec.get("widgets",[])), "Expected page and widget objects")
    width,height=page["pageWidth"],page["pageHeight"]
    resolve = bindings if bindings is not None else PageBindings(root)
    require(resolve.root == root, "Bindings belong to another project")
    monitor = None
    hooks = {}
    automated = "design" in spec
    if automated:
        from auto_design import build, status_script
        original = dict(spec)
        hooks = original.pop("lifecycleScripts", {})
        require(isinstance(hooks, dict) and set(hooks) <= {"init", "userTimer", "close"}
                and all(isinstance(script, str) for script in hooks.values()), "Invalid design lifecycle scripts")
        spec = build(original, resolve, bottom=bottom, scene=scene)
        page = spec["page"]
        monitor = original["design"].get("monitor")
    require(isinstance(spec.get("levels",{}),dict),"Use levels:{pictureId:[deviceId,pointId]}")
    result=dict(spec)
    widgets=result["widgets"]=list(spec.get("widgets",[]))
    parts=result.pop("parts",[])
    require(isinstance(parts,list) and len(parts)<=256,"Use up to 256 parts per page")
    for part in parts:
        picture,caption=equipment(part)
        bg=page.get("backgroundColor","#FFFFFF")
        require(isinstance(bg,str) and re.fullmatch(r"#[0-9A-Fa-f]{6}",bg),"Parts need a #RRGGBB background")
        r,g,b=(int(bg[i:i+2],16) for i in (1,3,5))
        caption["props"]["textStyle"]["color"]="#F4FBFF" if .299*r+.587*g+.114*b<135 else "#0C2337"
        if (picture["y"]>=68 and page.get("displayName") and
                not any(w.get("y",0)<68 for w in widgets)):
            widgets.append(dict(id="page_heading",type="label",x=28,y=8,width=width-56,height=52,z=2,
                                props={"text":page["displayName"],"textStyle":{"size":22,"bold":True,
                                       "color":caption["props"]["textStyle"]["color"]}}))
        for other in widgets:
            if other["type"]=="picture":
                x,y,w,h=part["bounds"]
                a,b=other.get("x",0),other.get("y",0)
                if x<a+other.get("width",0) and a<x+w and y<b+other.get("height",0) and b<y+h:
                    raise ValueError(f"Parts {picture['id']} and {other['id']} overlap; adjust bounds")
        widgets.extend((picture,caption))
    pictures={w["id"]:w for w in widgets if w["type"]=="picture"}
    groups=defaultdict(list)
    used=set()
    for grid in result.pop("metrics",[]):
        x,y,w,h=grid["box"]
        for item in widgets:
            if item["type"] in ("rect","line") or item.get("visible") is False:
                continue
            a,b=item.get("x",0),item.get("y",0)
            if a<x+w and a+item.get("width",0)>x and b<y+h and b+item.get("height",0)>y:
                raise ValueError(f"{item['id']} overlaps metrics box {grid['box']}; move the group or resize the box")
        widgets.extend(metrics(grid,resolve,indicators=indicators))
    for key,ref in result.pop("levels",{}).items():
        item=pictures[identifier(key)]
        props=item["props"]
        pattern=port_pattern(props.get("imageSource"))
        require(pattern and "sightRect" in pattern and props.get("fitMode")=="contain"
                and not props.get("rotation"),"No registered sight glass: "+key)
        low,high=0,100
        if isinstance(ref,dict):
            require(set(ref)=={"point","minimum","maximum"},"Supply point, minimum and maximum for levels")
            low,high,ref=ref["minimum"],ref["maximum"],ref["point"]
            require(type(low) is int and type(high) is int and -2147483648 <= low < high <= 2147483647,
                    "Use increasing integer limits for the sight glass")
        pw,ph=pattern["size"]
        width_px,height_px=item["width"],item["height"]
        scale=min(width_px/pw,height_px/ph)
        x,y,w,h=pattern["sightRect"]
        require(scale*w>=8,"Sight glass too small")
        widgets.append(dict(id=key+"_level",type="pro_v",z=item.get("z",0)+1,
            x=round(item["x"]+(width_px-pw*scale)/2+x*scale),
            y=round(item["y"]+(height_px-ph*scale)/2+y*scale),width=round(w*scale),height=round(h*scale),
            props={"readDevice":resolve(ref),"minimum":low,"maximum":high,"fillColor":"#13BEE8",
                   "barWidth":round(w*scale),"emptyFillColor":"#061C31","showPercent":False,"vertical":True}))
    for link in result.pop("routes",[]):
        require(isinstance(link,dict) and all(isinstance(link.get(k),list) and len(link[k])==2
                for k in ("from","to")), "Routes need from/to [pictureId,portIndex]")
        require(isinstance(link["from"][0],str),"Start at [pictureId,index]")
        for ref in (link["from"],link["to"]):
            require((isinstance(ref[0],str) and type(ref[1]) is int)
                    or all(type(n) is int for n in ref),"Use [pictureId,index] or a boundary [x,y]")
            require(tuple(ref) not in used,"Port already connected; use a native tee for branches")
            used.add(tuple(ref))
        parts=route(link,pictures,allow_outlet=automated)
        for index,part in enumerate(parts):
            x,y,w,h=(part[k] for k in ("x","y","width","height"))
            for box in spec.get("metrics",[]):
                a,b,m,n=box["box"]
                require(not (x<a+m and a<x+w and y<b+n and b<y+h),
                        "Route overlaps metrics: "+link["id"])
            for item in widgets:
                if item["type"] not in ("picture","label","pipe") or item.get("visible") is False:
                    continue
                if item["type"]=="picture" and ((index==0 and item["id"]==link["from"][0])
                        or (index==len(parts)-1 and item["id"]==link["to"][0])):
                    continue
                a,b=item.get("x",0),item.get("y",0)
                if x<a+item.get("width",0) and a<x+w and y<b+item.get("height",0) and b<y+h:
                    raise ValueError(f"Route {part['id']} overlaps {item['id']}; move equipment or adjust via")
        widgets.extend(parts)
        if "feedback" in link:
            read=resolve(link["feedback"],feedback=True)
            require(read["bitStart"]==-1 and all(re.fullmatch(r"[\w.-]+",read[k]) for k in
                    ("deviceId","segment","address","type")), "Feedback requires a direct 0/1 scalar")
            groups[tuple(read[k] for k in ("deviceId","segment","address","type"))].extend(w["id"] for w in parts)
    for w in widgets[len(spec.get("widgets",[])):]:
        require(0<=w["x"]<=width-w["width"] and 0<=w["y"]<=height-w["height"],
                "Generated widget outside page: "+w["id"])
    share = original["design"].get("share") if automated else None
    if groups or monitor or share:
        require("lifecycle" not in page and "lifecycleScripts" not in spec,"Keep custom lifecycle scripts separate")
        script=feedback_script(groups)
        result["page"]=dict(page,lifecycle=dict(enable_init_script=True,enable_user_timer=True,user_timer_interval_ms=500))
        result["lifecycleScripts"]=dict(init=feedback_script(groups,True),userTimer=script)
        if share:
            from auto_design import share_script
            chart = next(w for w in widgets if w["id"] == "share_chart")
            design = original["design"]
            total_ref = design["metrics"][0][2] if "shareTotal" in design else None
            lcds = [(w["id"], w["props"]["readDevice"]) for w in widgets
                    if (local_cycle or local_timer) and w["type"] == "lcd"]
            update = share_script(share, resolve, chart, total_ref, cycle_lcds=lcds, local_timer=local_timer)
            result["lifecycleScripts"]["init"] += "\n_design_share = nil\n" + update
            result["lifecycleScripts"]["userTimer"] += "\n" + update
        if monitor:
            status = status_script(monitor, resolve, original["design"].get("theme", "dark"))
            result["lifecycleScripts"]["init"] += "\n_design_state = nil\n" + status
            result["lifecycleScripts"]["userTimer"] += "\n" + status
    if hooks:
        scripts = result.setdefault("lifecycleScripts", {})
        for event, code in hooks.items():
            scripts[event] = "do\n" + code + "\nend\n" + scripts.get(event, "")
        lifecycle = dict(result["page"].get("lifecycle", {}))
        if "userTimer" in hooks:
            lifecycle.update(enable_user_timer=True, user_timer_interval_ms=500)
        if "init" in hooks:
            lifecycle["enable_init_script"] = True
        if "close" in hooks:
            lifecycle["enable_end_script"] = True
        result["page"] = dict(result["page"], lifecycle=lifecycle)
    return result,resolve.snapshot
