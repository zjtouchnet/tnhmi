-- Independent example data. The two BCG charts share the category order and the selected shift.
local labels = {"循环水泵", "冷却风机", "补水泵", "其他辅助"}
local batches = {{460,270,180,90}, {480,360,216,144}}
-- Ellipse of each chart face at the design size, in page coordinates.
local faces = {
    {id="flat", cx=327, cy=364, rx=188, ry=188},
    {id="depth", cx=954, cy=350, rx=256, ry=169}
}

local function selectBatch(index)
    local values = batches[index]
    local rows, total = {}, 0
    for i, value in ipairs(values) do
        total = total + value
        rows[i] = string.format('{"x":"%s","y":%d}', labels[i], value)
    end
    local data = "[" .. table.concat(rows, ",") .. "]"
    for _, face in ipairs(faces) do
        local chart = CLuaChartUtil()
        if not chart:setWnd("", face.id) or not chart:setOption("value", data) then
            ui:set("period", "图表更新失败 " .. face.id)
            return
        end
        chart:redraw()
    end
    local before = 0
    for i, value in ipairs(values) do
        local angle = 2*math.pi*(before + value/2)/total
        local radius = value/total < 0.15 and 0.77 or 0.61
        local text = value .. " kWh"
        for _, face in ipairs(faces) do
            local id = face.id .. "Label" .. i
            local x = math.floor(face.cx + face.rx*radius*math.sin(angle) - 50 + 0.5)
            local y = math.floor(face.cy - face.ry*radius*math.cos(angle) - 21 + 0.5)
            ui:setProp(id, "x,y", x .. "," .. y, true)
            ui:set(id, labels[i] .. "\n" .. text)
        end
        before = before + value
        ui:set("amount" .. i, text)
        ui:set("share" .. i, string.format("%.1f%%", value * 100 / total))
    end
    ui:set("total", tostring(total))
    ui:set("period", index == 1 and "早班    06:00 – 14:00" or "中班    14:00 – 22:00")
end

function onClickfirst() selectBatch(1) end
function onClicksecond() selectBatch(2) end
