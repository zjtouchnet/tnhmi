-- Companion to references/logic/custom-login-page.md.
-- Example IDs: account_input, password_input, feedback_label, clear_button.
-- Keep real existing IDs when adapting this example.
-- login_button uses native session.login.silent and its error branch;
-- logout_button uses command.execute(system.logout). No password comparison.
function onClickclear_button()
    local account = ui:set("account_input", "")
    local password = ui:set("password_input", "")
    local feedback = ui:set("feedback_label", "")
    if not account or not password or not feedback then
        print("Login clear target unavailable")
    end
end

function refresh_login_feedback()
    local state = ui:getSystemVariable("session.user.login_state")
    local logged = state == true or state == 1 or state == "1" or state == "true"
    local name = ui:getSystemVariable("session.user.name")
    local text = logged and ("已登录：" .. tostring(name)) or "未登录"
    if not ui:set("feedback_label", text) then print("Login feedback target unavailable") end
end
