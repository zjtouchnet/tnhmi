"""Model-authored, page-relative placement for native HMI controls."""
from page_compose import caption_units, identifier, require


def regions(layout, keys, box):
    """Use shared integer edges. Never move or drop an overlapping operator action."""
    ox, oy, width, height = box
    require(isinstance(layout, list) and 1 <= len(layout) <= 120,
            "Use canvas rows [ID,x,y,width,height,optional tone], percentages 0..100")
    missing = set(keys)
    placed = []
    for i, row in enumerate(layout):
        require(isinstance(row, list) and len(row) in (5,6) and isinstance(row[0],str),
                f"canvas row {i+1}: use [ID,x,y,width,height,optional tone]")
        name, x, y, w, h = row[:5]
        tone = row[5] if len(row)==6 else "normal"
        require(tone in ("normal","primary","warning","danger","muted"), name+": invalid canvas tone")
        if not name.startswith("@"):
            require(name in missing, name+": unknown or repeated canvas ID, use each control once")
            missing.remove(name)
        require(all(type(n) is int for n in (x,y,w,h)) and 0 <= x < x+w <= 100 and 0 <= y < y+h <= 100,
                name+": use integer x,y,width,height inside 0..100")
        for other, _, (a,b,c,d) in placed:
            require(x+w<=a or a+c<=x or y+h<=b or b+d<=y,
                    f"canvas overlap {other} {[a,b,c,d]} with {name} {[x,y,w,h]}. Adjust only their bounds.")
        placed.append((name,tone,(x,y,w,h)))
    require(not missing, "Missing canvas IDs: "+", ".join(sorted(missing)))
    # Remove only large unused outer margins. A heading spanning the whole
    # screen must not cause any content to be cropped. Keep shared edges exact.
    def full_heading(name, r):
        return name.startswith("@") and r[2] >= 85 and all(
            other is r or r[1]+r[3] <= other[1] or other[1]+other[3] <= r[1]
            for _,_,other in placed)

    def edge(axis, pixels):
        content = [r for name,_,r in placed if axis or not full_heading(name,r)]
        if not content:
            return lambda v: pixels*v//100
        start = min(r[axis] for r in content)
        end = max(r[axis]+r[axis+2] for r in content)
        if end-start <= 80 and len(keys) >= 3:
            start, end = max(0,start-3), min(100,end+3)
        else:
            start, end = 0, 100
        return lambda v: pixels*(v-start)//(end-start)
    px, py = edge(0,width), edge(1,height)
    for name, tone, r in placed:
        x,y,w,h = r
        project_x = (lambda v: width*v//100) if full_heading(name,r) else px
        yield name, tone, (ox+project_x(x), oy+py(y), project_x(x+w)-project_x(x), py(y+h)-py(y))


def compose_canvas(design, resolve, box, add, rect, label, palette):
    from auto_design import stage_picture_filename
    canvas, ink, sub, accent, line = palette
    light = design.get("theme") == "light"
    tones = {"normal": ink, "primary": accent, "muted": sub,
             "warning": "#934400" if light else "#FFBC54", "danger": "#B51C30" if light else "#FF7467"}
    controls = {}
    for kind, n in (("metrics",3),("actions",2),("stages",4)):
        for row in design.get(kind, []):
            require(isinstance(row,list) and len(row)==n, f"Check {kind} row length")
            key = identifier(row[0])
            require(key not in controls, "Duplicate canvas control "+key)
            controls[key] = (kind,row)
    spans = design.get("scales", {})
    require(isinstance(spans,dict) and set(spans) <= {r[0] for r in design.get("metrics",[])},
            "scales keys must be numeric metric IDs on this page")
    for i,(key,tone,(x,y,w,h)) in enumerate(regions(design["canvas"],controls,box)):
        color = tones[tone]
        if key.startswith("@"):
            text = key[1:].strip()
            require(text, "Empty canvas annotation. Use @→ for a sequence arrow or remove the empty row.")
            name = "annotation_"+str(i)
            if text == "-":
                rect(name, x, y, 2 if h>w else w, h if h>w else 2, line)
            elif text in ("→","←","↓","↑","↗","↘"):
                label(name, text, x,y,w,h, min(34,h*2//3), accent, "center")
            else:
                require(h>=20, key+": allow room for the heading")
                rect(name+"_mark", x,y+h//5,4,h*3//5, accent if tone=="normal" else color)
                label(name,text,x+14,y,w-14,h,min(23,h//2),color)
            continue
        kind, row = controls[key]
        x,y,w,h = x+4,y+3,w-8,h-6
        require(w>=70 and h>=30,key+": enlarge canvas slot")
        if kind == "actions":
            title = row[1]
            size = min(19, h//3, int((w-14)/caption_units(title)))
            require(h>=40 and size>=10,key+": enlarge touch target or shorten caption")
            bg = {"primary":"#006DB8","warning":"#944B07","danger":"#A52B37"}.get(tone)
            fill = bg or ("#DCEAF4" if light else "#17384F")
            add("button",key,x,y,w,h,{"text":title,"borderRadius":5,"borderColor":bg or line,
                "backgroundColor":fill,"textStyle":{"size":size,"color":"#FFFFFF" if bg else ink,"bold":True}})
            continue
        if kind == "stages":
            _,source,title,note = row
            require(stage_picture_filename(source) and w>=125 and h>=122,
                    key+": use an exact gallery filename and allow at least 135 x 130 px")
            bar = min(66,h//3)
            add("picture",key,x,y,w,h-bar,{"imageSource":source,"fitMode":"contain"},1)
            offset = 0
            if key in design.get("stageSignals",{}):
                read = resolve(design["stageSignals"][key],feedback=True)
                require(read["type"]=="BOOL",key+": stageSignals needs BOOL feedback")
                d = min(42,bar-4)
                add("bit_lamp",key+"_lamp",x,y+h-bar+(bar-d)//2,d,d,
                    {"readDevice":read,"backgroundColor":canvas,"borderColor":canvas})
                offset = d+6
            align = "left" if offset else "center"
            label(key+"_title",title,x+offset,y+h-bar,w-offset,bar//2,min(19,bar//3),color,align)
            label(key+"_note",note,x+offset,y+h-bar//2,w-offset,bar//2,min(14,bar//4),sub,align)
            continue
        _,title,ref = row
        read = resolve(ref,feedback=True)
        require(read["bitStart"]==-1,"Use direct scalar metrics")
        base = {"readDevice":read,"backgroundColor":canvas,"borderColor":canvas}
        if read["type"]=="BOOL":
            require(key not in spans,"No scale on BOOL "+key)
            d = min(50,h,w//4)
            add("bit_lamp",key,x,y+(h-d)//2,d,d,base)
            label(key+"_caption",title,x+d+8,y,w-d-8,h,min(21,h//2),color)
            continue
        color = accent if tone=="normal" else color
        if key in spans:
            limits = spans[key]
            require(isinstance(limits,list) and len(limits)==2 and all(type(v) is int for v in limits)
                    and -2147483648 <= limits[0] < limits[1] <= 2147483647 and h>=65,
                    key+": use increasing integer limits and at least 72 px for a scaled metric")
            bar = min(18,h//6)
            add("pro_h",key+"_scale",x,y+h-bar,w,bar,dict(base,minimum=limits[0], maximum=limits[1],
                value=limits[0],barHeight=bar,vertical=False,showPercent=False,emptyFillColor=line,fillColor=color))
            h -= bar+4
        if w>=3*h and w>=235:
            cap = w//2
            label(key+"_caption",title,x,y,cap,h,min(18,h//3),sub)
            x,w = x+cap,w-cap
        else:
            cap = min(46,h//3)
            require(cap>=16,key+": increase metric height")
            label(key+"_caption",title,x,y,w,cap,min(20,cap//2+1),sub,"center")
            y,h = y+cap,h-cap
        add("lcd",key,x,y,w,h,dict(base,value="0",displayStyle="text",
            textStyle={"color":color,"backgroundColor":canvas,"size":min(76,h*3//5,w//8)}))
