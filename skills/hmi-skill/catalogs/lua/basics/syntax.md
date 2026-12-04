# 变量、条件、循环和函数

Lua 使用 `local` 声明局部变量。字符串、数字、布尔值和 `nil` 是最常见的值。

```lua
local count = 3
if count > 0 then
    for index = 1, count do
        ui:tip("第 " .. index .. " 次")
    end
end
```

优先使用局部变量；函数保持短小，并让每条错误路径都有明确结果。
