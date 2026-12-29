"""Optional offline checks of trusted, self-contained local process callbacks."""
import subprocess

from hmi_tasks import lua_executable, lua_literal, regular, strict_json
from page_compose import identifier, require


def replay(spec, path):
    """A step is [0 to initialize | positive elapsed seconds | action ID, expected state subset]."""
    path = regular(path)
    require(path.stat().st_size <= 65536, "Process checks exceed 64 KiB")
    rows = strict_json(path.read_bytes())
    source = spec.get("sharedLua")
    cycle = spec.get("cycle")
    require(isinstance(source, str) and 0 < len(source) <= 65536 and
            not source.startswith("\x1b") and not {"\0", "\x1a"}.intersection(source)
            and isinstance(cycle, dict) and isinstance(cycle.get("localPoints"), list)
            and isinstance(cycle.get("actions"), dict),
            "Use trusted standalone Lua with named localPoints and guarded actions")
    require(isinstance(rows, list) and 1 <= len(rows) <= 128, "Supply 1..128 process steps")
    require(all(isinstance(row, list) and len(row) == 3 for row in cycle["localPoints"]),
            "Use [field, caption with unit, type] in localPoints, exactly three entries")
    fields = {row[0]: row[2] for row in cycle["localPoints"]}
    invalid = [i for i, row in enumerate(rows, 1)
               if not (isinstance(row, list) and len(row) == 2 and isinstance(row[1], dict) and row[1])]
    require(not invalid, "Supply [operation, nonempty expected fields] for steps: " + str(invalid[:16]))
    actions = set()
    code = ["""local s, env
local function init()
  local numeric = {}
  for k,v in pairs(math) do numeric[k] = v end
  env = {math=numeric, tonumber=tonumber, type=type, pairs=pairs, ipairs=ipairs}
  local chunk = assert(loadstring(""" + lua_literal(source) + """, '@process'))
  setfenv(chunk, env)()
  s = {}
  env.initialize(s)
end
local function check(step, key, expected)
  local actual = s[key]
  if actual ~= expected and not (type(actual)=='number' and type(expected)=='number'
      and math.abs(actual - expected) <= 1e-6) then
    error(('step %d s.%s expected %s got %s'):format(step,key,tostring(expected),tostring(actual)))
  end
end
debug.sethook(function() error('process instruction limit') end, '', 3000000)
"""]
    checks = 0
    for i, row in enumerate(rows, 1):
        op, expected = row
        require(i != 1 or op == 0, "Start process checks with [0, initial values]")
        if type(op) is int and 0 <= op <= 86400:
            code.append("init()" if not op else f"env.advance(s,{op})")
        else:
            require(cycle["actions"].get(identifier(op)) == "guarded", f"Step {i}: expected guarded action {op}")
            actions.add(op)
            code.append(f"env.cmd_{op}(s)")
        for field, value in expected.items():
            require(field in fields and (type(value) is bool if fields[field] == "BOOL"
                    else type(value) in (float, int) and abs(value) <= 2**53),
                    f"Step {i}: check field name or expected type for {field}")
            code.append(f"check({i},{lua_literal(field)},{lua_literal(value)})")
            checks += 1
    require(actions and actions == set(cycle["actions"]),
            "Process checks must exercise all buttons. Missing: " + ", ".join(sorted(set(cycle["actions"])-actions)))
    exe = lua_executable(None)
    try:
        result = subprocess.run([exe, "-"], input="\n".join(code).encode(),
                                capture_output=True, timeout=4)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Process checks timed out") from exc
    if result.returncode:
        message = result.stderr.decode("utf-8", "replace").split("stack traceback:", 1)[0].strip()
        raise ValueError("Process replay: " + message.removeprefix(str(exe) + ": ")[:400])
    return dict(steps=len(rows), assertions=checks, actions=sorted(actions), scope="standalone-lua-only")
