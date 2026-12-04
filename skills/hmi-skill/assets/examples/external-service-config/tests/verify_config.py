import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


project = read_json(ROOT / "project.tnp")
site = project["settings"]["site"]
for key in (
    "external_http_enabled",
    "remote_db_enabled",
    "remote_db_collection_report_enabled",
    "mqtt_report_enabled",
    "http_report_enabled",
    "rabbitmq_report_enabled",
    "redis_report_enabled",
    "data_storage_enabled",
):
    assert site[key] == "0", f"{key} must remain disabled"

for key in (
    "external_http_username",
    "external_http_password",
    "external_http_token",
    "external_http_api_key_value",
    "remote_db_api_key",
    "mqtt_report_username",
    "mqtt_report_password",
    "http_report_token",
    "rabbitmq_report_username",
    "rabbitmq_report_password",
    "redis_report_username",
    "redis_report_password",
):
    assert site[key] == "", f"{key} must not contain an endpoint or credential"

for key in (
    "remote_db_server", "mqtt_report_host", "http_report_host",
    "rabbitmq_report_host", "redis_report_host",
):
    assert site[key] == "192.0.2.10", f"{key} must remain the reserved documentation address"
assert site["external_http_base_url"] == "http://192.0.2.10"

mqtt_format = json.loads(site["mqtt_report_format_json"])
assert mqtt_format["version"] == 1
assert {field["source"] for field in mqtt_format["fields"]} <= {
    "timestamp", "device_id", "point_id", "point_name", "segment", "address",
    "value", "quality",
}

page = read_json(ROOT / "pages" / "home.tui")
widgets = {widget["widgetId"]: widget for widget in page["widgets"]}
assert len(widgets) == len(page["widgets"]), "widget IDs must be unique"

expected_actions = {
    "http_config_button": "remote.http.call",
    "database_query_button": "remote.database.query",
}
for widget_id, action_type in expected_actions.items():
    widget = widgets[widget_id]
    assert widget["enabled"] is False, f"{widget_id} must be a disabled control"
    events = widget["props"]["interactions"]["events"]
    assert len(events) == 1 and events[0]["enabled"] is False, f"{widget_id} event must be disabled"
    steps = events[0]["steps"]
    assert len(steps) == 1 and steps[0]["actionType"] == action_type

http_config = widgets["http_config_button"]["props"]["interactions"]["events"][0]["steps"][0]["parameters"]["config"]
assert http_config["method"] == "GET" and http_config["path"].startswith("/")
assert http_config["parameters"] == [] and http_config["resultMappings"] == []

query_config = widgets["database_query_button"]["props"]["interactions"]["events"][0]["steps"][0]["parameters"]["config"]
assert query_config["sql"] == "select 1 as demo_value"
assert query_config["parameters"] == [] and query_config["outputs"] == []
assert query_config["fillGrid"] is False and query_config["writeTargets"] is False

device_files = list((ROOT / "device").glob("*.json"))
assert [path.name for path in device_files] == ["local_hmi.json"], "only the Local HMI device is allowed"
device = read_json(device_files[0])
assert device["deviceId"] == "0" and device["driverId"] == "local_hmi"
assert len(device["points"]) == 1
point = device["points"][0]
assert (point["segment"], point["address"], point["dataType"], point["length"]) == ("LW", "0", "UINT16", 1)
assert point["accessMode"] == "read"

simulation = read_json(ROOT / "simulation.json")["simulations"]
assert len(simulation) == 1
assert (simulation[0]["deviceId"], simulation[0]["segment"], simulation[0]["address"]) == ("0", "LW", "0")
assert simulation[0]["mode"] == "static" and simulation[0]["defaultValue"] == "1"

animation = widgets["local_state_badge"]["props"]["animations"]["blink"]
assert animation["enabled"] is True
assert animation["binding"]["deviceId"] == "0"
assert (animation["binding"]["segment"], animation["binding"]["address"]) == ("LW", "0")
assert animation["trigger"] == {"type": "==", "value": "1"}
assert animation["params"] == {"intervalMs": 800}

lua = (ROOT / "pages" / "home.lua").read_text(encoding="utf-8")
for required in ("cutil:trim", "CIntent()", "CLuaGridUtil()", "CSelectHelp()", "grid:setHelp(rows)"):
    assert required in lua, f"missing documented Lua workflow: {required}"
assert "ui:write(" not in lua, "example Lua must not write a device address"
assert "http" not in lua.lower() and "remote.database" not in lua.lower(), "Lua must not call an external service"
assert project["events"]["events"] == [], "project alarm/history events must remain empty"

print(json.dumps({"passed": True, "serviceFlagsOff": 8, "externalActionsDisabled": 2, "devices": 1, "animations": 1}, ensure_ascii=False))
