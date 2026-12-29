-- Local training cycle only. Each interval includes its start, not its end.
function cyclePhase(elapsed, dt, durations, remaining)
  local function unsigned(v)
    return type(v) == "number" and v >= 0 and v <= 4294967295 and v % 1 == 0
  end
  assert(unsigned(elapsed) and unsigned(dt) and type(durations) == "table"
         and #durations >= 1 and #durations <= 64, "Invalid phase input")
  local period = 0
  for i = 1, #durations do
    local d = durations[i]
    assert(unsigned(d) and d > 0, "Expected positive whole seconds")
    period = period + d
  end
  assert(elapsed < period and unsigned(period), "Invalid cycle position or duration")
  local total = elapsed + dt
  local completed = math.floor(total / period)
  if remaining ~= nil then
    assert(unsigned(remaining), "Invalid remaining cycle count")
    if completed >= remaining then return 0, remaining, 0 end
  end
  local offset = total % period
  local boundary = 0
  for i = 1, #durations do
    boundary = boundary + durations[i]
    if offset < boundary then return offset, completed, i end
  end
end
