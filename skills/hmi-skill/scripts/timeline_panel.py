"""Ordered phases with measured time and independent device feedback."""
from page_compose import identifier, require


def timeline(design, resolve, bounds, add, rect, label, palette):
    x, y, w, h, gap = bounds
    panel, ink, sub, accent, line = palette
    ticks = design["timeline"]
    require(isinstance(ticks, list) and 3 <= len(ticks) <= 7
            and all(isinstance(t,list) and len(t)==2 and type(t[1]) is int and t[1]>0
                    for t in ticks[1:]), "Supply elapsed ID and 2..6 [status ID, seconds] pairs")
    items = {identifier(k):(title,ref) for k,title,ref in design["metrics"]}
    elapsed = identifier(ticks[0])
    require(len(items)==len(design["metrics"]) and elapsed in items, "Check timeline metrics")
    caption, ref = items.pop(elapsed)
    bound = resolve(ref)
    total = sum(n for _,n in ticks[1:])
    limit = {"INT16":32767,"UINT16":65535,"INT32":2147483647,"UINT32":2147483647}
    require(total <= limit.get(bound["type"],0), "Use an integer elapsed point with adequate range")
    used = set()
    phases = []
    for key, duration in ticks[1:]:
        require(identifier(key) in items, "Unknown or repeated phase ID: "+key)
        title, ref = items.pop(key)
        read = resolve(ref, feedback=True)
        address = (read["deviceId"], read["segment"], read["address"])
        require(read["type"]=="BOOL" and address not in used, "Bind a distinct BOOL to each phase")
        used.add(address)
        phases.append((key, title, read, duration))

    # Static ticks indicate nominal phase boundaries. The progress bar and
    # feedback lamps are independently bound, including during a pause.
    rest = min(180,max(82,h//4)) if items else 0
    available = h-rest-(gap if rest else 0)-gap
    head = min(190,max(84,available*2//5))
    ch = available-head
    sep = max(22,min(44,w//35))
    width = w-(len(phases)-1)*sep
    require(ch>=92 and width//len(phases)>=130 and len(items)<=4,
            "Enlarge timeline or reduce phase and secondary metric count")
    rect("time_band",x,y,w,head,panel)
    bar = min(22,head//6)
    row = head-bar-gap
    label(elapsed+"_caption",caption,x+gap,y,w//3-gap,row,min(20,row//3),sub)
    add("lcd",elapsed,x+w//3,y,w//3,row,{
        "value":"0","readDevice":bound,"displayStyle":"text","backgroundColor":panel,
        "borderColor":panel,"textStyle":{"size":min(42,row//2,w//33),"color":accent,"backgroundColor":panel}})
    label("time_period","/ "+str(total)+" s",x+2*w//3,y,w//3-gap,row,min(24,row//3),ink,"right")
    add("pro_h","time_progress",x+gap,y+row,w-2*gap,bar,{
        "readDevice":bound,"minimum":0,"maximum":total,"value":0,"vertical":False,
        "barHeight":bar,"showPercent":False,"borderColor":line,"backgroundColor":panel,
        "emptyFillColor":line,"fillColor":accent})
    cy = y+head+gap
    offset = 0
    for i,(key,title,read,duration) in enumerate(phases):
        left = x+width*i//len(phases)+sep*i
        cw = width*(i+1)//len(phases)-width*i//len(phases)
        section = min(60,ch//4)
        size = min(96,ch-2*section-4,cw//2)
        rect(key+"_surface",left,cy,cw,ch,panel)
        label(key+"_caption",f"{i+1:02}   {title}",left+4,cy,cw-8,section,min(19,section//2),ink,"center")
        add("bit_lamp",key,left+(cw-size)//2,cy+(ch-size)//2,size,size,
            {"readDevice":read,"backgroundColor":panel,"borderColor":panel})
        end = offset+duration
        label(key+"_span",f"{offset} – {end} s",left+4,cy+ch-section,cw-8,section,min(16,section//2),sub,"center")
        if i:
            label(key+"_next","→",left-sep,cy,sep,ch,min(20,sep//2),accent,"center")
            rect(key+"_tick",x+gap+(w-2*gap)*offset//total-1,y+row+bar,2,gap//2,sub)
        offset = end
    if items:
        return [x,y+h-rest,w,rest], [[k,*v] for k,v in items.items()]
