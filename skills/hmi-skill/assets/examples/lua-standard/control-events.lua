-- Required controls: start_button, stop_button, parameter_edit, status_text.
-- Do not duplicate these operations in props.interactions on the same events.
ui:set('status_text', '就绪') -- Harmless page-load UI initialization only.

function onClickstart_button()
    local value = tonumber(ui:get('parameter_edit'))
    if not value or value < 0 or value > 100 then
        ui:tip('请输入0到100之间的数值')
        return
    end
    ui:set('status_text', '模拟启动，参数：' .. value)
end

function onClickstop_button()
    ui:set('status_text', '模拟停止')
end

function parameter_changed()
    ui:set('status_text', '参数已变更，尚未执行启动')
end
ui:setValueChangeEvent('parameter_edit', 'parameter_changed')
