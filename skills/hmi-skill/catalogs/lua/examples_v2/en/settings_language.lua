function load_environment()
    local site = ui:getSetting('site_code')
    if site == '' then
        ui:warn(ui:trs('未配置站点编号'))
        return
    end
    ui:setSysVar('runtime.current_site', site)
    ui:set('site_text', site)
    ui:set('status_text', ui:trs('环境加载完成'))
end
