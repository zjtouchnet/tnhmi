"""Expand opt-in local training logic into editable native page Lua. No external device I/O."""
from pathlib import Path
from page_compose import identifier, require
from project_references import lua_tokens


def _check_local_fields(tokens, fields):
    """The opt-in authoring convention reserves s for the local state table."""
    unknown = {}
    for i, (word, line) in enumerate(tokens):
        if word != "s" or (i and tokens[i-1][0] in (".", ":")) or i+2 >= len(tokens):
            continue
        access, key = tokens[i+1][0], tokens[i+2][0]
        if access == "[" and key.startswith(("'", '"')) and i+3 < len(tokens) and tokens[i+3][0] == "]":
            key = key[1:-1]
        elif access != ".":
            continue
        if key.isidentifier() and key not in fields:
            unknown.setdefault(key, line)
            if len(unknown) >= 8:
                break
    if unknown:
        raise ValueError("Undeclared state: " + ", ".join(f"s.{key[:48]} at line {n}" for key,n in unknown.items())
                         + ". Match Lua to cycle.localPoints, remove stale references or declare missing fields.")


def _check_event_fields(tokens, owners, managed=(), generated=()):
    """Lint direct s.field access only. Indirect references still need behavioral tests."""
    blocks, released = [], set()
    writes, handlers = {}, set()
    def word(i):
        return tokens[i][0] if 0 <= i < len(tokens) else ""
    for i, (w, line) in enumerate(tokens):
        if w in generated:
            handlers.add(w)
        if w == "function":
            blocks.append(word(i+1) if word(i+2) == "(" else "<nested>")
        elif w in ("do", "if", "repeat"):
            blocks.append(None)
        elif w in ("end", "until") and blocks:
            blocks.pop()
        if w != "s" or word(i-1) in (".", ":"):
            continue
        if word(i+1) == "[":
            require(word(i+2).startswith(("'", '"')) and word(i+3)=="]",
                    f"resetOnly: use literal s.field references at line {line}")
            field, pos = word(i+2)[1:-1], i+4
        elif word(i+1) == ".":
            field, pos = word(i+2), i+3
        else:
            continue
        if managed and field in ("active", "locked", "ack") and "alarmActive" in blocks:
            raise ValueError(f"alarmActive cannot read its own result s.{field} at line {line}. "
                             "Return a boolean comparison on the actual measured field or a separate fault source.")
        if field not in owners and field not in managed:
            continue
        end = pos
        while word(end) == "," and word(end+1).isidentifier():
            end += 2
            while word(end) == "." and word(end+1).isidentifier():
                end += 2
        if word(end) == "=" and word(end+1) != "=":
            require(end == pos and word(i-1) != ",",
                    f"resetOnly: use a separate assignment to s.{field} at line {line}")
        if word(pos) != "=" or word(pos+1) == "=":
            continue
        scope = next((b for b in reversed(blocks) if b), "<top>")
        value = word(pos+1)
        if field in managed:
            if not (scope == "initialize" and value == "false"
                    and word(pos+2) not in ("and","or","=","~",",")):
                writes.setdefault(field, line)
            continue
        cmd = "cmd_" + owners[field]
        require(value in ("true", "false") and word(pos+2) not in ("and", "or", "=", "~", ","),
                f"resetOnly: use a single literal true or false assignment to s.{field} at line {line}")
        if value == "false":
            require(scope in ("initialize", cmd),
                    f"resetOnly: s.{field} cleared by {scope} at line {line}. Keep locked until {cmd}. "
                    "Remove this clear, not the resetOnly contract.")
            if scope == cmd:
                released.add(field)
    if writes or handlers:
        issues = []
        if writes:
            fields = ", ".join(f"s.{key} at line {line}" for key, line in writes.items())
            issues.append("Interlock manages " + fields + ". Remove those writes. Change only the process source.")
        if handlers:
            issues.append("Interlock owns these functions. Remove " + ", ".join(sorted(handlers)))
        raise ValueError(" ".join(issues))
    missing = [f"cmd_{owner} must clear s.{key} after checking preconditions"
               for key,owner in owners.items() if key not in released]
    require(not missing, "resetOnly: " + ", ".join(missing))


