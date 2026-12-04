-- CIntent 直接使用类名构造，用于传递命名参数
local input = CIntent()
local output = CIntent()

input:set("mode", "edit")
input:set("record_id", "A001")

-- TODO: 替换为设计器中的实际对话框页面编号
ui:execDialog("detail_page", "编辑记录", input, output)

local accepted = output:get("ReturnValue")
if accepted == "1" then
    print("saved record:", output:get("record_id"))
else
    print("dialog cancelled")
end
