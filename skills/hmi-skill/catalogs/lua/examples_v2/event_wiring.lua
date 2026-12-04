function refresh_status()
    local filter = ui:get('filter_text')
    local state = ui:getBoxSelName('state_box')
    ui:set('status_text', filter .. ' / ' .. state)
end

ui:setClickEvent('refresh_button', 'refresh_status')
ui:setValueChangeEvent('filter_text', 'refresh_status')
ui:setSelChangeEvent('state_box', 'refresh_status')
