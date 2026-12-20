"""Read saved inputs, compare snapshots or replay a recording in the isolated behavior engine."""
import argparse
import json
import math
from pathlib import Path
import sys

from hmi_tasks import regular, sha, source_root, strict_json
from project_impact import _inventory
from scene_review import digest, require


def add_arguments(parser):
    parser.add_argument("project", type=Path)
    parser.add_argument("--page", required=True)
    parser.add_argument("--control", required=True)
    parser.add_argument("--history", type=Path, help="Versioned local input records")
    parser.add_argument("--at", type=int, help="Snapshot time in the history's millisecond time base")
    parser.add_argument("--assume", type=Path, help="JSON map of input IDs to hypothetical values")
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--timeline", action="store_true", help="Reconstruct actions from the start of history")
    parser.add_argument("--step-ms", type=int, default=100)
    parser.add_argument("--out", type=Path, help="New replay report outside the project")
    parser.add_argument("--designer", type=Path)


def read(path):
    path = regular(path)
    require(path.stat().st_size <= 32 * 1024 * 1024, "Source exceeds 32 MiB")
    return path.read_bytes()


def identifier(name):
    return isinstance(name, str) and 0 < len(name) <= 128 and name.strip() == name


def snapshot(args):
    root, manifest, pages, devices = source_root(args.project)
    require(not (root / ".hmi-task.lock").exists(), "Project transaction pending")
    project = strict_json(read(manifest))
    require(project.get("projectId"), "Expected a saved project ID")
    scene, device_files = None, []
    for path in _inventory(root, {"path": manifest.name}, root / pages, root / devices):
        if path.parent == root / devices and path.suffix.lower() == ".json":
            device_files.append((path.name, sha(read(path))))
        if path.suffix.lower() != ".tui":
            continue
        page = strict_json(read(path))
        if page["ui_code"] != args.page:
            continue
        for widget in page["widgets"]:
            if widget.get("widgetId") != args.control:
                continue
            require(scene is None and widget["widgetType"].lower() == "scene3d", "Ambiguous or non-scene control")
            props = widget["props"]
            scene = dict(props.get("scene3d", {}))
            for key, value in props.items():
                if key.startswith("scene3d."):
                    name = key[len("scene3d."):]
                    require(name not in scene or digest(scene[name]) == digest(value), "Ambiguous scene settings")
                    scene[name] = value
    require(scene is not None, "Saved scene not found")
    inputs = scene.get("automation", {}).get("inputs", {})
    require(isinstance(inputs, dict) and all(identifier(k) and isinstance(v, dict) for k, v in inputs.items()),
            "Invalid saved automation inputs")
    scene_version = digest([project["projectId"], args.page, args.control, scene])
    device_version = digest(device_files)
    return scene_version, inputs, {name: digest([name, row, device_version]) for name, row in inputs.items()}, scene, root


def millis(t):
    return type(t) is int and 0 <= t <= 2**53-1


def scalar(value):
    return (isinstance(value, bool) or
            (type(value) in (float, int) and abs(value) <= 2**53-1 and math.isfinite(value)))


def latest_records(history, at):
    events = history["events"]
    require(isinstance(events, list) and len(events) <= 100000, "Expected up to 100000 history events")
    require(isinstance(history.get("bindings"), dict), "Expected binding versions")
    require(millis(history.get("maxAgeMs", 0)), "Invalid maxAgeMs")
    latest = {}
    for event in events:
        require(isinstance(event, dict) and not event.keys() - {"input", "time", "value", "source", "good"},
                "Only recorded signal events are supported")
        name, time = event.get("input"), event.get("time")
        require(identifier(name) and millis(time) and type(event.get("good")) is bool,
                "Expected input, integer time and explicit good flag")
        if event["good"]:
            require(event.get("source") in ("measured", "estimated", "simulated") and scalar(event.get("value")),
                    "A good record needs a source and a finite number or boolean")
        # Late arrivals do not replace newer samples. At equal timestamps file order wins.
        if time <= at and (name not in latest or latest[name]["time"] <= time):
            latest[name] = event
    return latest


