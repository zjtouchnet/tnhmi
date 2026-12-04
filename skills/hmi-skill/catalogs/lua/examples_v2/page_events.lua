local closing = false

function page_init()
    closing = false
    ui:set('status_text', '就绪')
end

function onClickcm1()
    ui:tip('按钮事件已触发')
end

function page_tick()
    ui:set('status_text', '定时刷新')
end

function page_end()
    if closing then
        return true
    end

    closing = true
    return true
end
