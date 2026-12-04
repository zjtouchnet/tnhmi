function choose_record()
    local input = CIntent()
    input:set('keyword', ui:get('code_edit'))
    local output = CIntent()
    ui:openDialog('selector_dialog', input, output, '选择基础资料')
    if not ui:dialogOK(output) then
        return
    end
    ui:set('code_edit', output:get('code'))
    ui:set('name_edit', output:get('name'))
end
