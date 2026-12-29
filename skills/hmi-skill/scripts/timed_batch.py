"""Compile the opt-in, one-item-per-period local training contract."""
from pathlib import Path
from page_compose import require


def batch_output_issues(spec):
    """Check closed local training displays. This is not proof of the Lua result."""
    from project_references import lua_tokens

    cycle = spec["cycle"]
    owners = {str(pid): key for key, pid in cycle["fields"].items()}
    supplied = {"active", "locked", "elapsed", "count", "target", "remaining"}
    generated = set(_periodic_counts(cycle)) if "outcomes" in cycle else set()
    supplied.update(generated)
    views = {}
    for page in spec["pages"]:
        design = page.get("design", {})
        metrics = {key: ref for key, _, ref in design.get("metrics", [])}
        refs = list(metrics.items())
        refs.extend(("share[" + str(i) + "]", ref)
                    for i, (_, ref) in enumerate(design.get("share") or []))
        phases = set((design.get("timeline") or [])[1:])
        for key, ref in refs:
            if not isinstance(ref, list) or len(ref) != 2 or ref[0] != "0":
                continue  # The existing binding validator handles malformed references.
            point = str(ref[1])
            if key in phases and point in owners:
                supplied.add(owners[point])
            views.setdefault(point, page["page"]["ui_code"] + "." + key)

    missing = [view + "=" + point for point, view in views.items() if point not in owners]
    extra = {owners[pid] for pid in views if pid in owners} - supplied
    issues = []
    if missing:
        issues.append("Outside cycle.fields: " + ", ".join(missing[:10])
                      + ". Reuse active for running, count for completed total and the same point IDs across pages.")
    if extra or generated:
        words = [word for word, _ in lua_tokens(spec.get("sharedLua", ""))]
        # Require explicit, single-field assignments for the checked authoring path.
        assigned = {key for i, key in enumerate(words) if i >= 2 and words[i-2:i] == ["s", "."]
                    and words[i+1:i+2] == ["="] and words[i+2:i+3] != ["="]}
        if assigned & generated:
            issues.append("cycleBatch already computes outcomes: " + ", ".join(sorted(assigned & generated))
                          + ". Remove duplicate assignments or omit outcomes for custom classification.")
        absent = sorted(extra - assigned)
        if absent:
            issues.append("Missing Lua assignments for displayed fields: " + ", ".join(absent[:10])
                          + ". In advance after cycleBatch(s,dt), derive each s.field from s.count per request. "
                          "Use a separate assignment per field. Do not increment count again.")
    return issues


def _periodic_counts(cycle):
    """One expression and upper bound per outcome, using completed units only."""
    order = cycle.get("outcomes")
    total = cycle["batch"]
    if isinstance(order, dict):
        n = order.get("every")
        a, b = order.get("regular"), order.get("special")
        require(set(order) == {"every", "regular", "special"} and type(n) is int
                and 2 <= n <= 4294967295 and isinstance(a, str) and isinstance(b, str) and a != b,
                'Use cycle.outcomes {"every":N,"regular":"fieldA","special":"fieldB"} with integer N >= 2')
        special = f"math.floor(s.count/{n})"
        return {a: (total-total//n, "s.count-" + special), b: (total//n, special)}
    require(isinstance(order, list) and 2 <= len(order) <= 64
            and all(isinstance(k, str) for k in order) and len(set(order)) >= 2,
            "cycle.outcomes must list the result field for each item in one period, starting at item 1")
    counts = {}
    period = len(order)
    for key in dict.fromkeys(order):
        # Each occurrence contributes once per period and possibly once in its tail.
        offsets = [period-i for i, name in enumerate(order, 1) if name == key]
        maximum = sum((total+offset) // period for offset in offsets)
        terms = [f"math.floor((s.count+{offset})/{period})" for offset in offsets]
        counts[key] = maximum, " + ".join(terms)
    return counts


def _outcome_code(cycle, types, limits, phases):
    if "outcomes" not in cycle:
        return ""
    reserved = {"count", "elapsed", "remaining", "target", "locked", "active", *phases}
    rows = []
    for key, (maximum, expression) in _periodic_counts(cycle).items():
        require(key not in reserved and limits.get(types.get(key), -1) >= maximum,
                "Use distinct integer cycle.fields with enough range for each outcome: " + key)
        rows.append(f'    s["{key}"] = {expression}')
    return "\n".join(rows) + "\n"


def batch_source(spec, types):
    cycle = spec["cycle"]
    target = cycle["batch"]
    require(type(target) is int and target > 0, "Use a positive integer target for cycle.batch")
    limits = {"UINT16":65535, "INT16":32767, "UINT32":4294967295, "INT32":2147483647}
    require(all(types.get(k) == "BOOL" for k in ("active","locked")) and
            all(limits.get(types.get(k),0) >= target for k in ("count","target","remaining")) and
            limits.get(types.get("elapsed"),0) >= sum(cycle["seconds"]),
            "Batch fields need active, locked (BOOL), count, target, remaining, elapsed (integers with sufficient range)")
    by_point = {str(point):field for field,point in cycle["fields"].items()}
    phases = None
    for page in spec["pages"]:
        design = page.get("design", {})
        if "timeline" not in design:
            continue
        # Resolve through the point, not a caption, widget name or array index.
        metrics = {key:by_point.get(ref[1]) for key,_,ref in design.get("metrics", [])}
        order = design["timeline"]
        require(isinstance(order,list) and len(order)==len(cycle["seconds"])+1 and
                metrics.get(order[0])=="elapsed", "Batch timeline starts with elapsed, then one BOOL per phase")
        missing = [key for key in order[1:] if key not in metrics]
        if missing:
            raise ValueError(page["page"]["ui_code"] + ".design.metrics missing timeline IDs: "
                             + ", ".join(missing) + ". On this same page add one metric per ID using"
                             " a distinct BOOL from cycle.fields. Reuse the point IDs from other pages.")
        names = [metrics.get(key) for key in order[1:]]
        require(len(set(names))==len(names) and all(types.get(k)=="BOOL" and
                k not in ("active","locked") for k in names),
                "Each batch phase needs a distinct feedback BOOL in cycle.fields")
        require(phases is None or phases == names, "Batch timelines disagree on phase order")
        phases = names
    require(phases, "Add design.timeline with elapsed and ordered phase metrics for cycle.batch")
    for key,rule in cycle.get("actions",{}).items():
        if isinstance(rule,dict) and {"locked","active",*phases} & rule.keys():
            require(all(rule.get(k) is False for k in ["active",*phases]) and rule.get("locked",True) is True,
                    "Batch stop "+key+" must set active and every phase to false. Only trip sets locked=true.")
    template = (Path(__file__).parent/"lua/timed_batch.lua").read_text("utf8")
    template = template.replace("-- @OUTCOMES@\n", _outcome_code(cycle, types, limits, phases))
    return "\n"+template.replace("@TARGET@",str(target)).replace("@PHASES@",",".join('"'+k+'"' for k in phases))
