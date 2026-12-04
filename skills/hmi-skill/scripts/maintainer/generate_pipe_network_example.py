#!/usr/bin/env python3
"""Generate an owned, static tee network example using packaged HMI defaults."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


SKILL = Path(__file__).resolve().parents[2]
REPOSITORY = SKILL.parents[1]
OUTPUT_ROOT = REPOSITORY / "output" / "playwright" / "full-feature-20261003"
DEFAULT_OUTPUT = OUTPUT_ROOT / "pipe-example-owned"

sys.dont_write_bytecode = True
sys.path.insert(0, str(SKILL / "scripts"))
from hmi import initialize_project  # noqa: E402
from page_builder import Builder, read  # noqa: E402


def dump_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                    encoding="utf-8")


def pipe_spec(widget_id: str, display_name: str, x: int, y: int, width: int, height: int,
              pipe_type: str, orientation: int, z: int) -> dict:
    props = {
        "pipe.type": pipe_type,
        "pipe.rotation.orientation": orientation,
        "pipe.rotation.angle_degrees": 0,
        "pipe.enable_flow": False,
        "pipe.outer_width_override": 24,
        "pipe.connections": {},
    }
    if pipe_type == "tee":
        props["pipe.main_run_outer_width_override"] = 24
        props["pipe.branch_run_outer_width_override"] = 24
    return {
        "id": widget_id,
        "type": "pipe",
        "displayName": display_name,
        "x": x,
        "y": y,
        "z": z,
        "width": width,
        "height": height,
        "props": props,
    }


def validate_source(project: dict, page: dict, device: dict) -> None:
    if page.get("ui_code") != "home" or (page.get("pageWidth"), page.get("pageHeight")) != (1280, 800):
        raise ValueError("Expected a 1280x800 home page")
    if page.get("bindings") != []:
        raise ValueError("The static page must not contain bindings")
    widgets = page.get("widgets")
    if not isinstance(widgets, list):
        raise ValueError("Page widgets must be an array")
    ids = [item.get("widgetId") for item in widgets]
    if len(ids) != len(set(ids)):
        raise ValueError("Widget IDs must be unique")
    pipes = {item["widgetId"]: item for item in widgets if item.get("widgetType") == "pipe"}
    expected_ids = {"pipe_west", "pipe_east", "pipe_north", "pipe_tee"}
    if set(pipes) != expected_ids:
        raise ValueError("Expected exactly the tee and three straight pipe widgets")
    expected_types = {
        "pipe_west": "straight",
        "pipe_east": "straight",
        "pipe_north": "straight",
        "pipe_tee": "tee",
    }
    for widget_id, widget in pipes.items():
        props = widget.get("props", {})
        if props.get("pipe.type") != expected_types[widget_id]:
            raise ValueError(f"Unexpected pipe.type for {widget_id}")
        if props.get("pipe.enable_flow") is not False:
            raise ValueError(f"Flow must remain disabled on {widget_id}")
        if props.get("pipe.outer_width_override") != 24:
            raise ValueError(f"Expected outer width 24 on {widget_id}")
        read_binding = props.get("readDevice")
        if read_binding and read_binding.get("enabled") is not False:
            raise ValueError(f"Read binding must remain disabled on {widget_id}")
        if read_binding and read_binding.get("address"):
            raise ValueError(f"No address may be stored on {widget_id}")
        if "writeDevice" in props and props["writeDevice"].get("enabled") is not False:
            raise ValueError(f"Write binding must remain disabled on {widget_id}")
        if "interactions" in props:
            raise ValueError(f"No action may be stored on {widget_id}")

    expected_connections = {
        "pipe_west": {"end": {"peer_id": "pipe_tee", "peer_endpoint": "west"}},
        "pipe_east": {"start": {"peer_id": "pipe_tee", "peer_endpoint": "east"}},
        "pipe_north": {"end": {"peer_id": "pipe_tee", "peer_endpoint": "north_branch"}},
        "pipe_tee": {
            "west": {"peer_id": "pipe_west", "peer_endpoint": "end"},
            "east": {"peer_id": "pipe_east", "peer_endpoint": "start"},
            "north_branch": {"peer_id": "pipe_north", "peer_endpoint": "end"},
        },
    }
    for widget_id, expected in expected_connections.items():
        if pipes[widget_id]["props"].get("pipe.connections") != expected:
            raise ValueError(f"Unexpected or non-reciprocal connections for {widget_id}")
    tee_props = pipes["pipe_tee"]["props"]
    if tee_props.get("pipe.main_run_outer_width_override") != 24:
        raise ValueError("Tee main-run width must be 24")
    if tee_props.get("pipe.branch_run_outer_width_override") != 24:
        raise ValueError("Tee branch-run width must be 24")
    if device.get("points") != [] or device.get("enabled") is not False:
        raise ValueError("Starter local_hmi must be disabled and contain no sample points")
    if device.get("connection") != {}:
        raise ValueError("No device connection may be configured")
    if project.get("homePageId") != "home":
        raise ValueError("Project home page must resolve to home")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT,
                        help="new owned generation directory; existing directories are refused")
    args = parser.parse_args()
    target = args.output.resolve()
    allowed_root = OUTPUT_ROOT.resolve()
    try:
        target.relative_to(allowed_root)
    except ValueError as error:
        raise ValueError(f"Output must stay below {allowed_root}") from error
    if target == allowed_root or target.exists():
        raise FileExistsError(f"Refusing to overwrite existing output: {target}")

    initialize_project(SKILL / "assets" / "starter", target)

    project_path = target / "project.tnp"
    project = read(project_path)
    project.update({
        "projectId": "project.pipe-network-static",
        "name": "PipeNetworkStatic",
        "displayName": "静态管网连接示例",
        "paths": {**project["paths"], "buildOutput": "build/PipeNetworkStatic.xdp"},
    })

    device_path = target / "device" / "local_hmi.json"
    device = read(device_path)
    device["enabled"] = False
    device["connection"] = {}
    device["driverProperties"] = {}
    device["members"] = []
    device["points"] = []

    spec = {
        "page": {
            "ui_code": "home",
            "displayName": "静态管网连接示例",
            "pageWidth": 1280,
            "pageHeight": 800,
            "backgroundColor": "#F8FAFC",
        },
        "widgets": [
            {
                "id": "network_title",
                "type": "label",
                "displayName": "管网示例标题",
                "x": 48,
                "y": 34,
                "z": 0,
                "width": 900,
                "height": 52,
                "props": {
                    "text": "静态管网连接示例",
                    "textAlign": "left",
                    "textStyle": {"size": 28, "bold": True, "color": "#0F172A"},
                },
            },
            pipe_spec("pipe_west", "左侧主管", 220, 408, 280, 24, "straight", 0, 2),
            pipe_spec("pipe_east", "右侧主管", 660, 408, 280, 24, "straight", 0, 2),
            pipe_spec("pipe_north", "上方支管", 568, 180, 24, 170, "straight", 1, 2),
            pipe_spec("pipe_tee", "三通接点", 500, 350, 160, 140, "tee", 0, 3),
            {
                "id": "network_note",
                "type": "label",
                "displayName": "安全边界说明",
                "x": 48,
                "y": 650,
                "z": 4,
                "width": 1184,
                "height": 48,
                "props": {
                    "text": "四段独立管道；仅示意静态连接，不配置地址、动作、设备 I/O 或流动动画。",
                    "textAlign": "left",
                    "textStyle": {"size": 16, "color": "#475569"},
                },
            },
        ],
    }

    builder = Builder()
    page = builder.apply(spec)
    by_id = {item["widgetId"]: item for item in page["widgets"]}
    connections = {
        "pipe_west": {"end": {"peer_id": "pipe_tee", "peer_endpoint": "west"}},
        "pipe_east": {"start": {"peer_id": "pipe_tee", "peer_endpoint": "east"}},
        "pipe_north": {"end": {"peer_id": "pipe_tee", "peer_endpoint": "north_branch"}},
        "pipe_tee": {
            "west": {"peer_id": "pipe_west", "peer_endpoint": "end"},
            "east": {"peer_id": "pipe_east", "peer_endpoint": "start"},
            "north_branch": {"peer_id": "pipe_north", "peer_endpoint": "end"},
        },
    }
    for widget_id, topology in connections.items():
        by_id[widget_id]["props"]["pipe.connections"] = topology

    validate_source(project, page, device)
    dump_json(project_path, project)
    dump_json(device_path, device)
    dump_json(target / "pages" / "home.tui", page)
    print(json.dumps({
        "success": True,
        "project": str(project_path),
        "page": str(target / "pages" / "home.tui"),
        "widgets": len(page["widgets"]),
        "pipes": 4,
        "connections": 3,
        "flowEnabled": False,
        "localHmiPoints": 0,
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as error:
        print(json.dumps({"success": False, "error": str(error)}, ensure_ascii=False))
        raise SystemExit(1)
