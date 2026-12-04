local enabled = true
local count = 3

if enabled then
    for index = 1, count do
        ui:tip("第 " .. index .. " 次")
    end
end
