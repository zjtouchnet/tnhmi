-- 主页面：页面加载时初始化控件
function init()
    ui:set("status_text", "等待操作")
end

-- 主页面：按钮事件打开编辑对话框
function click_edit_btn()
    local input = CIntent()
    local output = CIntent()
    input:set("record_id", "A001")

    ui:execDialog("detail_page", "编辑记录", input, output)
    if not ui:dialogOK(output) then
        ui:set("status_text", "用户取消")
        return
    end

    ui:set("status_text", "已保存：" .. output:get("record_id"))
end

-- detail_page：保存按钮事件
function click_save_btn()
    local name = ui:get("edit1")
    if name == "" then
        ui:tip("名称不能为空")
        return
    end

    ui:setIt("code", "1")
    ui:setIt("record_id", ui:getIt("record_id"))
    ui:closeDialog(true)
end

-- detail_page：取消按钮事件
function click_cancel_btn()
    ui:closeDialog(false)
end
