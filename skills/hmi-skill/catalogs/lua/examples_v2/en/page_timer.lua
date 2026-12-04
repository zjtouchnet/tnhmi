local tick_count = 0
local closing = false

function page_init()
    tick_count = 0
    closing = false
    ui:set('status_text', 'Ready')
end

function page_tick()
    if closing then return end
    tick_count = tick_count + 1
    ui:set('status_text', 'Page refresh count: ' .. tick_count)
end

function page_end()
    closing = true
end

function onClickreset_timer()
    tick_count = 0
    ui:set('status_text', 'Counter reset')
end
