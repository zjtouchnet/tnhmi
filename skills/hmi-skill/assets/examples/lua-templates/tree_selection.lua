-- Update existing detail labels when the selected tree node changes.
-- @lua-template-config
local treeId, nameLabelId, detailLabelId = "device_tree", "detail_name", "detail_location"
local emptyName, emptyDetail = "未选择设备", ""
local choices = {
    ["tank"] = {name = "储罐", detail = "储罐区"},
    ["fill"] = {name = "灌装机", detail = "灌装线"},
}
-- @lua-template-config-end

function onSelChangedevice_tree()
    local item = choices[ui:get(treeId)]
    ui:set(nameLabelId, item and item.name or emptyName)
    ui:set(detailLabelId, item and item.detail or emptyDetail)
end
