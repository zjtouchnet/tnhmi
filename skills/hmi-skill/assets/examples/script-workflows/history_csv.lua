-- Project common Lua module. History retains its native text bytes.
-- Report exports use UTF-8 without BOM.
local function parseCsv(text, headerOnly)
    text = string.gsub(text, '^\239\187\191', '', 1)
    local rows, row, field = {}, {}, {}
    local quoted, closed = false, false
    local i = 1
    local function finishField()
        row[#row + 1] = table.concat(field)
        field, closed = {}, false
    end
    local function finishRow()
        finishField()
        if #row > 1 or row[1] ~= '' then rows[#rows + 1] = row end
        row = {}
    end

    while i <= #text do
        local ch = string.sub(text, i, i)
        if quoted then
            if ch ~= '"' then
                field[#field + 1] = ch
            elseif string.sub(text, i + 1, i + 1) == '"' then
                field[#field + 1] = '"'
                i = i + 1
            else
                quoted, closed = false, true
            end
        elseif ch == ',' then
            finishField()
        elseif ch == '\r' or ch == '\n' then
            finishRow()
            if headerOnly and #rows > 0 then return rows end
            if ch == '\r' and string.sub(text, i + 1, i + 1) == '\n' then i = i + 1 end
        elseif closed then
            return nil, 'invalid character after a closing quote'
        elseif ch == '"' then
            if #field > 0 then return nil, 'quote inside an unquoted field' end
            quoted = true
        else
            field[#field + 1] = ch
        end
        i = i + 1
    end
    if quoted then return nil, 'unterminated quoted field' end
    if #field > 0 or #row > 0 or closed then finishRow() end
    return rows
end

local function csvLine(values, width)
    local fields = {}
    for i = 1, width do
        local value = values[i]
        local cell = value == nil and '' or tostring(value)
        if string.find(cell, '[,"\r\n]') then cell = '"' .. string.gsub(cell, '"', '""') .. '"' end
        fields[i] = cell
    end
    return table.concat(fields, ',') .. '\r\n'
end

local function csvColumnName(name)
    -- The native line reader may normalize CRLF on Windows.
    return string.gsub(name, '\r\n', '\n')
end

local function csvColumnIndexes(header)
    if type(header) ~= 'table' or #header == 0 then return nil, 'CSV header is empty' end
    local indexes, width = {}, #header
    for i = 1, width do
        local name = header[i]
        if type(name) ~= 'string' or not string.find(name, '%S') or string.find(name, '\0', 1, true) then
            return nil, 'CSV header contains an empty or invalid column'
        end
        local key = csvColumnName(name)
        if indexes[key] then return nil, 'duplicate CSV column: ' .. name end
        indexes[key] = i
    end
    for key in pairs(header) do
        if type(key) ~= 'number' or key < 1 or key > width or key ~= math.floor(key) then
            return nil, 'CSV header must be an ordered list of column names'
        end
    end
    return indexes
end

local function readCsvAppendBoundary(path)
    local header
    -- A quoted column can span physical lines. Grow the prefix only until
    -- one complete logical header is available.
    for _, lines in ipairs({1, 2, 4, 8, 16, 32, 64}) do
        local head = cutil:fileHead(path, lines)
        if not head or head == '' then return nil, nil, 'cannot read existing CSV header: ' .. path end
        if #head > 65536 then return nil, nil, 'existing CSV header exceeds 64 KiB' end
        local rows, err = parseCsv(head, true)
        if rows and #rows > 0 then
            header = rows[1]
            break
        end
        if err and err ~= 'unterminated quoted field' then
            return nil, nil, 'invalid existing CSV header: ' .. err
        end
        if not string.find(string.sub(head, -1), '[\r\n]') then
            return nil, nil, 'invalid or missing existing CSV header'
        end
    end
    if not header then return nil, nil, 'existing CSV header was not complete within 64 lines' end
    local tail = cutil:fileTail(path, 1)
    if not tail or tail == '' then return nil, nil, 'cannot read the end of CSV history: ' .. path end
    local last = string.sub(tail, -1)
    local separator = (last == '\r' or last == '\n') and '' or '\r\n'
    return header, separator
end

local function resolveColumn(header, key)
    if type(key) == 'number' then
        return key >= 1 and key <= #header and key == math.floor(key) and key or nil
    end
    local index
    for i, label in ipairs(header) do
        if label == key then
            if index then return nil end
            index = i
        end
    end
    return index
end

local function withinBounds(value, from, through)
    return (not from or string.sub(value, 1, #from) >= from)
        and (not through or string.sub(value, 1, #through) <= through)
end

local function createCsvParent(path)
    local parent = string.match(string.gsub(path, '\\', '/'), '^(.+)/[^/]+$')
    if not parent then return end
    -- The legacy Linux mkdir binding uses a command internally. Only pass
    -- plain project-relative directory names to it.
    for part in string.gmatch(parent .. '/', '(.-)/') do
        if not string.match(part, '^[A-Za-z0-9_][A-Za-z0-9_.%-]*$') then return end
    end
    cutil:mkdir(parent)
end

-- Blank means no date bound. Return a canonical, real calendar date otherwise.
function hmiHistoryDate(value)
    local date = string.match(tostring(value or ''), '^%s*(.-)%s*$')
    if date == '' then return nil end
    local year, month, day = string.match(date, '^(%d%d%d%d)%-(%d%d)%-(%d%d)$')
    year, month, day = tonumber(year), tonumber(month), tonumber(day)
    if year and year > 0 and month >= 1 and month <= 12 then
        local days = ({31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31})[month]
        if month == 2 and year % 4 == 0 and (year % 100 ~= 0 or year % 400 == 0) then days = 29 end
        if day >= 1 and day <= days then return date end
    end
    return nil, '日期格式须为 YYYY-MM-DD，并填写有效日期'
end

-- Append one row in the existing header's column order, or create a new CSV.
function hmiCsvAppend(path, header, row)
    local indexes, headerError = csvColumnIndexes(header)
    if not indexes then return false, headerError end
    if type(row) ~= 'table' then return false, 'CSV row must be a list of values' end
    local size = cutil:fileSize(path)
    if size < 0 then return false, 'cannot read history file size: ' .. path end
    local prefix, values
    if size == 0 then
        createCsvParent(path)
        prefix, values = csvLine(header, #header), row
    else
        local existing, separator, err = readCsvAppendBoundary(path)
        if not existing then return false, err end
        local savedIndexes, savedError = csvColumnIndexes(existing)
        if not savedIndexes then return false, savedError end
        if #existing ~= #header then return false, 'CSV column count does not match the existing header' end
        prefix, values = separator, {}
        for i, name in ipairs(existing) do
            local input = indexes[csvColumnName(name)]
            if not input then return false, 'CSV header is missing the existing column: ' .. name end
            values[i] = row[input]
        end
    end
    if cutil:fileSize(path) ~= size then return false, 'history file changed while checking the CSV header: ' .. path end
    if not cutil:appendFile(path, prefix .. csvLine(values, #header)) then
        return false, 'cannot append history row: ' .. path
    end
    return true
end

-- Match exact values by column name/index and optionally an inclusive date or
-- timestamp range. A date-only bound compares only the date prefix.
function hmiHistoryQuery(path, options)
    options = options or {}
    local size = cutil:fileSize(path)
    if size < 0 then return nil, nil, 'cannot read history file size: ' .. path end
    if size == 0 then return {}, {} end
    local text = cutil:readFileAsString(path)
    if not text or text == '' then return nil, nil, 'cannot read history file: ' .. path end
    local parsed, err = parseCsv(text)
    if not parsed then return nil, nil, err end
    local header = parsed[1]
    if not header then return {}, {} end
    local filters = {}
    for key, value in pairs(options.where or {}) do
        local index = resolveColumn(header, key)
        if not index then return nil, nil, 'unknown or ambiguous column: ' .. tostring(key) end
        filters[index] = tostring(value)
    end
    local timeColumn
    if options.from or options.through then
        timeColumn = resolveColumn(header, options.timeColumn or 1)
        if not timeColumn then return nil, nil, 'unknown or ambiguous time column' end
    end
    local rows = {}
    for i = 2, #parsed do
        local row = parsed[i]
        if #row ~= #header then return nil, nil, 'CSV field count mismatch at record ' .. i end
        local matches = not timeColumn or withinBounds(row[timeColumn], options.from, options.through)
        for index, expected in pairs(filters) do
            if row[index] ~= expected then matches = false; break end
        end
        if matches then rows[#rows + 1] = row end
    end
    return rows, header
end

-- Export exactly the supplied filtered rows, replacing a previous export.
function hmiCsvExport(path, header, rows, sourceEncoding)
    if #header == 0 then return false, 'CSV header is empty' end
    local lines = {csvLine(header, #header)}
    for _, row in ipairs(rows) do lines[#lines + 1] = csvLine(row, #header) end
    local text = table.concat(lines)
    if sourceEncoding == nil or sourceEncoding == 'GBK' then
        local utf8Text = cutil:a2u(text)
        if not utf8Text or utf8Text == '' or cutil:u2a(utf8Text) ~= text then
            return false, 'CSV source is not GBK text: ' .. path
        end
        text = utf8Text
    elseif sourceEncoding ~= 'UTF-8' then
        return false, 'CSV source encoding must be GBK or UTF-8'
    end
    createCsvParent(path)
    if not cutil:writeFile(path, text) then
        return false, 'cannot write CSV export: ' .. path
    end
    return true
end

-- Render saved samples on a native line chart. Stats cover the whole query;
-- only the newest 300 matching points are sent to the chart for display.
function hmiHistoryPlot(chartId, path, options, valueColumn)
    options = options or {}
    local rows, header, err = hmiHistoryQuery(path, options)
    if not rows then return nil, err end
    local points, total, low, high = {}, 0, nil, nil
    local hasMillis = false
    if #header > 0 then
        local timeIndex = resolveColumn(header, options.timeColumn or 1)
        local valueIndex = resolveColumn(header, valueColumn or 'value')
        if not timeIndex or not valueIndex then return nil, 'unknown chart time or value column' end
        for index, row in ipairs(rows) do
            local timestamp = row[timeIndex]
            local value = tonumber(row[valueIndex])
            local seconds, fraction = string.match(timestamp, '^(%d%d%d%d%-%d%d%-%d%d[ T]%d%d:%d%d:%d%d)(.*)$')
            if seconds and (fraction == '' or string.match(fraction, '^%.%d%d%d$'))
                and value and value == value and math.abs(value) < math.huge then
                -- Native history exports milliseconds. Use a common sort key even for mixed files.
                hasMillis = hasMillis or fraction ~= ''
                local time = string.gsub(seconds, 'T', ' ', 1) .. (fraction == '' and '.000' or fraction)
                points[#points + 1] = {time = time, value = value, index = index}
                total = total + value
                low = low and math.min(low, value) or value
                high = high and math.max(high, value) or value
            end
        end
    end
    table.sort(points, function(a, b)
        if a.time == b.time then return a.index < b.index end
        return a.time < b.time
    end)
    local samples = CSelectHelp()
    samples:addFieldMult('time,value')
    for index = math.max(1, #points - 299), #points do
        local point = points[index]
        local time = hasMillis and point.time or string.sub(point.time, 1, 19)
        samples:addStringLine2(time, string.format('%.17g', point.value))
    end
    local chart = CLuaChartUtil()
    if not chart:setWnd(ui:getDialogCode(), chartId) then return nil, chart:lastError() end
    local timeFormat = hasMillis and 'yyyy-MM-dd HH:mm:ss.zzz' or 'yyyy-MM-dd HH:mm:ss'
    if not chart:setHelpTime(samples, options.seriesName or 'Samples', 'time', 'value',
        'historical-line-chart', timeFormat, true) then return nil, chart:lastError() end
    chart:redraw()
    local count = #points
    return {count = count, plotted = math.min(count, 300), min = low, max = high,
        average = count > 0 and total / count or nil}
end
