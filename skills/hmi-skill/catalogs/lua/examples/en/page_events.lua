-- Main page: initialize controls on page load
function init()
    ui:set("status_text", "Waiting")
end

-- Main page: open the edit dialog from a button event
function click_edit_btn()
    local input = CIntent()
    local output = CIntent()
    input:set("record_id", "A001")

    ui:execDialog("detail_page", "Edit Record", input, output)
    if not ui:dialogOK(output) then
        ui:set("status_text", "Cancelled")
        return
    end

    ui:set("status_text", "Saved: " .. output:get("record_id"))
end

-- detail_page: Save button
function click_save_btn()
    local name = ui:get("edit1")
    if name == "" then
        ui:tip("Name is required")
        return
    end

    ui:setIt("code", "1")
    ui:setIt("record_id", ui:getIt("record_id"))
    ui:closeDialog(true)
end

-- detail_page: Cancel button
function click_cancel_btn()
    ui:closeDialog(false)
end
