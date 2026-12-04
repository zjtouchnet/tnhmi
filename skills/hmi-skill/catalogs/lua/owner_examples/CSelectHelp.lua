-- CSelectHelp 直接使用类名构造，用来保存“字段 + 多行数据”
local rows = CSelectHelp()
rows:addFieldMult("code,name,status")
rows:addStringLine3("A001", "设备一", "运行")
rows:addStringLine3("A002", "设备二", "停止")

for row = 0, rows:size() - 1 do
    local code = rows:vs(row, "code")
    local name = rows:vs(row, "name")
    local status = rows:vs(row, "status")
    print(code, name, status)
end

-- 同一个 rows 可以继续交给表格、图表或树控件
local grid = ui:getGrid("grid1")
grid:setHelp(rows)
