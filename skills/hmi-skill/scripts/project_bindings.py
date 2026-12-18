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


def _map(value):
    return value if isinstance(value, dict) else {}


def _list(value):
    return value if isinstance(value, list) else []


def scene_section(props, name):
    flat = "scene3d." + name
    if flat in props:
        return props[flat], (flat,)
    return _map(props.get("scene3d")).get(name), ("scene3d", name)


def _input_consumers(automation):
    """Static dependencies only. Conditions and priority decide actual playback."""
    actions = _map(automation.get("actions"))
    consumers = {}

    def use(name, **item):
        if not isinstance(name, str) or not name:
            return
        details = consumers.setdefault(name, dict(consumerCount=0, consumers=[]))
        details["consumerCount"] += 1
        if len(details["consumers"]) < 12:
            details["consumers"].append({k:v for k,v in item.items() if isinstance(v, (str, int, bool))})
        else:
            details["consumersTruncated"] = True

    for key, action in actions.items():
        action = _map(action)
        use(action.get("input"), role="direct", action=key, owner=action.get("owner", ""))
    for key, rule in _map(automation.get("rules")).items():
        rule = _map(rule)
        trigger = rule.get("trigger", "command")
        info = dict(rule=key, enabled=rule.get("enabled") is not False)
        if trigger not in ("command", "start"):
            use(rule.get("input"), role="trigger", trigger=trigger, **info)
        for index, step in enumerate(_list(rule.get("steps"))):
            step = _map(step)
            use(step.get("wait"), role="wait", step=index, **info)
            use(_map(step.get("if")).get("input"), role="condition", step=index, **info)
    return consumers


def _scene_reads(props, loc, cid, record):
    # Scene3D::readDescription and sceneBindings select a single status, one
    # source per property and the named automation inputs. Never scan arbitrary
    # model metadata or use a visual instance's deviceId as a PLC device.
    def bind(source, path, prop, target):
        source = _map(source)
        if source.get("sourceType") == "deviceVariable":
            raw = _map(source.get("deviceVariable"))
            node = _read_device(raw, {}) if raw else None
            if node:
                for key in ("pointId", "point_id", "variableId"):
                    if key in raw:
                        node[key] = raw[key]
            record(cid, prop, loc+path+("deviceVariable",), node, "scene3d", sceneTarget=target)

    instances, base = scene_section(props, "instances")
    for i, row in enumerate(_list(instances)):
        row = _map(row)
        instance = row.get("id")
        instance = instance if isinstance(instance, str) else ""
        path = base+(i,)
        properties = _map(row.get("properties"))
        state = _map(properties.get("eqpt_state"))
        prop = "scene3d.status."+instance if instance else None
        target = dict(kind="status", instanceId=instance)
        if "source" in state:
            bind(state["source"], path+("properties","eqpt_state","source"), prop, target)
        else:
            bind(row.get("statusSource"), path+("statusSource",), prop, target)
        for name, field in properties.items():
            if name != "eqpt_state":
                bind(_map(field).get("source"), path+("properties", name, "source"),
                     "scene3d.property."+instance+"/"+name if instance else None,
                     dict(kind="property", instanceId=instance, property=name))
    automation, base = scene_section(props, "automation")
    automation = _map(automation)
    consumers = _input_consumers(automation)
    for name, entry in _map(automation.get("inputs")).items():
        bind(_map(entry).get("valueSource"), base+("inputs", name, "valueSource"),
             "scene3d.input."+name, dict(kind="input", input=name, **consumers.get(name, {})))


def page_reads(page, *, include_scene=False):
    """Return all candidates, including the original path of every displaced read.

    RuntimePage::addBinding replaces only the same (controlId, propertyName).
    Writes are independent of this presentation rule.
    """
    last, rows = {}, []
    def record(cid, prop, location, node, kind, **meta):
        key = (cid,prop)
        if key in last and "sceneTarget" in last[key]:
            meta.setdefault("sceneTarget", last[key]["sceneTarget"])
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
        if include_scene and kind == "scene3d":
            _scene_reads(props, loc, cid, record)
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
