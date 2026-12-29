-- Local training points only. The table and callbacks below are generated into each page.
do
  local fields = {
-- @FIELDS@
  }
  local clock, ready = fields[1], fields[2]
  -- Split the last integer units proportionally in caller-supplied order.
  -- Each delta is bounded by the actual available room before updating registers.
  function cycleAccumulate(state,total,keys,deltas,limit)
    local function unsigned(v)
      return type(v)=="number" and v>=0 and v<=4294967295 and v%1==0
    end
    assert(unsigned(limit) and #keys>0 and #keys<=64 and #keys==#deltas, "Invalid counter group")
    local used, sum, requested = {}, 0, 0
    for i,key in ipairs(keys) do
      local delta = deltas[i]
      assert(key~=total and not used[key] and unsigned(state[key]), "Invalid counter")
      assert(type(delta)=="number" and delta>=0 and delta%1==0, "Invalid increment")
      used[key], sum, requested = true, sum+state[key], requested+delta
    end
    assert(sum<=limit and requested<=9007199254740991, "Counter range exceeded")
    local room = limit-sum
    local remaining = math.min(room,requested)
    for i,key in ipairs(keys) do
      local delta = deltas[i]
      local add = 0
      if requested>0 then
        add = math.floor(remaining*delta/requested)
        add = math.max(remaining-(requested-delta),math.min(delta,remaining,add))
      end
      state[key], remaining, requested = state[key]+add, remaining-add, requested-delta
      sum = sum+add
    end
    state[total] = sum
    return sum==limit
  end
  local function valid(f, v)
    if f.bit then return type(v) == "boolean" end
    return type(v) == "number" and v >= f.lo and v <= f.hi and (f.real or v % 1 == 0)
  end
  local function read(f)
    local ok, v = pcall(f.get)
    if not ok then return nil end
    if f.bit then
      if v == true or v == 1 or v == "1" or v == "true" then return true end
      if v == false or v == 0 or v == "0" or v == "false" then return false end
    else
      v = tonumber(v)
      if valid(f,v) then return v end
    end
    return nil
  end
  local function write(f,v)
    local text = f.bit and (v and "1" or "0") or tostring(v)
    local ok, done = pcall(f.put,text)
    return ok and done == true
  end
  local function fallback(values)
    if values then
      local ok = true
      for _,f in ipairs(fields) do
        if values[f.key] ~= nil and not write(f, values[f.key]) then ok = false end
      end
      assert(ok, "Local fallback write failed")
    end
  end
-- @INTERLOCK@
  local function scan(action, assignments)
    local t = os.time()
    local prior, initialized = read(clock), read(ready)
    local state, before = {}, {}
    local known = prior ~= nil and initialized ~= nil
    for i=3,#fields do
      local key = fields[i].key
      local v = read(fields[i])
      if v == nil then known = false end
      state[key], before[key] = v, v
    end
    -- Consume elapsed time once, including across page changes and lost reads.
    if prior ~= t and not write(clock,t) then
      error("Local clock write failed")
    end
    if not known then return false end
    if not initialized then
-- @INITIAL@
      if initialize then initialize(state) end
    elseif prior > 0 and t > prior then
      advance(state,t-prior)
    end
-- @BEFORE_ACTION@
    if action then action(state) end
    if assignments then
      for key,value in pairs(assignments) do state[key] = value end
    end
-- @AFTER_ACTION@
    for key in pairs(state) do
      assert(before[key] ~= nil, "Unknown local field: "..tostring(key))
    end
    for i=3,#fields do
      local f = fields[i]
      assert(valid(f,state[f.key]), "Invalid local field: "..f.key)
    end
    -- Local writes are sequential. Restore prior values on a rejected update.
    local function failed(last,key)
      local restored = true
      for i=last,3,-1 do
        local f = fields[i]
        if state[f.key] ~= before[f.key] and not write(f,before[f.key]) then restored = false end
      end
      error("Local write failed: "..key..(restored and "" or " (rollback failed)"))
    end
    for i=3,#fields do
      local f = fields[i]
      if state[f.key] ~= before[f.key] and not write(f,state[f.key]) then failed(i-1,f.key) end
    end
    if not initialized and not write(ready,true) then failed(#fields,ready.key) end
    return true
  end
  local function independent(values)
    local ok, applied = pcall(scan,nil,values)
    if not ok or not applied then fallback(values) end
    if not ok then error(applied) end
  end
  function hmiCycleTick() scan() end
-- @ACTIONS@
end
