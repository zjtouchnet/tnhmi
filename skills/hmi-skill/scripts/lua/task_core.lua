-- Pure Lua 5.1 task logic. No filesystem, process, model, PLC or UI execution.
local M = {}
local array_mt, bigint_mt = {}, {}
M.null = {}
function M.array(t) return setmetatable(t or {}, array_mt) end
function M.bigint(s) return setmetatable({digits=s}, bigint_mt) end
local function kind(v)
  if v == M.null then return "null" end
  if type(v) ~= "table" then return type(v) end
  if getmetatable(v) == array_mt then return "array" end
  if getmetatable(v) == bigint_mt then return "number" end
  return "object"
end
M.kind = kind
function M.fail(code, message, details) error({code=code,message=message,details=details},0) end
local function copy(v)
  if type(v) ~= "table" or v == M.null then return v end
  if getmetatable(v)==bigint_mt then return M.bigint(v.digits) end
  local out = {}; for k,x in pairs(v) do out[k]=copy(x) end
  return setmetatable(out,getmetatable(v))
end
local function equal(a,b)
  if kind(a)~=kind(b) then return false end
  if a==M.null or b==M.null then return a==b end
  if type(a)~="table" then return a==b end
  if getmetatable(a)==bigint_mt or getmetatable(b)==bigint_mt then
    return getmetatable(a)==getmetatable(b) and a.digits==b.digits
  end
  for k,v in pairs(a) do if not equal(v,b[k]) then return false end end
  for k in pairs(b) do if a[k]==nil then return false end end
  return true
end
M.copy, M.equal = copy, equal
local function quote(s)
  return '"'..s:gsub('[%z\1-\31\\"]',function(c)
    if c=='"' then return '\\"' elseif c=='\\' then return '\\\\' end
    return string.format('\\u%04x',c:byte())
  end)..'"'