def functions(spec, source, *, check_local=False, helpers=None):
    actions = [identifier(key) for item in spec["pages"]
               for key, _ in item.get("design", {}).get("actions", [])]
    require(len(set(actions)) == len(actions), "Cycle action IDs must be unique across pages")
    rules = spec["cycle"].get("actions", {})
    require(isinstance(rules, dict), "Use an object for cycle.actions")
    missing = [key for key in actions if key not in rules]
    extra = sorted(set(rules).difference(actions))
    require(not missing and not extra,
            "Set cycle.actions for every design action: 'guarded' or a BOOL assignment map."
            + (" Missing rules: " + ", ".join(missing) + "." if missing else "")
            + (" No matching button: " + ", ".join(extra) + "." if extra else ""))
    tokens = lua_tokens(source)
    if check_local:
        _check_local_fields(tokens, spec["cycle"]["fields"])
    if "resetOnly" in spec["cycle"]:
        _check_event_fields(tokens, spec["cycle"]["resetOnly"])
    managed = set()
    if "interlock" in spec["cycle"]:
        starts = spec["cycle"]["interlock"]["starts"]
        managed = {"confirm", "reset", *starts}
        generated = {"cmd_"+key for key in actions if key in managed or rules[key] != "guarded"}
        _check_event_fields(tokens, {}, {"active","locked","ack",*starts.values()}, generated)
    words = [token for token, _ in tokens]
    del tokens
    cycle = spec["cycle"]
    expected = "cycleBatch" if "batch" in cycle else "cycleStep" if "seconds" in cycle else None
    for name, option in (("cycleStep","seconds"), ("cycleBatch","batch")):
        uses = [i for i,token in enumerate(words) if token == name and
                (not i or words[i-1] not in (".",":"))]
        declared = any((i and words[i-1] in ("function","local")) or words[i+1:i+2]==["="]
                       for i in uses)
        calls = [i for i in uses if words[i+1:i+2]==["("]]
        if expected == "cycleBatch" and name == "cycleStep" and calls and not declared:
            raise ValueError("cycle.batch uses cycleBatch(s,dt) in advance and cycleBatch(s,0,true) "
                             "in the start handler. Remove cycleStep and manual counting. "
                             "For custom cycles omit batch; cycleStep returns a quantity, not a boolean.")
        if expected == name:
            require(not declared and calls and "cyclePhase" not in words,
                    "Use the built-in "+name+" with cycle."+option)
        elif calls and not declared:
            raise ValueError(name+" requires cycle."+option+
                             ". Supply its settings or use cyclePhase with explicit durations.")
    require(not any(w == "cycleAccumulate" and i and words[i-1] == "function"
                    for i, w in enumerate(words)), "Use the supplied cycleAccumulate helper")
    if "periodic" in cycle.get("interlock", {}):
        require("advance" not in words, "cycle.periodic owns advance. Omit advance or use custom Lua without periodic.")
        expected_functions = []
    else:
        expected_functions = ["advance"]
    if "interlock" in cycle:
        expected_functions.extend(("alarmActive", "resetAllowed"))
    expected_functions.extend("cmd_"+key for key in actions if rules[key] == "guarded" and key not in managed)
    definitions = {}
    for i, word in enumerate(words):
        if (i and words[i-1] == "function" and words[i+1:i+2] == ["("]
                and (i == 1 or words[i-2] != "local")):
            definitions.setdefault(word, []).append(i)
    wrong = [name for name in expected_functions if len(definitions.get(name, ())) != 1]
    if wrong:
        raise ValueError("Cycle needs one global function " + ", ".join(wrong[:12]) +
                         " in shared Lua. Define each exactly once." +
                         (" Interlock owns pair starts." if managed else " Include all pair starts."))
    for name in expected_functions:
        end = next((j for j in range(definitions[name][0]+2,len(words)) if words[j] == ")"), len(words))
        require(words[end+1:end+2] not in ([], ["end"]), "Empty cycle function "+name)
    names = set(words)
    redundant = ["cmd_"+key for key in actions if rules[key] != "guarded" and "cmd_"+key in names]
    if redundant:
        raise ValueError("Remove " + ", ".join(redundant[:8]) +
                         ". Direct assignments and pair stops have generated handlers. "
                         "Keep pair start and guarded functions.")
    require("hmiCycleTick" not in words and not any("onClick"+k in words for k in actions),
            "Cycle generates hmiCycleTick and onClick handlers. Supply advance and cmd_ID only.")
    # Keep pre-existing local/user functions and field names intact.
    def builtin(name):
        refs = [(words[i-1] if i else "", words[i+1:i+2])
                for i, w in enumerate(words) if w == name
                and (not i or words[i-1] not in (".", ":"))]
        return (any(after == ["("] for _, after in refs) and
                not any(before in ("function","local") or after == ["="]
                        for before, after in refs))
    if helpers is not None and "cycleConsume" in names and builtin("cycleConsume"):
        helpers.add("cycle_consume.lua")
    return actions, builtin("cyclePhase")


