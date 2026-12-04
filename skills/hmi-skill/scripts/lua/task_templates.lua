-- Returned snippets are source text, never executed by this tool.
local core = ...
local function string_param(p,key)
  if type(p[key])~="string" or p[key]=="" then core.fail("missing_parameter","Required string: "..key) end
  return p[key]
end
local function identifier(s)
  if not s:match("^[%a_][%w_]*$") then core.fail("invalid_callback","Callback must be a Lua identifier") end
  return s
end
local function q(s) return string.format("%q",s) end
local definitions={
  ["write-number"]={required=core.array({"buttonId","inputId","feedbackId","deviceId","segment","address","dataType","integer","language"}),
    purpose="Read a numeric input, validate, write once, read back; no automatic retries."},
  ["navigate-page"]={required=core.array({"buttonId","targetPageId","feedbackId","language"}),
    purpose="Request native replace navigation; actual target-page observation is still required."},
  ["refresh-number"]={required=core.array({"functionName","labelId","deviceId","segment","address","dataType"}),
    purpose="Read and format a number without converting missing data into zero."},
  ["cycle-picture-state"]={required=core.array({"buttonId","pictureId","feedbackId","values","language"}),
    purpose="Cycle exact existing picture state values with ui:get/ui:set, preserving the full image preset; no JSON object API or PLC write."},
}
return function(req)
  local name,p=req.name,req.params
  local def=definitions[name]
  if not def then core.fail("unknown_template","Available: write-number, navigate-page, refresh-number, cycle-picture-state") end
  if p==nil or p==core.null then return {ok=true,name=name,definition=def} end
  for _,key in ipairs(def.required) do
    if key~="integer" and key~="values" then string_param(p,key) end
  end
  local source,fn,hooks
  local messages={}
  if p.language then
    if p.language:match("^zh") then
      messages={invalid="请输入量程内的有效数值",writeFailed="写入未确认，停止重试：",readFailed="写入已发出，读回未确认：",success="应用成功，读回一致",navigationFailed="页面切换未接受：",stateUnknown="当前图片状态不在选定组内",stateFailed="图片状态更新未确认",stateConfirmed="图片状态："}
    elseif p.language:match("^en") then
      messages={invalid="Enter a valid number within range",writeFailed="Write unconfirmed; do not retry: ",readFailed="Write sent; readback unconfirmed: ",success="Applied; readback matches",navigationFailed="Navigation not accepted: ",stateUnknown="Current image state is outside the selected group",stateFailed="Image state update unconfirmed",stateConfirmed="Image state: "}
    elseif not p.messages then core.fail("translated_messages_required","Supply messages for the current designer language") end
  end
  if p.messages then
    if type(p.messages)~="table" then core.fail("invalid_parameter","messages must be an object") end
    for key,value in pairs(p.messages) do
      if type(value)~="string" then core.fail("invalid_parameter","messages values must be strings") end
      messages[key]=value
    end
  end
  local function message(key) return q(string_param(messages,key)) end
  if name=="write-number" then
    if type(p.integer)~="boolean" then core.fail("missing_parameter","integer must explicitly match the point type") end
    for _,key in ipairs({"min","max","tolerance"}) do
      if p[key]~=nil and type(p[key])~="number" then core.fail("invalid_parameter",key.." must be numeric") end
    end
    if p.min and p.max and p.min>p.max then core.fail("invalid_parameter","min exceeds max") end
    if p.tolerance and p.tolerance<0 then core.fail("invalid_parameter","tolerance must be nonnegative") end
    fn=identifier("onClick"..p.buttonId)
    source=string.format([=[function %s()
  local value = tonumber(ui:get(%s))
  if value == nil or value ~= value or value == math.huge or value == -math.huge%s%s%s then
    ui:set(%s, %s)
    return false
  end
  local written = ui:write(%s, %s, %s, tostring(value), %s, 1)
  local writeError = ui:luaError()
  if not written then
    ui:set(%s, %s .. tostring(writeError))
    return false
  end
  local actual = tonumber(ui:read(%s, %s, %s, %s, 1))
  local readError = ui:luaError()
  if actual == nil or actual ~= actual or actual == math.huge or actual == -math.huge or math.abs(actual - value) > %s then
    ui:set(%s, %s .. tostring(readError))
    return false
  end
  ui:set(%s, %s)
  return true
end
]=],fn,q(p.inputId),p.integer and " or value % 1 ~= 0" or "",
      p.min and " or value < "..tostring(p.min) or "",p.max and " or value > "..tostring(p.max) or "",
      q(p.feedbackId),message("invalid"),q(p.deviceId),q(p.segment),q(p.address),q(p.dataType),q(p.feedbackId),message("writeFailed"),
      q(p.deviceId),q(p.segment),q(p.address),q(p.dataType),tostring(p.tolerance or 0),q(p.feedbackId),message("readFailed"),q(p.feedbackId),message("success"))
  elseif name=="navigate-page" then
    fn=identifier("onClick"..p.buttonId)
    source=string.format([=[function %s()
  local accepted = ui:executeAction("page.navigate", {target=%s, navigationMode="replace"})
  local reason = ui:luaError()
  if not accepted then ui:set(%s, %s .. tostring(reason)) end
  return accepted -- accepted may mean queued; verify the actual target page.
end
]=],fn,q(p.targetPageId),q(p.feedbackId),message("navigationFailed"))
  elseif name=="cycle-picture-state" then
    if core.kind(p.values)~="array" or #p.values<2 or #p.values>32 then core.fail("invalid_parameter","values requires 2..32 exact existing state strings; never invent or truncate a group") end
    local seen,values={},{}
    for _,value in ipairs(p.values) do
      if type(value)~="string" or value=="" or seen[value] then core.fail("invalid_parameter","State strings must be nonempty and distinct") end
      for _,suffix in ipairs({".png",".jpg",".jpeg",".bmp",".gif",".svg",".webp"}) do
        if value:lower():sub(-#suffix)==suffix then core.fail("invalid_parameter","Supply state values, not image filenames") end
      end
      seen[value]=true;values[#values+1]=q(value)
    end
    fn=identifier("onClick"..p.buttonId)
    source=string.format([=[function %s()
  local states = {%s} -- Exact values from the complete selected preset.
  local current = ui:get(%s)
  local index = nil
  for i, state in ipairs(states) do if state == current then index = i; break end end
  if index == nil then ui:set(%s, %s); return false end
  local target = states[index %% #states + 1]
  local accepted = ui:set(%s, target)
  if not accepted or ui:get(%s) ~= target then
    ui:set(%s, %s)
    return false
  end
  ui:set(%s, %s .. target)
  return true -- Value readback only; inspect the actual rendered state.
end
]=],fn,table.concat(values,","),q(p.pictureId),q(p.feedbackId),message("stateUnknown"),q(p.pictureId),q(p.pictureId),
      q(p.feedbackId),message("stateFailed"),q(p.feedbackId),message("stateConfirmed"))
  else
    fn=identifier(p.functionName)
    local precision=p.precision or 2
    if type(precision)~="number" or precision%1~=0 or precision<0 or precision>9 then core.fail("invalid_parameter","precision must be 0..9") end
    if p.unit~=nil and type(p.unit)~="string" then core.fail("invalid_parameter","unit must be a string") end
    source=string.format([=[function %s()
  local raw = ui:read(%s, %s, %s, %s, 1)
  local reason = ui:luaError()
  local value = tonumber(raw)
  if value == nil or value ~= value or value == math.huge or value == -math.huge then
    ui:set(%s, "--")
    return false, reason
  end
  ui:set(%s, string.format(%s, value) .. %s)
  return true
end
]=],fn,q(p.deviceId),q(p.segment),q(p.address),q(p.dataType),q(p.labelId),q(p.labelId),
      q("%."..precision.."f"),q(p.unit and " "..p.unit or ""))
    hooks={init=fn.."()",userTimer=fn.."()"}
  end
  local compiled,why=loadstring(source,"@template-"..name)
  if not compiled then core.fail("template_syntax_invalid",tostring(why)) end
  return {ok=true,name=name,entryFunction=fn,lua=source,lifecycleCalls=hooks,
    integration="Use the paired page Lua. Inspect existing explicit events/handlers and merge, never overwrite or double-bind. Lifecycle calls are additions, not replacements.",
    validation="Source syntax only; UI, native APIs, I/O and persistence are not executed or certified by template generation."}
end
