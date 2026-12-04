-- Page script: Lua Action Bridge Probe
-- Button click: execute variable.write via Action API, display actual boolean results.

function onClickbtn_action_probe()
    -- First call: valid variable.write with proper parameter table
    -- Write constant 41 to Local HMI device 0, LW address 60, UINT16, length 1
    local ok1 = ui:executeAction("variable.write", {
        target = {
            deviceId = "0",
            segment = "LW",
            address = "60",
            type = "UINT16",
            length = 1
        },
        ["write.algorithm"] = {
            type = "writeConstant",
            config = {
                writeValue = {
                    sourceType = "constant",
                    constant = { value = 41 }
                }
            }
        }
    })

    -- Second call: invalid - pass a string instead of parameter table
    local ok2 = ui:executeAction("variable.write", "this_is_a_string_not_a_table")

    -- Display actual boolean return values (not hardcoded)
    ui:set("valid_result", tostring(ok1))
    ui:set("invalid_result", tostring(ok2))
end
