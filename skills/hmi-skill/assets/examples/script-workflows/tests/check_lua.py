"""Optional Lua 5.1 syntax/branch test; mocks are NOT the native TN runtime.

Uses an already installed lupa.lua51. No package is downloaded or installed.
Run: python tests/check_lua.py
"""
from pathlib import Path
import json

from lupa.lua51 import LuaRuntime

root = Path(__file__).resolve().parents[1]
source = (root / "pages/home.lua").read_text(encoding="utf-8")
lua = LuaRuntime(unpack_returned_tuples=True)
compile_only = lua.eval("function(text) local f,e=loadstring(text); return f~=nil,e end")
ok, error = compile_only(source)
assert ok, error

# Every implemented mock is intentionally local-only. There is no write/network API.
lua.execute(r'''
controls = {gain_input="2", name_input="  Batch A  "}
registrations = {}
rawValue = "21"
failedTarget = ""
throwTrim = false
gridState = {fields={}, rows={}, selected=-1}
ui = {}
function ui:get(id) return controls[id] or "" end
function ui:set(id, value)
    if id == failedTarget then return false end
    controls[id] = tostring(value)
    return true
end
function ui:read(device, segment, address, kind, length)
    assert(device=="0" and segment=="LW" and address=="0")
    assert(kind=="UINT16" and length==1)
    return rawValue
end
function ui:getDialogName() return "home" end
function ui:setClickEvent(id, callback) registrations[id]=callback end
function ui:setGridRowSelChangeEvent(id, callback) registrations[id]=callback end
cutil = {}
function cutil:trim(text, chars)
    assert(chars==" \t")
    if throwTrim then error("injected trim failure") end
    return (text:gsub("^[ \t]+", ""):gsub("[ \t]+$", ""))
end
function CIntent()
    local values={}
    return {
        set=function(self,key,value) values[key]=tostring(value) end,
        get=function(self,key) return values[key] or "" end
    }
end
function CSelectHelp()
    local value={fields={},rows={}}
    function value:addFieldMult(names)
        for name in names:gmatch("[^,]+") do table.insert(self.fields,name) end
    end
    function value:addStringLine3(a,b,c) table.insert(self.rows,{a,b,c}) end
    return value
end
function CLuaGridUtil()
    return {
        setWnd=function(self,page,id) assert(page=="home" and id=="samples_grid") end,
        colCount=function(self) return 3 end,
        rowCount=function(self) return #gridState.rows end,
        setHelp=function(self,rows)
            gridState.fields,gridState.rows=rows.fields,rows.rows
            -- Native container overload returns void; this mock returns nil.
        end,
        getSelectedRow=function(self) return gridState.selected end,
        setColName=function(self,col,title) return true end,
        setColWidth=function(self,col,width) end,
        getValue=function(self,row,field)
            for col,name in ipairs(gridState.fields) do
                if name==field then return gridState.rows[row+1][col] end
            end
            return ""
        end
    }
end
''')
lua.execute(source)
lua.execute(r'''
assert(#gridState.rows==2)
assert(registrations.refresh_button=="refresh_local_value")
assert(registrations.macro_button=="tn_demo_label")
assert(registrations.samples_grid=="show_selected_row")
for id,name in pairs(registrations) do assert(type(_G[name])=="function",id) end
refresh_local_value()
assert(controls.calculated_label:find("42",1,true))
rawValue="0"; refresh_local_value()
assert(controls.calculated_label:find("计算结果=0",1,true))
rawValue=""; refresh_local_value()
assert(controls.status_label:find("原始值不是数字",1,true))
rawValue="21"; controls.gain_input="bad"; refresh_local_value()
assert(controls.status_label:find("倍率不是数字",1,true))
controls.gain_input="101"; refresh_local_value()
assert(controls.status_label:find("倍率须在",1,true))
controls.gain_input="2"; failedTarget="calculated_label"; refresh_local_value()
assert(controls.status_label:find("结果控件更新失败",1,true))
failedTarget=""; normalize_name()
assert(controls.name_result=="Batch A")
assert(controls.status_label:find("code=0",1,true))
controls.name_input=" \t"; assert(tn_demo_label():get("code")=="-2")
controls.name_input="Batch B"; throwTrim=true
assert(tn_demo_label():get("code")=="-1")
throwTrim=false; failedTarget="name_result"
assert(tn_demo_label():get("code")=="-3")
failedTarget=""; gridState.selected=-1; show_selected_row()
assert(controls.selected_label=="未选择行")
gridState.selected=1; show_selected_row()
assert(controls.selected_label:find("A02",1,true))
gridState.selected=99; show_selected_row()
assert(controls.selected_label=="未选择行")
load_sample_rows(); load_sample_rows()
assert(#gridState.rows==2)
''')
print(json.dumps({
    "success": True, "syntax": "Lua 5.1 loadstring",
    "branches": ["initial_table", "explicit_global_callbacks", "numeric_read",
                 "zero", "missing_read", "invalid_gain", "gain_range",
                 "display_failure", "macro_success", "empty_macro_input",
                 "macro_exception", "macro_output_failure", "no_selection",
                 "selected_row", "out_of_range_row", "replace_not_append"],
    "nativeHostExecuted": False,
    "scope": "Lua syntax and control-flow with mock host; not TN userdata/GUI/device proof"
}, ensure_ascii=False, indent=2))
