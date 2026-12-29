  -- The three event flags are managed here, independent of the active page.
  local function refresh(s, previous)
    local condition = alarmActive(s)
    assert(type(condition)=="boolean", "alarmActive must return a boolean")
    local newlyActive = condition and not previous.active
    s.active = condition
    s.locked = condition or previous.locked
    s.ack = s.locked and not newlyActive and previous.ack
    if s.locked then
-- @TRIP@
    end
  end
  local function cmd_confirm(s)
    if s.locked then s.ack = true end
  end
  local function cmd_reset(s)
    if s.locked and not s.active and s.ack then
      local allowed = resetAllowed(s)
      assert(type(allowed)=="boolean", "resetAllowed must return a boolean")
      if allowed then s.locked, s.ack = false, false end
    end
  end
-- @STARTS@