def sample(row, event, history, at, scene_matches):
    if not scene_matches:
        return "sceneMismatch"
    if history["bindings"].get(row["input"]) != row["bindingVersion"]:
        return "bindingMismatch"
    if event is None:
        return "notCollected"
    row["sampleTime"] = event["time"]
    if not event["good"]:
        return "badQuality"
    if "maxAgeMs" in history and at-event["time"] > history["maxAgeMs"]:
        return "stale"
    if event["source"] == "measured" and not row["bound"]:
        return "unbound"
    row.update(value=event["value"], source=event["source"])
    return "available"


def fragment(args, rows, scenario=False):
    # These are simultaneous inputs, not a reconstruction of the behavior engine's prior state.
    events = []
    for row in rows:
        value = row["scenario"]["value"] if scenario else row["value"]
        events.append(dict(time=0, input=row["input"], value=value, good=value is not None))
    return dict(mode="simulate", pageId=args.page, controlId=args.control, events=events)


def run(args):
    require(identifier(args.page) and identifier(args.control), "Specify exact page and control IDs")
    require(args.offset >= 0 and 1 <= args.limit <= 64, "Expected offset >= 0, limit 1..64")
    require((args.history is None and args.at is None and args.assume is None)
            or (args.history is not None and millis(args.at)), "Use --history and --at together")
    require(not args.timeline or (args.history and args.out and not args.assume and not args.offset),
            "Timeline requires --history --at --out, without assumptions or offsets")
    require(args.timeline or not args.out, "Use --out with --timeline")
    version, inputs, bindings, scene, root = snapshot(args)
    names = sorted(inputs)
    end = args.offset + args.limit
    rows = []
    for name in names[args.offset:end]:
        source = inputs[name].get("valueSource")
        variable = source.get("deviceVariable") if isinstance(source, dict) else None
        bound = (isinstance(variable, dict) and source.get("sourceType") == "deviceVariable"
                 and all(variable.get(key) not in (None, "") for key in ("deviceId", "address")))
        rows.append(dict(input=name, bindingVersion=bindings[name], bound=bound))
    result = dict(success=True, sceneVersion=version, pageId=args.page, controlId=args.control,
                  total=len(names), offset=args.offset, nextOffset=end if end < len(names) else None,
                  inputs=rows, nativeSimulationExecuted=False)
    if args.history is None:
        return result
    history = strict_json(read(args.history))
    scene_matches = history.get("sceneVersion") == version
    if args.timeline:
        from scene_timeline import replay
        require(scene_matches, "History scene version mismatch")
        require(not args.out.resolve().is_relative_to(root.resolve()), "Keep replay reports outside the project")
        return replay(args, history, scene, bindings)
    records = latest_records(history, args.at)
    assumptions = strict_json(read(args.assume)) if args.assume else {}
    require(isinstance(assumptions, dict) and all(k in inputs and scalar(v) for k, v in assumptions.items()),
            "Use existing input IDs and finite numeric or boolean assumptions")
    for row in rows:
        name = row["input"]
        row.update(value=None, source=None)
        row["status"] = sample(row, records.get(name), history, args.at, scene_matches)
        if args.assume:
            changed = name in assumptions and row["status"] not in ("sceneMismatch", "bindingMismatch")
            value = assumptions[name] if changed else row["value"]
            delta = None
            if changed and all(type(v) in (float, int) for v in (value, row["value"])):
                delta = value - row["value"]
            row["scenario"] = dict(value=value, source="simulated" if changed else row["source"],
                                   assumed=changed, delta=delta)
    result.update(at=args.at, sceneMatches=scene_matches, partial=len(rows) != len(names),
                  unknownInputs=len(set(records)-set(inputs)))
    if rows and scene_matches:
        result["simulate"] = fragment(args, rows)
        if args.assume:
            result["scenarioSimulate"] = fragment(args, rows, scenario=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    add_arguments(parser)
    try:
        print(json.dumps(run(parser.parse_args()), allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(json.dumps(dict(success=False, error=str(error))))
        sys.exit(1)
