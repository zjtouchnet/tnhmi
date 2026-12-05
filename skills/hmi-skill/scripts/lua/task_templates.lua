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
local function finite(value)
  return type(value)=="number" and value==value and value~=math.huge and value~=-math.huge
end
local function array_param(value,min,max,message)
  if core.kind(value)~="array" or #value<min or #value>max then
    core.fail("invalid_parameter",message)
  end
end
local function literal_array(values)
  local literal={}
  for i,value in ipairs(values) do literal[i]=q(value) end
  return "{"..table.concat(literal,",").."}"
end

local definitions={
  ["write-number"]={required=core.array({"buttonId","inputId","feedbackId","deviceId","segment","address","dataType","integer","language"}),
    purpose="Read a numeric input, validate, write once, read back; no automatic retries."},
  ["navigate-page"]={required=core.array({"buttonId","targetPageId","feedbackId","language"}),
    purpose="Request native replace navigation; actual target-page observation is still required."},
  ["refresh-number"]={required=core.array({"functionName","labelId","deviceId","segment","address","dataType"}),
    purpose="Read and format a number without converting missing data into zero."},
  ["cycle-picture-state"]={required=core.array({"buttonId","pictureId","feedbackId","values","language"}),
    purpose="Cycle exact existing picture state values with ui:get/ui:set, preserving the full image preset; no JSON object API or PLC write."},
  ["refresh-picture-value"]={required=core.array({"functionName","pictureId","pointId"}),
    optional=core.array({"buttonId","factor","offset","min","max"}),
    purpose="Read one saved numeric point and refresh the value of a verified single SVG instance."},
  ["refresh-picture-table"]={required=core.array({"functionName","pictureId","columns","rows"}),
    optional=core.array({"buttonId"}),
    purpose="Map table labels and independent saved numeric points to CSelectHelp and apply once to a verified SVG chart.",
    rowForms=core.array({"{label,values:[constant numeric cells]}","{label,pointIds:[saved point IDs]}"}),
    columnContract="First column label, followed by 1..13 numeric columns. Only for chart families that accept this layout."},
}

local function picture_value_source(p,fn)
  for _,key in ipairs({"factor","offset","min","max"}) do
    if p[key]~=nil and not finite(p[key]) then core.fail("invalid_parameter",key.." must be a finite number") end
  end
  if p.min and p.max and p.min>p.max then core.fail("invalid_parameter","min exceeds max") end
  return string.format([=[function %s()
  local raw = ui:readByID(%s)
  local reason = ui:luaError()
  if reason and reason ~= "" then return false, reason end
  local value = tonumber(raw)
  if value == nil then return false, "missing_picture_value" end
  value = value * %s + %s
  if value ~= value or value == math.huge or value == -math.huge%s%s then
    return false, "invalid_picture_value"
  end
  if not ui:set(%s, tostring(value)) then return false, "picture_value_rejected" end
  return true
end
]=],fn,q(p.pointId),tostring(p.factor or 1),tostring(p.offset or 0),
    p.min and " or value < "..tostring(p.min) or "",
    p.max and " or value > "..tostring(p.max) or "",q(p.pictureId))
end