def _field(key, point):
    kind = point["dataType"]
    limits = {"INT16": (-32768,32767), "UINT16": (0,65535), "INT32": (-2147483648,2147483647),
              "UINT32": (0,4294967295), "REAL32": (-3.40282346e38,3.40282346e38)}
    require(kind in limits or kind == "BOOL", "Unsupported local cycle type "+kind)
    meta = "bit=true"
    if kind != "BOOL":
        lo, hi = limits[kind]
        meta = f"lo={lo},hi={hi}" + (",real=true" if kind == "REAL32" else "")
    addr = f'"0","{point["segment"]}","{point["address"]}"'
    return (f'    {{key="{key}",{meta},\n'
            f'     get=function() return ui:read({addr},"{kind}",1) end,\n'
            f'     put=function(v) return ui:write({addr},v,"{kind}",1) end}},')


def _interlock_code(cycle, bool_fields):
    group = cycle["interlock"]
    flags = {"active", "locked", "ack"}
    starts = group["starts"]
    runs = set(starts.values())
    require(flags | runs <= set(bool_fields), "Interlock needs active, locked, ack and all run fields as BOOL")
    for key, value in cycle["actions"].items():
        if isinstance(value, dict):
            require(all(k in runs and v is False for k, v in value.items()),
                    "Interlock assignments only stop running fields. Use guarded for " + key)
    code = (Path(__file__).parent/"lua/local_interlock.lua").read_text("utf8")
    stop = "\n".join(f'      s["{field}"] = false' for field in starts.values())
    bodies = []
    if "clearOnTrip" in group:
        clear = group["clearOnTrip"]
        require(isinstance(clear, list) and clear and all(isinstance(k, str)
                and k in cycle["fields"] and k not in bool_fields for k in clear),
                "clearOnTrip requires numeric progress fields")
        resets = "\n".join(f'        s["{key}"] = 0' for key in clear)
        stop += "\n      if newlyActive then\n" + resets + "\n      end"
    if group["stopped"]:
        idle = " and ".join(f'not s["{field}"]' for field in starts.values())
        bodies.append(f"  local function idle(s) return {idle} end")
    for key, field in starts.items():
        condition = "not s.locked"
        if group["mode"] == "exclusive":
            condition += "".join(f' and not s["{other}"]' for other in starts.values() if other != field)
        bodies.append(f'  local function cmd_{key}(s)\n'
                      f'    if {condition} then s["{field}"] = true end\n  end')
    return code.replace("-- @TRIP@", stop).replace("-- @STARTS@", "\n".join(bodies))


