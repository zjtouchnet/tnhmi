local tick_count = 0
local closing = false

function page_init()
    tick_count = 0
    closing = false
    ui:set('status_text', '就绪')
end

function page_tick()
    if closing then return end
    tick_count = tick_count + 1
    ui:set('status_text', '页面刷新次数：' .. tick_count)
end

function page_end()
    closing = true
end

function onClickreset_timer()
    tick_count = 0
    ui:set('status_text', '计数已重置')
end
