-- Native-source business planning only. No files, models, PLC or UI execution.
local core=...
local A,copy,equal,kind,fail=core.array,core.copy,core.equal,core.kind,core.fail
local function object(v) return kind(v)=="object" end
local function text(v) return type(v)=="string" and v:match("%S")~=nil end
local function key(v) return type(v)=="string" and v:lower() or "" end
local function need(v,c,m) if not v then fail(c,m) end end
local function integer(v) return type(v)=="number" and v==math.floor(v) and math.abs(v)<=9007199254740991 end
local function merge(dst,patch)
  need(object(patch),"invalid_patch","Patch must be an object")
  for k,v in pairs(patch) do
    if object(v) then need(dst[k]==nil or object(dst[k]),"type_change","Object type differs: "..k); dst[k]=dst[k] or {};merge(dst[k],v)
    else need(kind(v)~="array" and v~=core.null,"invalid_patch","No array/null replacement: "..k)
      need(dst[k]==nil or kind(dst[k])==kind(v),"type_change","Scalar type differs: "..k);dst[k]=copy(v) end
  end
end
local function number_mirror(f,k,v)
  if type(f[k])=="string" then f[k]=tostring(v) else f[k]=v end
end
local function flag_mirror(f,k,v)
  if type(f[k])=="number" then f[k]=v and 1 or 0
  elseif type(f[k])=="string" then f[k]=(f[k]=="true" or f[k]=="false") and tostring(v) or (v and "1" or "0")
  else f[k]=v end
end
-- SourceDeviceStorage reads featureFlags first on external devices. Local HMI
-- has its own loader and is never enabled/disabled through device.update.
local function enabled_state(d)
  if d.deviceId=="0" then return true,false end
  local flags=d.featureFlags
  local enabled=d.enabled~=false
  local conflict=d.enabled~=nil and type(d.enabled)~="boolean"
  if flags==nil then return enabled,conflict end
  if not integer(flags) or flags < -2147483648 or flags > 2147483647 then return enabled,true end
  return flags~=0,conflict or (d.enabled~=nil and enabled~=(flags~=0))
end
local function endpoint_issue(d)
  if d.deviceId=="0" then return end
  local mode=(d.interface or {}).mode
  if key(d.driverId)=="modbus_tcp" and mode~=2 then return "interface.mode" end
  if mode~=2 then return end
  local c=d.connection or {}
  local host=type(c.ipAddress)=="string" and c.ipAddress or c.host
  if not text(host) then return "connection.ipAddress" end
  if not integer(c.port) or c.port<1 or c.port>65535 then return "connection.port" end
  local ext=(d.driverProperties or {}).extProperties or {}
  if ext.tcp_port~=nil and tonumber(ext.tcp_port)~=c.port then return "driverProperties.extProperties.tcp_port" end
  if text(ext.tcp_ip) and ext.tcp_ip~=host then return "driverProperties.extProperties.tcp_ip" end
end
local connection_types={ipAddress="string",port="number",stationNumber="number",baudRate="number",
                        dataBits="number",stopBits="number",parity="string",packInterval="number"}
local function connection(d,patch)
  for field,value in pairs(patch) do
    local expected=connection_types[field]
    need(expected,"unsupported_connection_field","Use connection.ipAddress, port or another native connection field: "..field)
    need(type(value)==expected and (expected~="number" or (integer(value) and value>=-2147483648 and value<=2147483647)),
         "invalid_connection_value","Check the JSON type of connection."..field)
  end
  if patch.port~=nil then
    need(integer(patch.port) and patch.port>=1 and patch.port<=((d.interface or {}).mode==1 and 256 or 65535),"invalid_port","Port is outside the selected interface range")
  end
  local ext=(d.driverProperties or {}).extProperties or {}
  if ((d.interface or {}).mode==2 or ext.protocol=="tcp") then
    if patch.port~=nil and ext.tcp_port~=nil then number_mirror(ext,"tcp_port",patch.port) end
    if patch.ipAddress~=nil and ext.tcp_ip~=nil then ext.tcp_ip=patch.ipAddress end
  end
