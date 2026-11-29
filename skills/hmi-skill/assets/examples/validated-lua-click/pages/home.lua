-- UTF-8 page script paired with pages/home.tui.
-- Smoke test only: no device read/write, no network, no database, no external dependency.
-- Event auto-registration convention: "onClick" + widgetId concatenated directly,
-- so button ack_button is handled by onClickack_button (no extra underscore).
-- Deliberately no ui:setClickEvent call: the global handler above is registered automatically.

function onClickack_button()
    if not ui:set("ack_status", "ACKNOWLEDGED_V2") then
        print("ack_status update failed")
    end
end