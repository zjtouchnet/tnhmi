"""Validate and normalize provenance-bearing history for the native scene workbench."""
import json

from scene_native import invoke
from scene_replay import identifier, millis, scalar
from scene_review import require


def normalize(history, scene, bindings, at):
    records = history["events"]
    require(isinstance(records, list) and len(records) <= 100000 and
            all(isinstance(e, dict) and millis(e.get("time")) for e in records),
            "Expected at most 100000 timestamped records")
    records = sorted(records, key=lambda e: e["time"])  # stable at equal timestamps
    epoch = history.get("startTime", records[0]["time"] if records else at)
    require(millis(epoch) and 0 <= at-epoch <= 86400000 and (not records or records[0]["time"] >= epoch),
            "Use a recording starting at or before the cursor, up to 24 hours")
    program = scene.get("automation", {})
    require(isinstance(history.get("bindings"), dict) and history["bindings"] == bindings,
            "History must match all input binding versions, including missing samples")
    age = history.get("maxAgeMs")
    require("maxAgeMs" not in history or millis(age), "Invalid maxAgeMs")
    events, pending = [], {}
    for record in records:
        t = record["time"] - epoch
        if t > at-epoch:
            break
        event = dict(record, time=t)
        request = event.get("request")
        if "request" in event or "input" not in event:
            require(identifier(request), "Expected request ID")
        fields = event.keys() - {"time", "request"}
        if "input" in event:
            name = event["input"]
            require(fields <= {"input", "good", "source", "value"} and name in bindings
                    and type(event.get("good")) is bool, "Invalid recorded input")
            if event["good"]:
                source = program["inputs"][name].get("valueSource", {})
                require(event.get("source") in ("estimated", "simulated", "measured") and scalar(event.get("value")),
                        "Good inputs require a value and provenance")
                if event["source"] == "measured":
                    require(source.get("sourceType") == "deviceVariable" and
                            all(source.get("deviceVariable", {}).get(k) not in (None, "") for k in ("deviceId", "address")),
                            "Cannot replay an unbound measurement")
            else:
                event["value"] = None
            # An equal-time replacement wins over an expiry. Do not create a
            # synthetic bad-to-good edge when a fresh sample is already present.
            if name in pending and pending[name]["time"] >= t:
                pending[name]["superseded"] = True
            if event["good"] and age is not None and t+age+1 <= at-epoch:
                expiry = dict(input=name, time=t+age+1, good=False, value=None, source="expired")
                pending[name] = expiry
                events.append(expiry)
        elif "rule" in event:
            params = event.get("parameters", {})
            require(fields <= {"rule", "parameters"} and event["rule"] in program.get("rules", {})
                    and isinstance(params, dict) and all(identifier(k) and scalar(v) for k, v in params.items()),
                    "Invalid rule or parameters")
        else:
            require(fields == {"control"} and event["control"] in ("pause", "resume", "cancel"),
                    "Invalid control operation")
        events.append(event)
    return epoch, sorted((e for e in events if not e.get("superseded")), key=lambda e: e["time"])


def replay(args, history, scene, bindings):
    require(not args.out.exists() and not args.out.is_symlink(), "Choose a new report file")
    epoch, events = normalize(history, scene, bindings, args.at)
    duration = args.at - epoch
    require(1 <= args.step_ms <= 86400000 and duration <= 20000*args.step_ms and len(events) <= 100000,
            "Increase --step-ms or shorten the history (20000 intervals, 100000 events including expiries)")
    result = invoke(args.designer, mode="replay", scene=scene, events=events, duration=duration, step=args.step_ms)
    report = dict(result, format="tn-scene-history-v1", startTime=epoch, duration=duration, stepMs=args.step_ms,
                  sceneVersion=history["sceneVersion"], bindings=bindings, events=events,
                  pageId=args.page, controlId=args.control)
    data = json.dumps(report, allow_nan=False, ensure_ascii=False, separators=(",", ":")).encode()
    require(len(data) <= 48 * 1024 * 1024, "Replay report exceeds 48 MiB")
    with args.out.open("xb") as stream:
        stream.write(data)
    return dict(success=True, nativeSimulationExecuted=True, events=len(events), frames=len(result["frames"]),
                traceEntries=len(result["trace"]), startTime=epoch, at=args.at, report=str(args.out))