end
local function index(files,devicePaths)
  local idx={devices={},points={},members={},files={},duplicates=A()}
  for _,f in ipairs(files) do
    idx.files[f.path]=f
    if devicePaths[f.path] then
      local d=f.content;need(object(d) and text(d.deviceId),"invalid_device","Missing deviceId: "..f.path)
      local dk=key(d.deviceId);need(not idx.devices[dk],"duplicate_device_id",d.deviceId)
      idx.devices[dk]={file=f,doc=d}
      for _,p in ipairs(d.points or {}) do
        need(text(p.pointId),"invalid_point","Missing pointId in "..f.path)
        local pk=key(p.pointId)
        if idx.points[pk] then idx.duplicates[#idx.duplicates+1]={pointId=p.pointId,paths=A({idx.points[pk].file.path,f.path})}
        else idx.points[pk]={point=p,device=d,file=f} end
      end
      for _,m in ipairs(d.members or {}) do idx.members[key(m.memberId)] = true end
    end
  end
  return idx
end
local aliases={deviceId={"deviceId","dev_id","device_id"},segment={"segment","area","addressType"},address={"address","addr"}}
local function alias(t,n) for _,k in ipairs(aliases[n]) do if t[k]~=nil then return t[k],k end end end
-- Device fields can carry decimal strings. Never coerce malformed values to
-- -1 (the entire word), or accept Lua's hexadecimal/exponent syntax here.
local function bit_start(v)
  if v==nil then return -1 end
  if type(v)=="string" and v:match("^%s*[+-]?%d+%s*$") then
    local n=tonumber(v);if integer(n) then return n end
  end
  return v
end
local point_keys={"pointId","variableId","point_id"}
local function binding_id(t)
  local id
  for _,k in ipairs(point_keys) do
    local v=t[k]
    if v~=nil and v~="" then
      need(text(v) and (not id or id==key(v)),"point_id_conflict","Review inconsistent point ID aliases")
      id=key(v)
    end
  end
  return id
end
local function tuple(t)
  if not object(t) then return nil end
  local d,dk=alias(t,"deviceId");local s,sk=alias(t,"segment");local a,ak=alias(t,"address")
  if not text(d) or not text(s) or not text(a) then return nil end
  return {deviceId=d,segment=s,address=a,type=t.type or t.dataType,length=t.length,bitStart=bit_start(t.bitStart),keys={deviceId=dk,segment=sk,address=ak}}
end
local function point_tuple(d,p)
  return {deviceId=d.deviceId,segment=p.segment,address=p.address,type=p.dataType,length=p.length or 1,bitStart=bit_start((p.fields or {}).bit_start)}
end
local function same(a,b)
  local function address(x,y) return x==y or (type(x)=="string" and type(y)=="string" and x:match("^%d+$") and y:match("^%d+$") and tonumber(x)==tonumber(y)) end
  return a and b and key(a.deviceId)==key(b.deviceId) and key(a.segment)==key(b.segment)
    and address(a.address,b.address) and key(a.type)==key(b.type) and (a.length or 1)==(b.length or 1) and a.bitStart==b.bitStart
end
local function location(a,b)
  if not a or not b then return false end
  local function norm(v) return type(v)=="string" and v:match("^%d+$") and tonumber(v) or v end
  return key(a.deviceId)==key(b.deviceId) and key(a.segment)==key(b.segment) and norm(a.address)==norm(b.address)
end
local function dynamic_hit(r,t)
  if r.kind~="lua-dynamic" then return false end
  local known=r.target or {}
  return location({deviceId=known.deviceId or t.deviceId,segment=known.segment or t.segment,
                   address=known.address or t.address},t)
end
local function ref_path(r)
  return r.path..(r.jsonPath and " "..core.encode(r.jsonPath) or "")..(r.line and ":"..r.line or "")
end
local function walk(node,path,visit)
  if kind(node)=="array" then for i,v in ipairs(node) do local p=copy(path);p[#p+1]=i-1;walk(v,p,visit) end
  elseif object(node) then visit(node,path);for k,v in pairs(node) do local p=copy(path);p[#p+1]=k;walk(v,p,visit) end end
end
local function definition(path,deviceFile)
  return deviceFile and (#path==0 or path[1]=="points" or path[1]=="members" or path[1]=="connection" or path[1]=="driverProperties")
end
local function lua_calls(source,visit)
  -- Tokenize comments/strings before recognizing explicit ui calls, including multiline calls.
  -- This is not a proof about aliases, custom wrappers or arbitrary Lua execution.
  local tokens={};local i=1
  while i<=#source do
    local tail=source:sub(i);local ch=tail:sub(1,1)
    if ch:match("%s") then i=i+1
    elseif tail:sub(1,2)=="--" then
      local eq=tail:match("^%-%-%[(=*)%[")
      if eq then local _,last=source:find("]"..eq.."]",i+4+#eq,true);i=last and last+1 or #source+1
      else local last=source:find("[\r\n]",i+2);i=last or #source+1 end
    elseif ch=='"' or ch=="'" then
      local quote=ch;local out={};i=i+1
      while i<=#source do
        local c=source:sub(i,i);i=i+1
        if c==quote then break
        elseif c=="\\" then
          local digits=source:sub(i):match("^(%d%d?%d?)")
          if digits then out[#out+1]=string.char(tonumber(digits)%256);i=i+#digits
          else local e=source:sub(i,i);out[#out+1]=({n="\n",r="\r",t="\t"})[e] or e;i=i+1 end
        else out[#out+1]=c end
      end
      tokens[#tokens+1]={kind="literal",value=table.concat(out)}
    else
      local eq=tail:match("^%[(=*)%[")
      if eq then
        local first,last=source:find("]"..eq.."]",i+2+#eq,true)
        tokens[#tokens+1]={kind="literal",value=source:sub(i+2+#eq,(first or #source+1)-1)};i=last and last+1 or #source+1
      else
        local word=tail:match("^[%a_][%w_]*");local number=tail:match("^%-?%d+")
        local v=word or number or ch;tokens[#tokens+1]={kind=number and "literal" or "token",value=v};i=i+#v
      end
    end
  end
  local function value(n) return tokens[n] and tokens[n].value end
  for n=1,#tokens-3 do
    if value(n)=="ui" and value(n+1)==":" and value(n+3)=="(" then
      local method=value(n+2)
      if method=="readByID" or method=="writeByID" or method=="read" or method=="write" then
        local values=A();local j=n+4;local simple=true
        while value(j) and value(j)~=")" do
          if tokens[j].kind~="literal" then simple=false;break end
          values[#values+1]=value(j);j=j+1
          if value(j)=="," then j=j+1 elseif value(j)~=")" then simple=false;break end
        end
        if value(j)~=")" then simple=false end
        visit(method,values,simple)
      end
    end
  end
end
local function references(files,devicePaths,scripts)
  local refs=A()
  for _,f in ipairs(files) do
    if f.kind=="json" then
      walk(f.content,A(),function(node,path)
        if definition(path,devicePaths[f.path]) then return end
        local t=tuple(node)
        if t then refs[#refs+1]={kind="address",path=f.path,jsonPath=copy(path),target=t} end
        local page=f.pageBindings and #path==2 and path[1]=="bindings" and f.pageBindings[tostring(path[2])]
        if page then
          refs[#refs+1]={kind="page-address",path=f.path,jsonPath=copy(path),field="variableId",
                        sourceKind=page.sourceKind,target=tuple(page.target)}
        end
        for _,field in ipairs({"pointId","variableId","point_id","memberId"}) do
          if text(node[field]) and not (page and field=="variableId") then refs[#refs+1]={kind=field=="memberId" and "member" or "point",path=f.path,jsonPath=copy(path),field=field,id=node[field]} end
        end
        if not t and text(node.deviceId) then refs[#refs+1]={kind="device",path=f.path,jsonPath=copy(path),id=node.deviceId} end
      end)
    end
  end
  for _,s in ipairs(scripts or {}) do
    for _,action in ipairs(s.actionWrites or {}) do
      local t=action.target
      local fixed=text(t.deviceId) and text(t.segment) and text(t.address)
      t.bitStart=bit_start(t.bitStart);t.length=tonumber(t.length)
      refs[#refs+1]={path=s.path,jsonPath=s.jsonPath,line=action.line,method="executeAction",
                     kind=fixed and "lua-address" or "lua-dynamic",target=t}
    end
    lua_calls(s.content,function(method,values,simple)
      local ref={path=s.path,jsonPath=s.jsonPath,method=method,kind="lua-dynamic"}
      if simple and (method=="readByID" or method=="writeByID") and text(values[1]) then ref.kind="lua-point";ref.id=values[1]
      elseif simple and #values>=5 then ref.kind="lua-address";ref.target={deviceId=values[1],segment=values[2],address=values[3],type=values[4],length=tonumber(values[5]) or 1,bitStart=-1} end
      refs[#refs+1]=ref
    end)
  end
  return refs
end
local function getnode(doc,path) local n=doc;for _,k in ipairs(path) do n=n[type(k)=="number" and k+1 or k] end;return n end
local function page_variable(source,t)
  if source~="descriptor" and t.deviceId=="0" and t.length==1 and t.bitStart==-1 then
    local segment=t.segment:upper()
    if ((segment=="LW" or segment=="RW") and t.type=="UINT16") or (segment=="LB" and t.type=="BOOL") then
      return segment..t.address
    end
  end
  need(not t.deviceId:find("|",1,true),"address_migration_required","Cannot encode the device ID in a page descriptor")
  return "EXTERNAL:"..table.concat({t.deviceId,t.segment,t.address,t.type,t.length},"|")..(t.bitStart>=0 and "|"..t.bitStart or "")
end
local function allocate(used,prefix,maximum)
  prefix=prefix or ""
  local n=maximum or 1000
  if not maximum then
    for id in pairs(used) do
      local digits=id:sub(#prefix+1)
      if id:sub(1,#prefix)==prefix and digits:match("^%d+$") then
        n=math.max(n,tonumber(digits))
      end
    end
  end
  need(n<=9007199254740000,"id_space","ID exceeds supported exact allocation range")
  repeat n=n+1 until not used[key(prefix..string.format("%.0f",n))]
  local id=prefix..string.format("%.0f",n);used[key(id)]=true;return id,n
end
local bits={BOOL=1,INT8=8,UINT8=8,INT16=16,UINT16=16,BCD16=16,INT32=32,UINT32=32,REAL32=32,BCD32=32,INT64=64,UINT64=64,REAL64=64,BCD64=64}
local function access(req,p)
  local raw=(p.fields or {}).read_write_type
  if raw==nil then raw=p.accessMode end
  local mode=req.accessModes[tostring(raw):lower():gsub("%s+","")]
  return mode,raw
end
local function report_state(p)
  local f,r=p.fields or {},p.reporting or {}
  local change=f.change_report_type
  if change==nil then change=r.change end
  if change==nil then change=f.is_change_report end
  local period=tonumber(f.cycle_report_time or r.cycleSeconds) or 0
  if f.cycle_report_type~=nil and (tonumber(f.cycle_report_type) or 0)<=0 then period=0 end
  return change==true or (tonumber(change) or 0)~=0,math.max(0,period)
end
local function check_report(req,p,patch)
  if not patch or (not patch.change and (patch.cycleSeconds or 0)==0) then return end
  local mode=access(req,p)
  need(mode,"invalid_native_access",p.pointId)
  need(mode~="write","write_only_point",p.pointId)
end
local function validate_point(req,d,p)
  need(text(p.name) and text(p.pointId) and text(p.segment) and text(p.address),"invalid_point","Point needs name/ID/segment/address")
  need(p.accessMode=="read" or p.accessMode=="write" or p.accessMode=="readWrite","invalid_access","Use read/write/readWrite")
  local cap=req.capabilities[key(d.deviceId)];need(cap and cap.segments,"unsupported_address_validation","No verified address adapter for "..d.deviceId)
  local s=cap.segments[key(p.segment)];need(s,"unsupported_segment",p.segment)
  local mode=access(req,p)
  need(mode,"invalid_native_access",p.pointId)
  need(mode=="read" or s.write,"readonly_segment",p.segment)
  local b=bits[p.dataType];need(b,"unsupported_layout","First adapter supports numeric scalar/bitfield points only")
  need(p.address:match("^%d+$") and #p.address<=10,"invalid_address","Expected decimal address")
  local address=tonumber(p.address);local len=p.length or 1;local start=bit_start((p.fields or {}).bit_start)
  need(integer(len) and len>=1 and integer(start) and start>=-1,"invalid_length","Invalid scalar length/bitStart")
  local span
  if s.unit=="bit" then need(p.dataType=="BOOL" and len==1 and start==-1,"invalid_bit_layout","Bit segments require BOOL scalar");span=1
  else
    need(b>1,"invalid_word_type","Use an integer bitfield for bit access in a word segment")
    if start>=0 then need(p.dataType:match("^U?INT%d+$") and start<b and len<=b-start,"invalid_bitfield","Bitfield is outside its integer type")
    else need(len==1,"unsupported_array","Numeric arrays are not inferred from length") end
    span=math.ceil(b/16)
  end
  need(address>=s.minimum and address+span-1<=s.maximum,"address_bounds","Address span exceeds verified segment bounds")
  return address,span,start,start>=0 and len or b
end
local function mirror(p,patch)
  p.fields=p.fields or {};local f=p.fields
  local pairs={{"name","var_name"},{"description","description"},{"segment","dc_addr_map_name"},{"address","offset_addr"},{"dataType","data_type_name"},{"length","data_length"},{"accessMode","read_write_type"}}
  for _,v in ipairs(pairs) do if patch[v[1]]~=nil then f[v[2]]=copy(p[v[1]]) end end
  if patch.dataType then f.data_type=p.dataType end
  if patch.length then f.data_len=p.length end
  if patch.sampling then
    local s=p.sampling
    if patch.sampling.periodMilliseconds~=nil then need(integer(s.periodMilliseconds) and s.periodMilliseconds>0,"invalid_period","Sampling period must be positive milliseconds");number_mirror(f,"get_cycle",s.periodMilliseconds);if f.collect_interval~=nil then number_mirror(f,"collect_interval",s.periodMilliseconds) end end
    if patch.sampling.enabled~=nil then need(type(s.enabled)=="boolean","invalid_enabled","sampling.enabled is boolean");flag_mirror(f,"is_collect",s.enabled) end
  end
  if patch.reporting then
    local r=p.reporting
    if patch.reporting.change~=nil then need(type(r.change)=="boolean","invalid_report","reporting.change is boolean");number_mirror(f,"change_report_type",r.change and 1 or 0);if f.is_change_report~=nil then flag_mirror(f,"is_change_report",r.change) end end
    if patch.reporting.cycleSeconds~=nil then need(integer(r.cycleSeconds) and r.cycleSeconds>=0 and r.cycleSeconds<=86400000,"invalid_report","Use 0..86400000 milliseconds");number_mirror(f,"cycle_report_time",r.cycleSeconds);number_mirror(f,"cycle_report_type",r.cycleSeconds>0 and 1 or 0) end
  end
end
local function inspect(req,idx,refs)
  local selected={};for _,id in ipairs(req.deviceIds or {}) do selected[key(id)]=true end
  local chosenPoints={};for _,id in ipairs(req.pointIds or {}) do chosenPoints[key(id)]=true end
  local out={ok=true,kind="hmi-device-inspection",connectionTested=false,sourceSnapshotSha256=req.sourceSnapshotSha256,devices=A(),points=A(),members=A(),references=A(),duplicates=idx.duplicates,
    coverage="Known JSON, page bindings and lexical ui:read/write/ByID/executeAction calls. Wrapped/computed APIs are not proven absent.",snapshotFileCount=#req.fileHashes}
  local all={};for id in pairs(idx.devices) do all[#all+1]=id end;table.sort(all)
  local rows=A();local relevantDevices,relevantPoints={},{}
  for _,id in ipairs(all) do
    local e=idx.devices[id];local d=e.doc
    if next(selected)==nil or selected[id] then
      local enabled,conflict=enabled_state(d)
      out.devices[#out.devices+1]={deviceId=d.deviceId,displayName=d.displayName,driverId=d.driverId,enabled=enabled,
        featureFlags=d.featureFlags,enableStateConflict=conflict,endpointIssue=endpoint_issue(d),
        path=e.file.path,sha256=e.file.sha256,pointCount=#(d.points or {}),memberCount=#(d.members or {})}
      relevantDevices[id]=true
      for _,p in ipairs(d.points or {}) do
        if next(chosenPoints)==nil or chosenPoints[key(p.pointId)] then
          relevantPoints[key(p.pointId)]=true
          local mode,raw=access(req,p)
          local change,ms=report_state(p)
          rows[#rows+1]={deviceId=d.deviceId,pointId=p.pointId,name=p.name,displayName=p.displayName,segment=p.segment,address=p.address,
            dataType=p.dataType,length=p.length,accessMode=mode or "unknown",nativeAccess=raw,
            readable=mode=="read" or mode=="readWrite",writable=mode=="write" or mode=="readWrite",change=change,cycleMs=ms,
            bitStart=bit_start((p.fields or {}).bit_start),sampling=copy(p.sampling),reporting=copy(p.reporting),hasPointScript=text((p.fields or {}).lua_str)}
        end
      end
      for _,m in ipairs(d.members or {}) do if next(chosenPoints)==nil or relevantPoints[key(m.pointId)] then out.members[#out.members+1]={deviceId=d.deviceId,memberId=m.memberId,pointId=m.pointId,name=m.name,dataType=m.dataType,status=m.status,nameLocked=m.nameLocked} end end
    end
  end
  out.totalPoints=#rows;out.offset=req.offset or 0;out.limit=req.limit or 100
  for i=out.offset+1,math.min(#rows,out.offset+out.limit) do out.points[#out.points+1]=rows[i] end
  out.pointsComplete=out.offset+#out.points>=#rows
  local returned={};for _,p in ipairs(out.points) do returned[key(p.pointId)]=true end
  local memberRows=out.members;out.members=A();out.totalSelectedMembers=#memberRows
  for _,m in ipairs(memberRows) do if returned[key(m.pointId)] or (not text(m.pointId) and next(chosenPoints)==nil) then
    if #out.members<out.limit then out.members[#out.members+1]=m else out.membersTruncated=true end
  end end
  local relevantMembers={};for _,m in ipairs(memberRows) do relevantMembers[key(m.memberId)]=true end
  local hits=A();for _,r in ipairs(refs) do
    local addressHit=r.target and relevantDevices[key(r.target.deviceId)]
    if r.kind=="lua-dynamic" then addressHit=not (r.target and r.target.deviceId) or addressHit end
    if addressHit and next(chosenPoints)~=nil then
      addressHit=false;for id in pairs(relevantPoints) do
        local e=idx.points[id];local target=point_tuple(e.device,e.point)
        if same(r.target,target) or dynamic_hit(r,target) or (r.kind=="lua-address" and location(r.target,target)) then addressHit=true end
      end
    end
    local idHit=r.id and (((r.kind=="point" or r.kind=="lua-point") and relevantPoints[key(r.id)]) or (r.kind=="device" and next(chosenPoints)==nil and relevantDevices[key(r.id)]) or (r.kind=="member" and relevantMembers[key(r.id)]))
    if addressHit or idHit then hits[#hits+1]=r end
  end
  out.referenceOffset=req.referenceOffset or 0
  out.totalReferences=#hits;for i=out.referenceOffset+1,math.min(#hits,out.referenceOffset+out.limit) do out.references[#out.references+1]=hits[i] end
  out.referencesComplete=out.referenceOffset+#out.references>=#hits
  local paths={};for _,d in ipairs(out.devices) do paths[d.path]=true end;for _,r in ipairs(out.references) do paths[r.path]=true end
  out.files=A();for _,f in ipairs(req.fileHashes) do if paths[f.path] then out.files[#out.files+1]=copy(f) end end
  if req.fields and #req.fields>0 then
    for i,p in ipairs(out.points) do local filtered={deviceId=p.deviceId,pointId=p.pointId};for _,k in ipairs(req.fields) do filtered[k]=p[k] end;out.points[i]=filtered end
  end
  return out
end
local function plan(req,idx,refs)
  local spec=req.spec;need(object(spec) and kind(spec.operations)=="array" and #spec.operations>0 and #spec.operations<=500,"invalid_spec","Use 1..500 domain operations")
  need(spec.expectedProjectSha256==req.sourceSnapshotSha256,"stale_project","Inspect the current project before planning")
  need(#idx.duplicates==0,"duplicate_point_id","Point IDs collide across the project")
  local usedPoints,usedDevices={},{};for id in pairs(idx.points) do usedPoints[id]=true end;for id in pairs(idx.devices) do usedDevices[id]=true end
  local originals=copy(req.files);local files=req.files;local changes=A();local migrations=A();local removedPoints,removedDevices={},{};local created={};local newDrafts={};local restricted={}
  local redirected,explicitWrites={},{}
  local function refresh() idx=index(files,req.devicePaths);need(#idx.duplicates==0,"duplicate_point_id","Point IDs must be globally unique") end
  local function device(id) local d=idx.devices[key(id)];need(d,"missing_device",tostring(id));return d end
  local function point(id,did) local p=idx.points[key(id)];need(p and key(p.device.deviceId)==key(did),"missing_point",tostring(id));return p end
  local function detach(op)
    local f=idx.files[op.page];need(f and f.kind=="json" and kind(f.content.widgets)=="array","missing_page",tostring(op.page))
    local w;for _,v in ipairs(f.content.widgets) do if v.widgetId==op.widgetId then w=v end end;need(w,"missing_widget",tostring(op.widgetId))
    need(op.direction=="read" or op.direction=="write" or op.direction=="both","invalid_direction","Detach uses read/write/both")
    for _,dir in ipairs({"read","write"}) do if op.direction==dir or op.direction=="both" then
      local b=w.props and w.props[dir.."Device"];if object(b) then b.enabled=false;for _,k in ipairs({"deviceId","segment","address"}) do b[k]="" end end
    end end
    if op.direction=="read" and object(w.props.writeDevice) and w.props.writeDevice.enabled and not w.props.writeDevice.useDiffAddress then fail("shared_write_requires_detach","Explicitly detach the shared write target too") end
  end
  for oi,op in ipairs(spec.operations) do
    need(object(op) and text(op.kind),"invalid_operation","Missing operation kind")
    if op.kind=="device.create" then
      local draft=req.drafts[tostring(oi)];need(draft and draft.deviceDefaults,"missing_draft","Verified typed metadata draft required")
      local id=op.deviceId or allocate(usedDevices);need(text(id) and id:match("^%d+$") and id~="0" and (not op.deviceId or not usedDevices[key(id)]),"duplicate_device_id","Invalid/existing/reserved external device ID")
      usedDevices[key(id)]=true
      local values=op.values or {};for k in pairs(values) do need(k=="connection","unsupported_device_values","Creation overrides currently accept typed connection fields only") end
      local d=copy(draft.deviceDefaults);merge(d,values);connection(d,values.connection or {});d.schemaVersion=1;d.deviceId=id;d.deviceCode=op.deviceCode or id;d.displayName=op.displayName or op.deviceCode or id
      if d.driverId=="modbus_rtu" or d.driverId=="modbus_tcp" then
        -- Match the designer's generic Modbus create path. Existing devices
        -- may have independent legacy settings and are not migrated here.
        local ext=d.driverProperties.extProperties
        local station=(values.connection or {}).stationNumber
        if station==nil then station=tonumber(ext.dev_addr) end
        need(integer(station) and station>=0 and station<=255,"invalid_connection_value","Check the Modbus station (0..255)")
        d.connection.stationNumber=station
        number_mirror(ext,"dev_addr",station)
      end
      d.location=copy(op.location or {locationId="default",displayName="Default",locationCode="default"});d.points=A();d.members=A()
      need(op.enabled==nil or type(op.enabled)=="boolean","invalid_enabled","Device enabled must be boolean")
      d.enabled=op.enabled==true;d.featureFlags=d.enabled and 1 or 0
      if d.enabled then need(not draft.readiness.requiresSemanticConfirmation,"metadata_review_required","Metadata conflicts/defaults require review before enabling")
        for _,path in ipairs(draft.readiness.requiresUserValues or {}) do local n=d;for part in path:gmatch("[^.]+") do n=type(n)=="table" and n[part] or nil end;need(n~=nil and n~="" and n~=0,"incomplete_device",path) end end
      local f={path=req.devicesDirectory.."/"..id..".json",kind="json",content=d};need(not idx.files[f.path],"path_exists",f.path)
      files[#files+1]=f;req.devicePaths[f.path]=true;req.capabilities[key(id)]=req.draftCapabilities[tostring(oi)];newDrafts[key(id)]=draft;refresh();changes[#changes+1]={kind=op.kind,deviceId=id}
    elseif op.kind=="device.update" then
      local d=device(op.deviceId).doc;need(key(d.deviceId)~="0","local_device_protected","Local device identity/configuration is not an external dev")
      for k in pairs(op.patch or {}) do need(k=="connection" or k=="displayName" or k=="deviceCode" or k=="location" or k=="enabled","unsupported_device_patch","Driver/model/identity changes need a separate capability migration: "..k) end
      local patch=op.patch or {}
      merge(d,patch);connection(d,patch.connection or {})
      if patch.enabled~=nil then
        need(type(d.enabled)=="boolean","invalid_enabled","enabled is boolean")
        local flags=d.featureFlags
        d.featureFlags=d.enabled and (integer(flags) and flags>=-2147483648 and flags<=2147483647 and flags~=0 and flags or 1) or 0
      end
      local enabled,conflict=enabled_state(d)
      need(not conflict,"device_enable_conflict",d.deviceId..": resolve enabled/featureFlags with an explicit enabled value")
      if enabled then
        local issue=endpoint_issue(d)
        need(not issue,"incomplete_device",d.deviceId..": check "..(issue or ""))
        if newDrafts[key(d.deviceId)] then need(not newDrafts[key(d.deviceId)].readiness.requiresSemanticConfirmation,"metadata_review_required","New device still requires metadata review") end
      end
      changes[#changes+1]={kind=op.kind,deviceId=d.deviceId}
    elseif op.kind=="points.add" then
      local e=device(op.deviceId);local d=e.doc;local entries=copy(op.points or A())
      if op.range then
        need(#entries==0,"invalid_range","Use explicit points or a range")
        local r=op.range;need(integer(r.count) and r.count>=1 and r.count<=1000 and text(r.startAddress) and r.startAddress:match("^%d+$") and integer(r.step) and r.step>=1,"invalid_range","Explicit decimal start, positive step and count 1..1000 required")
        for i=0,r.count-1 do
          local p=copy(r.template or {});p.address=string.format("%.0f",tonumber(r.startAddress)+i*r.step);p.name=(r.namePrefix or "point_")..tostring(i+1);p.displayName=(r.displayPrefix or r.namePrefix or "point_")..tostring(i+1);entries[#entries+1]=p
        end
      end
      need(kind(entries)=="array" and #entries>0 and #entries<=1000,"invalid_points","Use 1..1000 points")
      d.points=d.points or A();d.members=d.members or A()
      created[tostring(oi)]=A()
      -- Within a points.add group only append. Rebuild the global index once
      -- at the operation boundary, before any binding/update can consume it.
      local pointNames,memberNames={},{}
      for _,p in ipairs(d.points) do pointNames[key(p.name)]=true end
      if op.createMembers==true then
        for _,m in ipairs(d.members) do memberNames[key(m.name)]=true end
      end
      local maxPoint,maxMember
      for _,p in ipairs(entries) do
        need(object(p),"invalid_point","Point must be an object")
        local id=p.pointId
        if id then
          need(text(id) and id:match("^%d+$") and not usedPoints[key(id)],"duplicate_point_id",tostring(id))
          usedPoints[key(id)]=true
          if maxPoint then maxPoint=math.max(maxPoint,tonumber(id)) end
        else
          id,maxPoint=allocate(usedPoints,"",maxPoint)
        end
        p.pointId=id;p.displayName=p.displayName or p.name;p.description=p.description or "";p.length=p.length or 1;p.accessMode=p.accessMode or "read"
        p.fields=p.fields or {};p.fields.bit_start=bit_start(p.fields.bit_start)
        p.sampling=p.sampling or {enabled=true,periodMilliseconds=1000};p.reporting=p.reporting or {change=false,cycleSeconds=0}
        mirror(p,p);validate_point(req,d,p);check_report(req,p,p.reporting)
        need(not pointNames[key(p.name)],"duplicate_point_name",p.name)
        pointNames[key(p.name)]=true
        d.points[#d.points+1]=p
        if op.createMembers==true then
          need(d.deviceId~="0","local_members_not_persisted","Local members do not roundtrip")
          need(not memberNames[key(p.name)],"duplicate_member_name",p.name)
          memberNames[key(p.name)]=true
          local mid
          mid,maxMember=allocate(idx.members,"m.",maxMember)
          d.members[#d.members+1]={memberId=mid,name=p.name,displayName=p.displayName,pointId=id,dataType=p.dataType,status="mapped",autoGenerated=true,nameLocked=false}
        end
        changes[#changes+1]={kind=op.kind,deviceId=d.deviceId,pointId=id}
        created[tostring(oi)][#created[tostring(oi)]+1]=id
      end
      refresh()
    elseif op.kind=="points.update" then
      local selected=op.pointIds
      if op.selector then
        need(op.pointIds==nil and object(op.selector),"invalid_selector","Use IDs or one explicit selector")
        local s=op.selector;local recognized={all=true,segment=true,dataType=true,namePrefix=true}
        for k in pairs(s) do need(recognized[k],"invalid_selector",k) end
        need(s.all==true or text(s.segment) or text(s.dataType) or text(s.namePrefix),"invalid_selector","Empty selector cannot mean all")
        selected=A();for _,p in ipairs(device(op.deviceId).doc.points or {}) do
          if (not s.segment or key(s.segment)==key(p.segment)) and (not s.dataType or key(s.dataType)==key(p.dataType))
            and (not s.namePrefix or (p.name or ""):sub(1,#s.namePrefix)==s.namePrefix) then selected[#selected+1]=p.pointId end
        end
      end
      need(kind(selected)=="array" and #selected>0,"missing_point_ids","No selected stable point IDs")
      local chosen={};for _,id in ipairs(selected) do
        need(not chosen[key(id)],"duplicate_target","Repeated point ID in one update");chosen[key(id)]=true
        local e=point(id,op.deviceId);local p=e.point;local old=point_tuple(e.device,p)
        local allowed={name=true,displayName=true,description=true,segment=true,address=true,dataType=true,length=true,accessMode=true,sampling=true,reporting=true}
        for k in pairs(op.patch or {}) do need(allowed[k],"identity_protected","Use canonical point properties, not identities/raw field overwrites: "..k) end
        local patch=op.patch or {};merge(p,patch);mirror(p,patch);check_report(req,p,patch.reporting)
        if patch.accessMode and p.accessMode~="readWrite" then restricted[key(id)]=true end
        if patch.name then for _,other in ipairs(e.device.points) do if other~=p then need(key(other.name)~=key(p.name),"duplicate_point_name",p.name) end end end
        if patch.segment or patch.address or patch.dataType or patch.length or patch.accessMode then validate_point(req,e.device,p) end
        local now=point_tuple(e.device,p)
        if not same(old,now) then validate_point(req,e.device,p);migrations[#migrations+1]={old=old,new=now,pointId=id,auto=op.migrateBindings==true} end
        for _,m in ipairs(e.device.members or {}) do if key(m.pointId)==key(id) then
          m.dataType=p.dataType
          if m.autoGenerated==true and m.nameLocked~=true then m.name=p.name;m.displayName=p.displayName end
        end end
        changes[#changes+1]={kind=op.kind,pointId=id,deviceId=e.device.deviceId}
      end
    elseif op.kind=="binding.detach" then detach(op);changes[#changes+1]={kind=op.kind,page=op.page,widgetId=op.widgetId}
    elseif op.kind=="binding.set" or op.kind=="binding.batch" then
      local targets=op.kind=="binding.batch" and op.targets or A({op})
      need(kind(targets)=="array" and #targets>=1 and #targets<=1000,"invalid_binding_batch","Explicit target mappings required")
      local sourceIds=op.fromOperation and created[tostring(op.fromOperation)]
      if op.fromOperation then need(sourceIds and #sourceIds==#targets,"binding_count_mismatch","Target count must match the referenced point-add operation") end
      for ti,target in ipairs(targets) do
      local bind=copy(target);if sourceIds then bind.pointId=sourceIds[ti] end
      local e=idx.points[key(bind.pointId)];need(e,"missing_point",tostring(bind.pointId));local f=idx.files[bind.page]
      need(not bind.deviceId or key(bind.deviceId)==key(e.device.deviceId),"point_device_mismatch",tostring(bind.pointId))
      need(f and kind(f.content.widgets)=="array","missing_page",tostring(op.page));local w
      for _,v in ipairs(f.content.widgets) do if v.widgetId==bind.widgetId then need(not w,"duplicate_widget",bind.widgetId);w=v end end
      need(w,"missing_widget",tostring(bind.widgetId))
      for _,row in ipairs(f.content.bindings or {}) do
        need(key(row.controlId)~=key(bind.widgetId),"explicit_binding_requires_review",bind.widgetId)
      end
      need(bind.direction=="read" or bind.direction=="write","invalid_direction","Bind read or write explicitly")
      local caps=req.controlBindings[w.widgetType] or {};need(caps[bind.direction],"unsupported_control_binding","No reviewed "..bind.direction.." binding for "..w.widgetType)
      w.props=w.props or {};local p=w.props;local t=point_tuple(e.device,e.point);validate_point(req,e.device,e.point)
      local mode=access(req,e.point)
      if bind.direction=="write" then
        need(mode~="read","readonly_point",e.point.pointId)
        need(type(bind.useDiffAddress)=="boolean","write_mode_required","Specify write useDiffAddress")
        if not bind.useDiffAddress then
          need(mode=="readWrite" and same(tuple(p.readDevice),t) and p.readDevice.enabled==true,
               "shared_write_mismatch","Shared write requires the matching enabled read/write point")
          local id=binding_id(p.readDevice)
          need(not id or id==key(e.point.pointId),"shared_write_mismatch","Read and shared write point IDs disagree")
          explicitWrites[p]=t
        end
      else
        need(mode~="write","write_only_point",e.point.pointId)
        -- Native shared writes follow the enabled read address. Changing a
        -- display alone must never move a command to a different device.
        local write=p.writeDevice
        if write and write.enabled and not write.useDiffAddress
           and (not same(tuple(p.readDevice),t) or not p.readDevice.enabled or mode~="readWrite") then
          redirected[p]=bind.widgetId
        end
      end
      local b=p[bind.direction.."Device"] or {};need(object(b),"invalid_binding","Binding must be an object")
      binding_id(b)
      for _,aliasName in ipairs({"dev_id","device_id","area","addressType","addr","dataType"}) do need(b[aliasName]==nil,"legacy_binding_requires_review","Do not mix canonical rebinding with legacy aliases") end
      b.enabled=true;for _,k in ipairs({"deviceId","segment","address","type","length","bitStart"}) do b[k]=t[k] end
      for _,k in ipairs(point_keys) do if b[k]~=nil then b[k]=e.point.pointId end end
      if bind.direction=="write" then b.useDiffAddress=bind.useDiffAddress;if p.useDiffAddress~=nil then p.useDiffAddress=bind.useDiffAddress end
      elseif object(p.source) then p.source.type=t.type;p.source.length=t.length;p.source.bitStart=t.bitStart end
      p[bind.direction.."Device"]=b;changes[#changes+1]={kind=op.kind,page=bind.page,widgetId=bind.widgetId,pointId=e.point.pointId,direction=bind.direction}
      end
    elseif op.kind=="points.delete" then
      local d=device(op.deviceId).doc;local remove={};for _,id in ipairs(op.pointIds or {}) do local e=point(id,op.deviceId);remove[key(id)]=true;removedPoints[key(id)]={id=id,target=point_tuple(d,e.point)} end
      need(next(remove)~=nil,"missing_point_ids","Explicit point IDs required")
      local kept=A();for _,p in ipairs(d.points or {}) do if not remove[key(p.pointId)] then kept[#kept+1]=p end end;d.points=kept
      for _,m in ipairs(d.members or {}) do if remove[key(m.pointId)] then m.pointId="";m.status="missing" end end
      refresh();changes[#changes+1]={kind=op.kind,deviceId=d.deviceId,pointIds=copy(op.pointIds)}
    elseif op.kind=="device.delete" then
      local e=device(op.deviceId);need(key(e.doc.deviceId)~="0","local_device_protected","Never delete local device 0")
      removedDevices[key(e.doc.deviceId)]=true
      for _,p in ipairs(e.doc.points or {}) do removedPoints[key(p.pointId)]={id=p.pointId,target=point_tuple(e.doc,p)} end
      for i,f in ipairs(files) do if f.path==e.file.path then table.remove(files,i);break end end
      refresh();changes[#changes+1]={kind=op.kind,deviceId=op.deviceId}
    else fail("unsupported_operation",op.kind) end
  end
  for props,cid in pairs(redirected) do
    local write=props.writeDevice
    if write and write.enabled and not write.useDiffAddress then
      need(same(explicitWrites[props],tuple(props.readDevice)),"shared_write_requires_review",
           "Rebind shared read and write explicitly or detach the write: "..cid)
    end
  end
  for id,draft in pairs(newDrafts) do local e=idx.devices[id];if e and e.doc.enabled then
    local d=e.doc;need(not draft.readiness.requiresSemanticConfirmation,"metadata_review_required","New enabled device needs verified metadata")
    local issue=endpoint_issue(d)
    need(not issue,"incomplete_device",d.deviceId..": check "..(issue or ""))
    for _,path in ipairs(draft.readiness.requiresUserValues or {}) do local n=d;for part in path:gmatch("[^.]+") do n=type(n)=="table" and n[part] or nil end;need(n~=nil and n~="" and n~=0,"incomplete_device",path) end
  end end
  -- Migrate only unambiguous complete address tuples, never substring matches.
  for i,m in ipairs(migrations) do for j,n in ipairs(migrations) do if i~=j then
    need(m.pointId~=n.pointId and not same(m.new,n.old),"migration_chain_requires_review","Do not cascade address swaps/chained changes in one plan")
  end end end
  for _,m in ipairs(migrations) do
    local owners=0;for _,e in pairs(index(originals,req.devicePaths).points) do if same(point_tuple(e.device,e.point),m.old) then owners=owners+1 end end
    local currentRefs=references(files,req.devicePaths,req.scripts)
    local simulationMoved=false
    for _,r in ipairs(currentRefs) do
      if dynamic_hit(r,m.old) then fail("unresolved_lua_reference","Dynamic address reference requires review: "..ref_path(r)) end
      local simulation=r.path=="simulation.json" and r.kind=="address" and #r.jsonPath==2 and r.jsonPath[1]=="simulations"
      if simulation and location(r.target,m.new) and not location(r.target,m.old) then
        fail("simulation_requires_review","Destination already has a simulation record: "..ref_path(r))
      end
      if (r.kind=="address" or r.kind=="page-address" or r.kind=="lua-address") and location(r.target,m.old) then
        need(same(r.target,m.old) and m.auto and owners==1 and r.kind~="lua-address","address_migration_required","Explicit complete-tuple resolution required: "..ref_path(r))
        local file=idx.files[r.path];local n=getnode(file.content,r.jsonPath)
        if r.kind=="page-address" then
          local page=file.pageBindings[tostring(r.jsonPath[2])]
          n.variableId=page_variable(page.sourceKind,m.new)
          page.target=copy(m.new)
        else
          local id=binding_id(n)
          need(not id or id==key(m.pointId),"point_id_conflict","Point ID and migrated address disagree: "..r.path)
          need(r.target.keys.deviceId=="deviceId" and r.target.keys.segment=="segment" and r.target.keys.address=="address" and (simulation or n.dataType==nil),"legacy_binding_requires_review","Review legacy address aliases before migrating: "..r.path)
          if simulation then
            -- Native simulation records use dataType and have type-specific ranges.
            need(not simulationMoved and n.type==nil and text(n.dataType) and m.old.type==m.new.type and m.old.length==m.new.length
                 and m.old.bitStart==m.new.bitStart,"simulation_requires_review","Review duplicate or changed simulation layout: "..ref_path(r))
            simulationMoved=true
          else
            n.type=m.new.type;n.length=m.new.length;n.bitStart=m.new.bitStart
          end
          for _,k in ipairs({"deviceId","segment","address"}) do n[r.target.keys[k]]=m.new[k] end
          if r.jsonPath[#r.jsonPath]=="readDevice" then local parent=copy(r.jsonPath);table.remove(parent);local p=getnode(file.content,parent);if object(p.source) then p.source.type=m.new.type;p.source.length=m.new.length;p.source.bitStart=m.new.bitStart end end
        end
      end
    end
  end
  local blockers=A()
  for _,r in ipairs(references(files,req.devicePaths,req.scripts)) do
    local hit=(r.id and (((r.kind=="point" or r.kind=="lua-point") and removedPoints[key(r.id)]) or (r.kind=="device" and removedDevices[key(r.id)]))) or (r.target and removedDevices[key(r.target.deviceId)])
    if r.target then for _,p in pairs(removedPoints) do if location(r.target,p.target) then hit=true end end end
    if r.kind=="lua-dynamic" then
      if next(removedDevices) and not (r.target and r.target.deviceId) then hit=true end
      for _,p in pairs(removedPoints) do if dynamic_hit(r,p.target) then hit=true end end
    end
    if hit then blockers[#blockers+1]=r end
  end
  need(#blockers==0,"referenced_object","Deletion has unresolved references: "..core.encode(blockers))
  for id in pairs(restricted) do local e=idx.points[id];if e and e.point.accessMode~="readWrite" then
    for _,r in ipairs(references(files,req.devicePaths,req.scripts)) do
      local hit=(r.id and key(r.id)==id and (r.kind=="point" or r.kind=="lua-point")) or location(r.target,point_tuple(e.device,e.point))
      if dynamic_hit(r,point_tuple(e.device,e.point)) then fail("access_reference_requires_review","Dynamic Lua needs access-mode review: "..ref_path(r)) end
      if hit then
        local leaf=r.jsonPath and r.jsonPath[#r.jsonPath]
        local direction=(r.kind=="page-address" or r.method=="read" or r.method=="readByID" or leaf=="readDevice") and "read" or (r.method=="executeAction" or r.method=="write" or r.method=="writeByID" or leaf=="writeDevice") and "write" or nil
        need(direction==e.point.accessMode,"access_reference_requires_review","Existing consumer conflicts with restricted point access: "..r.path)
      end
    end
  end end
  -- Index changed spans only. Validate every other point in each affected
  -- segment once, without comparing untouched aliases with one another.
  local oldIndex=index(originals,req.devicePaths)
  local touched,changed={},{}
  local function check_span(e,slots,insert)
    local a,span,bs,bl=validate_point(req,e.device,e.point)
    local row=insert and {address=a,start=bs,length=bl,id=e.point.pointId}
    for word=a,a+span-1 do
      local bucket=slots[word]
      if bucket then
        for _,other in ipairs(bucket) do
          local disjoint=bs>=0 and other.start>=0 and a==other.address
            and (bs+bl<=other.start or other.start+other.length<=bs)
          need(disjoint,"address_overlap","New/changed point overlaps "..(insert and other.id or e.point.pointId))
        end
      end
      if insert then
        if not bucket then bucket={};slots[word]=bucket end
        bucket[#bucket+1]=row
      end
    end
  end
  for id,e in pairs(idx.points) do
    local old=oldIndex.points[id]
    if not old or not same(point_tuple(old.device,old.point),point_tuple(e.device,e.point)) then
      local dk,sk=key(e.device.deviceId),key(e.point.segment)
      touched[dk]=touched[dk] or {}
      touched[dk][sk]=touched[dk][sk] or {}
      check_span(e,touched[dk][sk],true)
      changed[id]=true
    end
  end
  if next(touched) then
    for id,e in pairs(idx.points) do
      local deviceSlots=touched[key(e.device.deviceId)]
      local slots=deviceSlots and deviceSlots[key(e.point.segment)]
      if slots and not changed[id] then check_span(e,slots,false) end
    end
  end
  local out={ok=true,kind="hmi-device-plan-v1",files=A(),changes=changes,sourceSnapshotSha256=req.sourceSnapshotSha256,
    coverage="Known JSON and lexical explicit Lua calls; no dynamic Lua rewriting, driver/model migration or communication proof.",automaticExecution=false}
  local before={};for _,f in ipairs(originals) do before[f.path]=f end
  for _,f in ipairs(files) do local old=before[f.path]
    if not old or not equal(old.content,f.content) then out.files[#out.files+1]={path=f.path,kind=f.kind,operation=old and "update" or "create",expectedSha256=old and old.sha256 or core.null,content=core.encode(f.content).."\n"} end
    before[f.path]=nil
  end
  for _,f in pairs(before) do out.files[#out.files+1]={path=f.path,kind=f.kind,operation="delete",expectedSha256=f.sha256} end
  need(#out.files>0 and #out.files<=32,"invalid_file_count","Plan must change 1..32 native files")
  table.sort(out.files,function(a,b)return a.path<b.path end);return out
end
return function(req)
  local files=copy(req.files);req.files=files
  local idx=index(files,req.devicePaths);local refs=references(files,req.devicePaths,req.scripts)
  if req.command=="device-inspect" then return inspect(req,idx,refs) end
  return plan(req,idx,refs)
end
