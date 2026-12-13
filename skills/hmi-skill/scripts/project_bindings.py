"""Resolve scalar, chart/grid and page read bindings in native load order."""
from functools import lru_cache
import re

import hmi_tasks as io


@lru_cache(maxsize=1)
def default_properties():
    return io.read_json(io.SKILL/"catalogs/controls/runtime-binding-properties.json")


def _offset(segment, address):
    segment = str(segment).upper()
    if segment not in ("LW","RW"):
        return None
    match = re.fullmatch(r"(?:"+segment+r")?:?\s*([0-9]+)",str(address).strip(),re.I)
    if match and len(match[1])<=20:
        return segment,str(int(match[1]))


def _read_device(raw, source):
    value = {k:raw[k] for k in ("deviceId","segment","address","type","length","bitStart") if k in raw}
    if not value.get("type"):
        value["type"] = source.get("type")
    if not value.get("length"):
        value["length"] = source.get("length",1)
    if str(value.get("bitStart",-1))=="-1":
        value["bitStart"] = source.get("bitStart",-1)
    if str(value.get("deviceId"))=="0":
        parsed = _offset(value.get("segment"),value.get("address"))
        if parsed:
            value["address"] = parsed[1]
    return value


def _explicit(variable, generated):
    """The same-address, single LW/RW word alias keeps its original type."""
    bare = re.fullmatch(r"(LW|RW)([0-9]{1,20})",variable,re.I)
    if bare:
        segment, address = bare[1].upper(),str(int(bare[2]))
        if (generated and str(generated.get("deviceId"))=="0" and generated.get("type")
                and str(generated.get("length"))=="1" and str(generated.get("bitStart"))=="-1"
                and _offset(generated.get("segment"),generated.get("address"))==(segment,address)):
            return generated, "typedAlias"
        return dict(deviceId="0",segment=segment,address=address,type="UINT16",length=1), "localWord"
    bit = re.fullmatch(r"(LB)\s*([0-9]{1,10})|(LW_BIT|RW_BIT)\s*([0-9]{1,10})\.([0-9]{1,2})",variable,re.I)
    if bit:
        if bit[1]:
            segment,address = "LB",str(int(bit[2]))
        elif int(bit[5])<16:
            segment,address = bit[3].upper(),str(int(bit[4]))+"."+str(int(bit[5]))
        else:
            return None,"invalidLocalBit"
        return dict(deviceId="0",segment=segment,address=address,type="BOOL",length=1), "localBit"
    if variable.upper().startswith("EXTERNAL:"):
        parts = [part.strip() for part in variable[9:].split("|")]
        if len(parts) not in (5,6) or not all(parts):
            return None,"invalidDescriptor"
        device,segment,address,kind,length = parts[:5]
        if not re.fullmatch("[0-9]{1,10}",length) or not 1<=int(length)<=2147483647:
            return None,"invalidDescriptor"
        value = dict(deviceId=device,segment=segment,address=address,type=kind,length=int(length))
        if len(parts)==6:
            from hmi import validate_integer_bitfield
            if not re.fullmatch("[0-9]{1,3}",parts[5]):
                return None,"invalidDescriptor"
            errors = []
            value["bitStart"] = int(parts[5])
            validate_integer_bitfield(kind,int(length),value["bitStart"],"descriptor",errors)
            if errors:
                return None,"invalidDescriptor"
        return _read_device(value,{}),"descriptor"
    if not variable or variable.upper().startswith(("LSYSVAR.","RECIPE.")):
        return None,"runtimeVariable"
    return dict(pointId=variable),"variableId"


def page_reads(page):
    """Return all candidates, including the original path of every displaced read.

    RuntimePage::addBinding replaces only the same (controlId, propertyName).
    Writes are independent of this presentation rule.
    """
    last, rows = {}, []
    def record(cid, prop, location, node, kind, **meta):
        key = (cid,prop)
        row = dict(controlId=cid,propertyName=prop,pathComponents=location,
                   node=node,sourceKind=kind,**meta)
        if cid and prop:
            if key in last:
                last[key]["supersededBy"] = location
            last[key] = row
        rows.append(row)

    for index,widget in enumerate(page.get("widgets",[])):
        cid = widget["widgetId"]
        props = widget.get("props",{})
        kind = widget["widgetType"].strip().lower()
        loc = ("widgets",index,"props")
        read = props.get("readDevice")
        if isinstance(read,dict) and read.get("enabled"):
            prop = next((str(read[k]).strip() for k in ("propertyName","targetProperty","bindingProperty")
                         if read.get(k) and str(read[k]).strip()),default_properties().get(kind))
            config = props.get("dataBindingConfig")
            source = config.get("source") if isinstance(config,dict) else None
            if not isinstance(source,dict):
                source = {}
            value = _read_device(read,source)
            record(cid,prop,loc+("readDevice",),value if prop else None,"readDevice" if prop else "unknownProperty")
        if kind not in ("grid","chart"):
            continue
        collection = kind+"Bindings"
        for i,series in enumerate(props.get(collection) or []):
            config = series.get("binding") if isinstance(series,dict) else None
            binding = config.get("readDevice") if isinstance(config,dict) else None
            if not isinstance(binding,dict) or not binding.get("enabled"):
                continue
            name = str(series.get("id") or "").strip()
            record(cid,kind+".binding."+name if name else None,
                   loc+(collection,i,"binding","readDevice"),_read_device(binding,{}) if name else None,
                   "series" if name else "missingSeriesId",bindingId=name,bindingCollection=collection)
    generated = {key:row["node"] for key,row in last.items()}
    for i,item in enumerate(page.get("bindings",[])):
        cid = str(item.get("controlId","")).strip()
        prop = str(item.get("propertyName","")).strip()
        node,kind = _explicit(str(item.get("variableId","")).strip(),generated.get((cid,prop)))
        record(cid,prop,("bindings",i,"variableId"),node,kind)
    return rows
