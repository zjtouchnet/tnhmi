"""Static contract checks plus a Lua 5.1 mock; this is not the TN runtime."""

from __future__ import annotations

import json
from pathlib import Path

from lupa.lua51 import LuaRuntime


def _all_keys(value):
    if isinstance(value, dict):
        for key, child in value.items():
            yield key
            yield from _all_keys(child)
    elif isinstance(value, list):
        for child in value:
            yield from _all_keys(child)


def _device_ids(value):
    if isinstance(value, dict):
        for key, child in value.items():
            if key == "deviceId":
                yield str(child)
            yield from _device_ids(child)
    elif isinstance(value, list):
        for child in value:
            yield from _device_ids(child)


ROOT = Path(__file__).resolve().parents[1]
project = json.loads((ROOT / "project.tnp").read_text(encoding="utf-8"))
page = json.loads((ROOT / "pages/home.tui").read_text(encoding="utf-8"))
lua_source = (ROOT / "pages/home.lua").read_text(encoding="utf-8")
local_hmi = json.loads((ROOT / "device/local_hmi.json").read_text(encoding="utf-8"))
modbus = json.loads((ROOT / "device/1001.json").read_text(encoding="utf-8"))
simulation = json.loads((ROOT / "simulation.json").read_text(encoding="utf-8"))

widgets = {widget["widgetId"]: widget for widget in page["widgets"]}
assert len(widgets) == len(page["widgets"]), "widgetId values must be unique"
assert page["pageWidth"] == 1280 and page["pageHeight"] == 720
assert widgets["pump_switch"]["widgetType"] == "switch"
assert widgets["pressure_lcd"]["widgetType"] == "lcd"
assert widgets["alarm_view"]["widgetType"] == "event_view"
assert set(_device_ids(page)).issubset({"0"}), "page reads and writes must remain Local HMI only"
assert widgets["pressure_lcd"]["props"]["readDevice"]["deviceId"] == "0"

switch = widgets["pump_switch"]["props"]
for direction in ("readDevice", "writeDevice"):
    address = switch[direction]
    assert address["enabled"] is True
    assert (address["deviceId"], address["segment"], address["address"], address["type"], address["length"]) == (
        "0", "LW", "2", "UINT16", 1
    )

expected_write_values = {"start_pump": 1, "stop_pump": 0}
for control_id, expected_value in expected_write_values.items():
    control = widgets[control_id]
    event = control["props"]["interactions"]["events"][0]
    step = event["steps"][0]
    assert step["actionType"] == "variable.write"
    parameters = step["parameters"]
    target = parameters["target"]
    assert (target["deviceId"], target["segment"], target["address"], target["type"], target["length"]) == (
        "0", "LW", "2", "UINT16", 1
    )
    value = parameters["write.algorithm"]["config"]["writeValue"]["constant"]["value"]
    assert value == expected_value

recipe = project["recipes"][0]
recipe_target = recipe["plcTargets"][0]
assert recipe_target["deviceId"] == "0"
assert recipe_target["addressMode"] == "individual"
assert {(item["fieldName"], item["segment"], item["address"]) for item in recipe_target["mappings"]} == {
    ("batchSetpoint", "LW", "10"),
    ("rampSeconds", "LW", "12"),
}
assert len({item["fieldName"] for item in recipe_target["mappings"]}) == 2
recipe_step = widgets["recipe_btn"]["props"]["interactions"]["events"][0]["steps"][0]
assert recipe_step["actionType"] == "recipe.manage"
assert recipe_step["parameters"]["command"] == "1"
assert project["pidLoops"][0]["enabled"] is False
assert project["security"]["users"][0]["locked"] is True
assert project["security"]["users"][0]["pendingActivation"] is True
assert modbus["driverId"] == "modbus_tcp" and modbus["enabled"] is False and modbus["featureFlags"] == 0
assert all(item["deviceId"] == "0" for item in simulation["simulations"])
assert all(point["deviceId"] == "0" for point in project["history"]["groups"][0]["points"])
assert project["events"]["events"][0]["source"]["deviceId"] == "0"
assert not any(
    word in key.lower()
    for obj in (project, local_hmi, modbus)
    for key in _all_keys(obj)
    for word in ("password", "secret", "token", "apikey", "api_key")
)

lua = LuaRuntime(unpack_returned_tuples=True)
compile_only = lua.eval("function(text) local f,e=loadstring(text); return f~=nil,e end")
compiled, error = compile_only(lua_source)
assert compiled, error

lua.execute(r'''
values = { ["LW:0"] = "85", ["LW:2"] = "1" }
reads = {}
writes = {}
registrations = {}
ui = {}
function ui:read(deviceId, segment, address, dataType, length)
    assert(deviceId == "0" and segment == "LW")
    assert((address == "0" or address == "2") and dataType == "UINT16" and length == 1)
    table.insert(reads, {deviceId, segment, address, dataType, length})
    return values[segment .. ":" .. address]
end
function ui:set(controlId, value)
    assert(controlId == "run_state_label")
    writes[controlId] = tostring(value)
    return true
end
function ui:setClickEvent(controlId, functionName, runUI)
    assert(runUI == ui)
    registrations[controlId] = functionName
end
function ui:setValueChangeEvent(controlId, functionName, runUI)
    error("The pump switch dispatches click, not valueChanged")
end
function click(controlId)
    local callback = assert(registrations[controlId])
    return assert(_G[callback])()
end
''')
lua.execute(lua_source)

assert lua.eval("#reads") == 0, "script loading must not read simulated values"
assert lua.eval('registrations.refresh_status') == "onRefreshStatus"
assert lua.eval('registrations.pump_switch') == "onPumpSwitchChanged"
assert lua.eval("type(onRefreshStatus)") == "function"
assert lua.eval("type(onPumpSwitchChanged)") == "function"

lua.execute('click("refresh_status")')
assert "命令回读：启动" in lua.eval('writes.run_state_label')
assert "85" in lua.eval('writes.run_state_label')

lua.execute('values["LW:0"]="70"; values["LW:2"]="0"; click("pump_switch")')
assert "命令回读：停止" in lua.eval('writes.run_state_label')
assert "70" in lua.eval('writes.run_state_label')

lua.execute('values["LW:2"]="2"; onRefreshStatus()')
assert "命令回读：未知" in lua.eval('writes.run_state_label')
lua.execute('values["LW:0"]=nil; values["LW:2"]=nil; onRefreshStatus()')
assert "未知" in lua.eval('writes.run_state_label')
assert "--" in lua.eval('writes.run_state_label')
assert lua.eval("#reads") == 8

print(json.dumps({
    "success": True,
    "staticContractChecks": [
        "unique_control_ids", "local_only_switch_and_actions", "typed_write_values",
        "recipe_individual_mappings", "local_only_page_bindings", "disabled_pid", "pending_locked_user",
        "disabled_modbus", "local_simulation_and_alarm_history", "no_credentials",
    ],
    "luaMockChecks": ["syntax", "global_callback_registration", "command_readback", "unrecognized_state", "missing_values"],
    "readsMocked": 8,
    "nativeRuntimeExecuted": False,
}, ensure_ascii=False, indent=2))
