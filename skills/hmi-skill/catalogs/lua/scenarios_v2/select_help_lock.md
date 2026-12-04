# CSelectHelpLock 在线程共享数据中的正确使用

共享结构化数据使用线程安全版本。

## 适用条件与选择建议

共享结构化数据使用线程安全版本。

## 设计器准备

只有在数据需要跨后台任务共享时才使用 CSelectHelpLock；普通页面内数据使用 CSelectHelp。准备 status_text，并确保后台任务结束前页面仍然有效。

## 完整脚本

```lua
local sharedRows = CSelectHelpLock()
sharedRows:addFieldMult('code,state')

function start_shared_worker()
    local worker = [[
        sharedRows:addStringLine2('A001', '运行')
    ]]
    local finished = [[
        ui:set('status_text', '共享数据行数：' .. sharedRows:size())
    ]]
    ui:run(worker, finished, 'shared_rows_task')
end
```

## 事件挂接

在线程共享容器中创建字段和行；后台任务写入；完成回调再读取 size 并更新界面。CSelectHelpLock 的重点是线程安全，不是普通 CSelectHelp 的别名。

## 正常、空结果和错误结果

共享数据可以被后台任务安全更新；GUI 更新集中在完成回调；页面关闭时应停止任务，避免回调访问已销毁页面。

## 常见错误与排查

不要为了普通单线程脚本增加锁对象；共享容器仍然需要一致的字段定义；任务取消和页面生命周期必须一起设计。

## 相关 API

`CSelectHelpLock.addFieldMult`, `CSelectHelpLock.addStringLine2`, `CSelectHelpLock.size`, `CUILuaUtil.run`, `CUILuaUtil.set`
