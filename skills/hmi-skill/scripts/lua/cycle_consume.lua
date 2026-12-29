-- Constant-rate integer demands. In the last partial second, earlier entries take priority.
function cycleConsume(s,stock,reserve,total,keys,rates,dt,limit)
  local function uint(n)
    return type(n)=="number" and n>=0 and n<=4294967295 and n%1==0
  end
  assert(type(stock)=="string" and type(total)=="string" and stock~=total
         and uint(s[stock]) and uint(reserve) and uint(dt) and uint(limit)
         and #keys>=1 and #keys<=64 and #keys==#rates, "Invalid supply or rates")
  local seen, sum, rate = {}, 0, 0
  for i,key in ipairs(keys) do
    assert(type(key)=="string" and key~=stock and key~=total and not seen[key]
           and uint(s[key]) and uint(rates[i]), "Invalid consumer")
    seen[key], sum, rate = true, sum+s[key], rate+rates[i]
  end
  assert(sum<=limit, "Counter range exceeded")
  local stockRoom = math.max(0,s[stock]-reserve)
  local room = math.min(stockRoom,limit-sum)
  -- Bound the multiplication before it happens, even after a long clock gap.
  local whole = rate>0 and math.min(dt,math.floor(room/rate)) or 0
  local tail = whole<dt and room-whole*rate or 0
  local used = 0
  for i,key in ipairs(keys) do
    local part = math.min(tail,rates[i])
    local n = whole*rates[i]+part
    s[key], tail, used = s[key]+n, tail-part, used+n
  end
  s[stock], s[total] = s[stock]-used, sum+used
  return s[stock]<=reserve, s[total]==limit
end