end
function M.encode(v)
  local k=kind(v)
  if k=="null" then return "null" end
  if k=="string" then return quote(v) end
  if k=="boolean" then return tostring(v) end
  if k=="number" then
    if type(v)=="table" then return v.digits end
    if v~=v or v==math.huge or v==-math.huge then M.fail("non_json_number","Non-finite JSON number") end
    return string.format("%.17g",v)
  end
  if k=="array" then
    local out={}; for i=1,#v do out[i]=M.encode(v[i]) end
    return "["..table.concat(out,",").."]"
  end
  if k=="object" then
    local keys,out={},{}; for key in pairs(v) do
      if type(key)~="string" then M.fail("invalid_object_key","JSON object keys must be strings") end
      keys[#keys+1]=key
    end
    table.sort(keys); for _,key in ipairs(keys) do out[#out+1]=quote(key)..":"..M.encode(v[key]) end
    return "{"..table.concat(out,",").."}"
  end
  M.fail("not_json","Cannot serialize "..k)
end
local function prefix(text,limit)
  if #text<=limit then return text,false end
  local n=limit
  while n>0 and text:byte(n+1)>=128 and text:byte(n+1)<192 do n=n-1 end
  return text:sub(1,n),true
end
local function names(t)
  local out=M.array(); for k in pairs(t or {}) do out[#out+1]=tostring(k) end
  table.sort(out); return out
end
local function identity(key)
  local s=tostring(key):lower()
  return s=="id" or s=="ui_code" or s=="projectid" or s=="homepageid"
    or s:match("_id$") or tostring(key):match("Id$") or tostring(key):match("ID$") or s:match("_code$")
end
local function validate_ids(doc)
  for _,spec in ipairs({{"widgets","widgetId"},{"points","pointId"}}) do
    local entries=doc[spec[1]]
    if entries~=nil and kind(entries)=="array" then
      local seen={}; for _,item in ipairs(entries) do
        local id=type(item)=="table" and item[spec[2]]
        if id~=nil then
          if seen[tostring(id)] then M.fail("duplicate_id","Duplicate "..spec[2]..": "..tostring(id)) end
          seen[tostring(id)]=true
        end
      end
    end
  end
end
local function binding_info(binding)
  if kind(binding)~="object" then return nil end
  local out={keys=names(binding)}
  for _,key in ipairs({"enabled","deviceId","device_id","dev_id","area","segment","addressType","address","addr","dataType","pointId","point_id","length"}) do
    if binding[key]~=nil and kind(binding[key])~="array" and kind(binding[key])~="object" then out[key]=binding[key] end
  end
  return out
end
function M.summary(req)
  local result={ok=true,kind="hmi-project-summary",manifest=req.manifest,pages=M.array(),devices=M.array(),
    files=M.array(),scope="Selected source files only; callback names are lexical candidates, not runtime proof."}
  local parent_links={}
  for _,file in ipairs(req.files) do
    result.files[#result.files+1]={path=file.path,sha256=file.sha256,kind=file.kind}
    if file.path==req.manifest then
      local p=file.content
      result.project={projectId=p.projectId,displayName=p.displayName or p.name,homePageId=p.homePageId,paths=p.paths}
    elseif file.kind=="json" and type(file.content.widgets)=="table" then
      local page=file.content; local p={path=file.path,ui_code=page.ui_code,displayName=page.displayName,
        pageWidth=page.pageWidth,pageHeight=page.pageHeight,widgetCount=#page.widgets,controls=M.array(),
        lifecycle=copy(page.lifecycle or {}),callbackCandidates=M.array()}
      -- Encoded scripts may be long; report switches/interval, not Base64 bodies.
      for key in pairs(p.lifecycle) do if key:match("Base64$") then p.lifecycle[key]=nil end end
      for i,w in ipairs(page.widgets) do
        local props=w.props or {}; local c={widgetId=w.widgetId,widgetType=w.widgetType,displayName=w.displayName,
          x=w.x,y=w.y,width=w.width,height=w.height,visible=w.visible,enabled=w.enabled,
          propertyKeys=names(props),readDevice=binding_info(props.readDevice),writeDevice=binding_info(props.writeDevice)}
        -- Do not expose initial input values, credentials or arbitrary scripts.
        if (w.widgetType=="label" or w.widgetType=="button" or w.widgetType=="function_key") and type(props.text)=="string" then
          c.text,c.textTruncated=prefix(props.text,160)
        end
        if w.widgetType=="tab" and kind(props.value)=="array" then
          c.childPages=M.array(); for _,child in ipairs(props.value) do
            if type(child)=="table" and type(child.id)=="string" then
              c.childPages[#c.childPages+1]=child.id
              parent_links[child.id]=parent_links[child.id] or M.array()
              table.insert(parent_links[child.id],{pageId=page.ui_code,widgetId=w.widgetId})
            end
          end
        end
        if i<=(req.limitControls or 40) then p.controls[#p.controls+1]=c else p.controlsTruncated=true end
      end
      result.pages[#result.pages+1]=p
    elseif file.kind=="json" and req.devicePaths and req.devicePaths[file.path] then
      local d=file.content
      result.devices[#result.devices+1]={path=file.path,id=d.id or d.deviceId,name=d.name or d.displayName,
        enabled=d.enabled,driverId=d.driverId,interfaceId=d.interfaceId,driver=d.driver or d.protocol,
        pointCount=kind(d.points)=="array" and #d.points or nil,keys=names(d)}
    end
  end
  for _,page in ipairs(result.pages) do
    page.parentHosts=parent_links[page.ui_code] or M.array()
    local pair=page.path:gsub("%.tui$",".lua")
    for _,file in ipairs(req.files) do if file.path==pair and file.kind=="lua" then
      for line in (file.content.."\n"):gmatch("([^\n]*)\n") do
        local fn=line:match("^%s*function%s+([%a_][%w_]*)%s*%(")
        if fn and #page.callbackCandidates<100 then page.callbackCandidates[#page.callbackCandidates+1]=fn
        elseif fn then page.callbacksTruncated=true end
      end
    end end
  end
  return result
end
local function parent_at(doc,path)
  if kind(path)~="array" or #path==0 then M.fail("invalid_path","Use nonempty literal path components") end
  local node=doc
  for i=1,#path-1 do
    local key=path[i]
    if kind(node)=="array" then
      if type(key)~="number" or key<0 or key%1~=0 or key>=#node then M.fail("invalid_path","Array index is out of range") end
      key=key+1
    elseif kind(node)~="object" or type(key)~="string" then M.fail("invalid_path","Wrong path component type") end
    node=node[key]; if node==nil then M.fail("missing_path","Path parent is absent") end
  end
  local key=path[#path]
  if kind(node)=="array" then
    if type(key)~="number" or key<0 or key%1~=0 or key>=#node then M.fail("invalid_path","Array index is out of range") end
    key=key+1
  elseif kind(node)~="object" or type(key)~="string" then M.fail("invalid_path","Wrong leaf type") end
  return node,key
end
function M.plan(req)
  if kind(req.spec)~="object" or kind(req.spec.files)~="array" then M.fail("invalid_spec","Spec requires a files array") end
  local by_path,seen={},{}; for _,f in ipairs(req.files) do by_path[f.path]=f end
  local out={ok=true,kind="hmi-batch-plan-v1",files=M.array(),automaticExecution=false}
  for _,edit in ipairs(req.spec.files or {}) do
    if kind(edit)~="object" or type(edit.path)~="string" then M.fail("invalid_spec","Each file entry requires a path") end
    if seen[edit.path] then M.fail("duplicate_file","Merge edits for one file into a single entry") end
    seen[edit.path]=true
    local file=by_path[edit.path]; if not file then M.fail("file_not_loaded","Target not in the selected source snapshot") end
    if edit.expectedSha256~=file.sha256 then M.fail("stale_source","Source hash differs",{path=edit.path}) end
    local content=copy(file.content); local operations=M.array()
    if file.kind=="json" then
      if kind(content)~="object" then M.fail("invalid_native_json","Native document root must be an object") end
      validate_ids(content)
      if kind(edit.changes)~="array" or #edit.changes<1 then M.fail("empty_changes","JSON entry requires changes") end
      local paths={}
      for _,change in ipairs(edit.changes) do
        if kind(change)~="object" then M.fail("invalid_change","Change must be an object") end
        if change.op~=nil and change.op~="set" then M.fail("unsupported_operation","Only explicit scalar set is supported here") end
        local path_key=M.encode(change.path)
        if paths[path_key] then M.fail("duplicate_path","Merge repeated changes to the same property") end
        paths[path_key]=true
        local node,key=parent_at(content,change.path)
        if identity(key) then M.fail("identity_protected","Identity changes need an explicit reference-aware operation") end
        local old=node[key]
        if change.expectAbsent==true then
          if old~=nil then M.fail("old_value_mismatch","Expected an absent property") end
        elseif change.expected==nil or not equal(old,change.expected) then M.fail("old_value_mismatch","Expected value differs") end
        if change.value==nil then M.fail("missing_value","A replacement value is required") end
        if kind(old)=="array" or kind(old)=="object" or kind(change.value)=="array" or kind(change.value)=="object" then
          M.fail("container_replacement_blocked","Use page_builder for complete widgets/presets; this operation preserves container fields")
        end
        if old~=nil and kind(old)~=kind(change.value) then M.fail("type_change_blocked","Preserve the native scalar type") end
        node[key]=copy(change.value)
        operations[#operations+1]={op="set",path=copy(change.path),valueType=kind(change.value)}
      end
      validate_ids(content); content=M.encode(content).."\n"
    elseif file.kind=="lua" then
      if edit.replacements~=nil and kind(edit.replacements)~="array" then M.fail("invalid_lua_patch","replacements must be an array") end
      if #(edit.replacements or {})==0 and edit.append==nil then M.fail("empty_changes","Lua entry requires exact replacements or a guarded append") end
      for _,change in ipairs(edit.replacements or {}) do
        if type(change.old)~="string" or #change.old==0 or #change.old>8192 or type(change.new)~="string" then
          M.fail("invalid_lua_patch","Use a nonempty unique old fragment of at most 8192 bytes")
        end
        local first,last=content:find(change.old,1,true)
        if not first or content:find(change.old,last+1,true) then M.fail("ambiguous_lua_patch","Old Lua fragment must occur exactly once") end
        content=content:sub(1,first-1)..change.new..content:sub(last+1)
        operations[#operations+1]={op="replace_exact",oldBytes=#change.old,newBytes=#change.new}
      end
      if edit.append~=nil then
        if type(edit.append)~="string" or #edit.append==0 or #edit.append>32768 or kind(edit.functionsAbsent)~="array" or #edit.functionsAbsent==0 then
          M.fail("invalid_lua_append","Append requires source and explicit functionsAbsent guards")
        end
        for _,name in ipairs(edit.functionsAbsent) do
          if type(name)~="string" or not name:match("^[%a_][%w_]*$") then M.fail("invalid_callback","Invalid guarded function name") end
          local pattern="function%s+"..name.."%s*%("
          if content:find(pattern) or ("\n"..content):find("[%W]"..name.."%s*=") then
            M.fail("callback_exists","Existing handler/assignment retained: "..name)
          end
          if not edit.append:find(pattern) then M.fail("missing_callback","Append does not define guarded function: "..name) end
        end
        content=content.."\n"..edit.append
        operations[#operations+1]={op="append_guarded",functions=copy(edit.functionsAbsent)}
      end
      local fn,why=loadstring(content,"@"..file.path)
      if not fn then M.fail("lua_syntax_invalid",tostring(why)) end
    else M.fail("unsupported_file_kind","Only native JSON and paired Lua edits are supported") end
    out.files[#out.files+1]={path=file.path,expectedSha256=file.sha256,content=content,kind=file.kind,operations=operations}
  end
  if #out.files==0 then M.fail("empty_plan","At least one selected file edit is required") end
  return out
end
function M.recovery(req)
  local receipt=req.receipt or {}; local steps=(receipt.verification or {}).steps or {}
  local out={ok=true,kind="hmi-recovery-summary",automaticReplay=false,steps=M.array(),evidence="Supplied receipt; no independent runtime authentication"}
  if receipt.kind=="hmi-batch-recovery-v1" then
    out.fileRecovery={retained=copy(receipt.retained or M.array()),restored=copy(receipt.restored or M.array()),
      originalsInReceipt=true,error=copy(receipt.error)}
  elseif receipt.kind=="hmi-batch-commit" then
    out.fileCommit={files=copy(receipt.files or M.array()),runtimeVerified=false}
  end
  for i,s in ipairs(steps) do
    local status="unverified"
    if s.outcome=="passed" then status="observed_passed"
    elseif s.commandId or (s.events and (s.events.pressDispatched==true or (tonumber(s.events.keyEventsDispatched) or 0)>0)) then status="delivered_do_not_replay"
    elseif s.code=="masked_text_expectation" or s.code=="native_gesture_required" then status="rejected_before_dispatch"
    else status="uncertain_read_status_first" end
    out.steps[#out.steps+1]={index=i,pageId=s.pageId,widgetId=s.widgetId,outcome=s.outcome,code=s.code,status=status}
  end
  out.nextAction="Keep prior failures; read current state, continue only unexecuted steps, never automatically replay delivered/uncertain work."
  return out
end
function M.run(req)
  local ok,result=pcall(function()
    if req.command=="summary" then return M.summary(req)
    elseif req.command=="device-inspect" or req.command=="device-plan" then return M.devices(req)
    elseif req.command=="plan" then return M.plan(req)
    elseif req.command=="template" then return M.templates(req)
    elseif req.command=="recovery" then return M.recovery(req)
    else M.fail("unknown_command","Unknown skill task command") end
  end)
  if ok then result.luaVersion=_VERSION; return result end
  local err=type(result)=="table" and result or {code="lua_task_error",message=tostring(result)}
  return {ok=false,error=err,automaticReplay=false,luaVersion=_VERSION}
end
return M