def _periodic_source(group, types):
    """Emit only validated fields and integers into the local scan's advance function."""
    plan = group["periodic"]
    runs = list(group["starts"].values())
    require(isinstance(plan, dict) and isinstance(plan.get("units"), dict)
            and isinstance(plan.get("readings"), dict)
            and set(plan["units"]) == set(plan["readings"]) == set(runs)
            and len(set(runs)) == len(runs), "Invalid periodic units")
    total = identifier(plan.get("total"))
    require(types.get(total) == "UINT32", "periodic total must be a UINT32 field")
    used, counters = {total}, []
    lines = ["  local function advance(s,dt)", "    local increments = {}"]
    for i, run in enumerate(runs, 1):
        values, pair = plan["units"][run], plan["readings"][run]
        require(isinstance(values, list) and len(values) == 2 and
                all(type(n) is int and 1 <= n <= 65535 for n in values),
                "periodic units require [seconds, quantity] as integers 1..65535")
        require(isinstance(pair, list) and len(pair) == 2, "Invalid periodic pair")
        period, amount = values
        count, elapsed = map(identifier, pair)
        require(types.get(identifier(run)) == "BOOL" and types.get(count) == "UINT32"
                and types.get(elapsed) in ("UINT16", "UINT32")
                and count != elapsed and not used.intersection(pair),
                "periodic needs distinct UINT32 counts and UINT16/UINT32 progress for each unit")
        used.update(pair)
        counters.append('"' + count + '"')
        lines.extend([f'    if s["{run}"] then',
                      f'      local t = s["{elapsed}"] + dt',
                      f'      increments[{i}] = math.floor(t / {period}) * {amount}',
                      f'      s["{elapsed}"] = t % {period}',
                      f'    else increments[{i}] = 0 end'])
    lines.append('    cycleAccumulate(s,"' + total + '",{' + ",".join(counters) + '},increments,4294967295)')
    return "\n".join(lines) + "\n  end\n"