local function picture_table_source(p,fn)
  array_param(p.columns,2,14,"columns requires label plus 1..13 numeric columns")
  array_param(p.rows,1,256,"rows requires 1..256 rows supported by the chosen chart")
  if p.columns[1]~="label" then core.fail("invalid_parameter","This chart template requires label as its first column") end
  local names={}
  for _,col in ipairs(p.columns) do
    if type(col)~="string" or not col:match("%S") or col:match("[,%c]") or col:match("^%s") or col:match("%s$") or names[col] then
      core.fail("invalid_parameter","Column names must be unique, nonblank and free of commas, control characters and surrounding spaces")
    end
    names[col]=true
  end
  local specs={}
  for i,row in ipairs(p.rows) do
    if core.kind(row)~="object" or (row.values==nil)==(row.pointIds==nil) then
      core.fail("invalid_parameter","Each row requires a label and exactly one of values or pointIds")
    end
    local label=string_param(row,"label")
    for key in pairs(row) do
      if key~="label" and key~="values" and key~="pointIds" then core.fail("invalid_parameter","Unknown row field: "..key) end
    end
    local source=row.values or row.pointIds
    array_param(source,#p.columns-1,#p.columns-1,"Row width must match the numeric column count")
    local cells={}
    for col,cell in ipairs(source) do
      if row.pointIds then
        if type(cell)~="string" or not cell:match("%S") or cell:match("%c") then
          core.fail("invalid_parameter","Point IDs must be saved nonempty strings")
        end
        cells[col]=cell
      else
        if not finite(cell) then core.fail("invalid_parameter","Constant cells must be finite JSON numbers") end
        cells[col]=tostring(cell)
      end
    end
    specs[i]="    {label="..q(label)..","..(row.pointIds and "points=" or "values=")..literal_array(cells).."}"
  end
  return string.format([=[function %s()
  local rows = {
%s
  }
  local help = CSelectHelp:new_local()
  help:addFieldMult(%s)
  local received = {}
  for _, row in ipairs(rows) do
    local cells = {row.label}
    for col, spec in ipairs(row.points or row.values) do
      local cell = spec
      if row.points then
        cell = received[spec]
        if cell == nil then
          local raw = ui:readByID(spec)
          local reason = ui:luaError()
          if reason and reason ~= "" then return false, reason end
          local number = tonumber(raw)
          if number == nil or number ~= number or number == math.huge or number == -math.huge then
            return false, "missing_chart_value:" .. spec
          end
          cell = tostring(number)
          received[spec] = cell
        end
      end
      cells[col + 1] = cell
    end
    help:addStringLine%d(unpack(cells))
  end
  if not ui:setHelpValue(%s, help) then return false, ui:luaError() end
  return true
end
]=],fn,table.concat(specs,",\n"),q(table.concat(p.columns,",")),#p.columns,q(p.pictureId))
end

return function(req)
  local name,p=req.name,req.params
  local def=definitions[name]
  if not def then core.fail("unknown_template","Available: write-number, navigate-page, refresh-number, cycle-picture-state, refresh-picture-value, refresh-picture-table") end
  if p==nil or p==core.null then return {ok=true,name=name,definition=def} end
  if core.kind(p)~="object" then core.fail("invalid_parameter","Template parameters must be an object") end
  for _,key in ipairs(def.required) do
    if key~="integer" and key~="values" and key~="columns" and key~="rows" then string_param(p,key) end
  end
  local source,fn,hooks,callback,requiredApis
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
  elseif name=="refresh-picture-value" or name=="refresh-picture-table" then
    fn=identifier(p.functionName)
    if name=="refresh-picture-value" then
      source=picture_value_source(p,fn)
      requiredApis=core.array({"CUILuaUtil.readByID","CUILuaUtil.luaError","CUILuaUtil.set"})
    else
      source=picture_table_source(p,fn)
      requiredApis=core.array({"CUILuaUtil.readByID","CUILuaUtil.luaError","CUILuaUtil.setHelpValue",
        "CSelectHelp.new_local","CSelectHelp.addFieldMult","CSelectHelp.addStringLine"..tostring(#p.columns)})
    end
    if p.buttonId~=nil then
      callback=identifier("onClick"..string_param(p,"buttonId"))
      if fn==callback then core.fail("invalid_callback","Refresh function must differ from the button callback") end
      source=source..string.format("\nfunction %s()\n  return %s()\nend\n",callback,fn)
    end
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
    buttonCallback=callback,requiredNativeApis=requiredApis,
    integration="Use the paired page Lua. Inspect existing explicit events/handlers and merge, never overwrite or double-bind. Lifecycle calls are additions, not replacements.",
    validation="Source syntax only; UI, native APIs, I/O and persistence are not executed or certified by template generation."}
end
