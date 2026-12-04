function apply_permissions()
    local can_edit = ui:getSysVar('permission.demo.edit') == '1'
    local can_delete = ui:getSysVar('permission.demo.delete') == '1'
    if can_edit then
        ui:enable('edit_button')
        ui:setReadOnly('price_edit', false)
    else
        ui:disable('edit_button')
        ui:setReadOnly('price_edit', true)
    end
    if can_delete then
        ui:show('delete_button')
    else
        ui:hide('delete_button')
    end
end