def compile_cycle(spec, device, *, check_local=False):
    cycle = spec["cycle"]
    require(isinstance(cycle, dict) and {"fields","clock","ready"} <= set(cycle)
            <= {"fields","clock","ready","actions","seconds","batch","outcomes","resetOnly","interlock"},
            "Use cycle fields, clock, ready, actions and optional seconds, batch, outcomes")
    require("outcomes" not in cycle or "batch" in cycle, "cycle.outcomes requires cycle.batch")
    if "batch" in cycle:
        require("seconds" in cycle, "Supply cycle.seconds for a timed batch")
    if "seconds" in cycle:
        seconds = cycle["seconds"]
        require(isinstance(seconds,list) and 2 <= len(seconds) <= 6
                and all(type(n) is int and n>0 for n in seconds) and sum(seconds)<=2147483647,
                "Use cycle.seconds with 2..6 positive integer durations, total <= 2147483647")
    fields = cycle["fields"]
    require(isinstance(fields, dict) and 1 <= len(fields) <= 64, "Use 1..64 local cycle fields")
    by_id = {p["pointId"]:p for p in device["points"]}
    ids = [cycle["clock"], cycle["ready"], *fields.values()]
    bad, owners = [], {}
    for key, pid in zip(["clock","ready",*fields], ids):
        if type(pid) is not int or str(pid) not in by_id:
            bad.append(f"{key}={str(pid)[:18]}")
        elif pid in owners:
            bad.append(f"{key}={pid} duplicates {owners[pid]}")
        else:
            owners[pid] = key
    if bad:
        used = {str(v) for v in ids if type(v) is int}
        spare = []
        for key, point in by_id.items():
            if key not in used:
                spare.append(key+" ("+point["dataType"]+" "+point["displayName"][:24]+")")
                if len(spare)==10:
                    break
        raise ValueError("Use distinct existing integer point IDs. Fix cycle references: "
                         + ", ".join(bad[:10])+". Unassigned IDs: "+(", ".join(spare) or "none")
                         + ". Reserve separate UINT32 clock and BOOL ready (initialized flag), outside fields.")
    if "resetOnly" in cycle:
        owners, rules = cycle["resetOnly"], cycle.get("actions")
        require(isinstance(owners, dict) and owners and isinstance(rules, dict) and "batch" not in cycle,
                "Use cycle.resetOnly as a map of BOOL field to guarded reset action, outside batch mode")
        for key, action in owners.items():
            require(key in fields and by_id[str(fields[key])]["dataType"] == "BOOL" and
                    isinstance(action, str) and rules.get(action) == "guarded",
                    "resetOnly needs a declared BOOL and a guarded action for "+key)
            require(all(not isinstance(rule, dict) or key not in rule or rule[key] is True
                        for rule in rules.values()), "Independent actions cannot clear resetOnly field "+key)
    group = cycle.get("interlock", {})
    if "interlock" in cycle:
        require(isinstance(group, dict) and set(group) - {"clearOnTrip","periodic"} == {"starts","mode","stopped"}
                and isinstance(group["starts"], dict) and 2 <= len(group["starts"]) <= 16
                and group["mode"] in ("exclusive","parallel") and isinstance(group["stopped"], list),
                "Interlock requires expanded local pairs")
    helpers = set()
    actions, uses_phase = functions(spec, spec.get("sharedLua", ""), check_local=check_local,
                                   helpers=helpers)
    points = [by_id[str(pid)] for pid in ids]
    require(points[0]["dataType"] == "UINT32" and points[1]["dataType"] == "BOOL",
            "Cycle clock needs UINT32 and ready needs BOOL")
    require(all(not identifier(k).startswith("__") for k in fields), "Reserved cycle field name")
    rows = [_field(key,p) for key,p in zip(["__clock","__ready",*fields],points)]
    bool_fields = [k for k,pid in fields.items() if by_id[str(pid)]["dataType"]=="BOOL"]
    invalid = []
    buttons = []
    for key in actions:
        values = cycle["actions"][key]
        if values == "guarded":
            if key in group.get("stopped", ()):
                buttons.append(f"  function onClick{key}() scan(cmd_{key},nil,true) end")
            else:
                buttons.append(f"  function onClick{key}() scan(cmd_{key}) end")
            continue
        if not isinstance(values, dict) or not values or not all(
                k in bool_fields and type(v) is bool for k,v in values.items()):
            invalid.append(key)
            continue
        entries = ",".join(f'["{k}"]={str(v).lower()}' for k,v in values.items())
        buttons.append(f"  function onClick{key}() independent({{{entries}}}) end")
    require(not invalid, "Use 'guarded' or nonempty BOOL assignments in cycle.actions for "
            + ", ".join(invalid) + ". Use field names, not point IDs. Declared BOOL fields: "
            + (", ".join(bool_fields) or "(none)"))
    code = (Path(__file__).parent/"lua/local_cycle.lua").read_text("utf8")
    event, before, after = "", "", ""
    if "interlock" in cycle:
        event = _interlock_code(cycle, bool_fields)
        if "periodic" in group:
            event += _periodic_source(group, {k: by_id[str(pid)]["dataType"] for k,pid in fields.items()})
        before = "    refresh(state, before)\n"
        if group["stopped"]:
            code = code.replace("local function scan(action, assignments)",
                                "local function scan(action, assignments, stoppedOnly)")
            before += "    if stoppedOnly and not idle(state) then action = nil end\n"
        after = "    if action or assignments then refresh(state, state) end\n"
    code = (code.replace("-- @INTERLOCK@\n", event)
            .replace("-- @BEFORE_ACTION@\n", before)
            .replace("-- @AFTER_ACTION@\n", after))
    for helper in sorted(helpers):
        code = (Path(__file__).parent/"lua"/helper).read_text("utf8") + "\n" + code
    if uses_phase or "seconds" in cycle:
        code = (Path(__file__).parent/"lua/cycle_phase.lua").read_text("utf8") + "\n" + code
    if "seconds" in cycle:
        code += ("\ndo\n  local seconds = {" + ",".join(map(str,seconds)) + "}\n"
                 "  function cycleStep(elapsed,dt,remaining)\n"
                 "    return cyclePhase(elapsed,dt,seconds,remaining)\n  end\nend\n")
    if "batch" in cycle:
        from timed_batch import batch_source
        code += batch_source(spec, {k:p["dataType"] for k,p in zip(fields,points[2:])})
    code = code.replace("-- @INITIAL@\n", "      cycleBatch(state,0)\n" if "batch" in cycle else "")
    return code.replace("-- @FIELDS@", "\n".join(rows)).replace("-- @ACTIONS@", "\n".join(buttons))
