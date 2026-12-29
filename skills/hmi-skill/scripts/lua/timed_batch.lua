-- Local training only. The ordered feedback keys follow the bound timeline.
do
  local phases = {@PHASES@}
  function cycleBatch(s,dt,start)
    s.target = @TARGET@
    assert(s.count >= 0 and s.count <= s.target, "Invalid batch count")
    local phase = 0
    if s.count == s.target or s.locked then
      s.active = false
    elseif start == true then
      s.active = true
    end
    if s.active then
      local pos,done,i = cycleStep(s.elapsed,dt,s.target-s.count)
      s.elapsed, s.count, phase = pos, s.count+done, i
      if i == 0 then s.active = false end
    elseif s.count == s.target then
      s.elapsed = 0
    end
    s.remaining = s.target-s.count
-- @OUTCOMES@
    for i,key in ipairs(phases) do s[key] = phase == i end
    return phase
  end
end
