# Common Pic 按需查看

Common Pic 的真实资源来自统一 `hmi_picture.db`，由已有原生查看器渲染。AI需要视觉确认时，不导出整个图库，不把预览PNG当作工程资源：

技能包不保存当前图库的资源清单、预设或状态组快照。按当前入口查询目标图库；缺少查询工具或数据库时报告未查询，不回退旧快照。案例截图仅作说明。
2. 内部模式只在需要看图时调用 `hmi_picture_preview(shortFileName, stateValue?, width?, height?)`；外部模式统一用 C++ 工具的 `preview`。一次只渲染本轮所需的原名和状态，核对实际 PNG 和图库说明。在线循环罐 `inline_recirculation_tank_process_skid_variable_level_base.svg` 的液位值表示高度百分比。
3. PNG 仅用于当前对话的视觉检查，不能写入 `.tui` 的 `imageSource`/`backgroundImage`。工程仍只保存图库登记的 Common Pic 短文件名。

外部模式使用同一个静态工具，复用已安装查看器、导出单张后退出；技能中没有预导出的图库图片或合页：

```text
hmi_picture_query.exe preview <真实短文件名> --output <已有目录中的绝对.png>
```

数据库、查看器定位和32..2048像素边界见[原生查询与预览](picture-search-fast-path.md)。成功返回JSON及实际PNG路径，失败返回非零退出码；调用者需读取PNG，不能仅凭success声称外观正确。工具不启动普通设计器或加载工程，也不导出整库。

底层common_picture_viewer及旧设计器前置命令仍保留兼容，但AI默认不再改走其它入口。查询/完整preset读取无需查看器；只有按需PNG预览才使用它，不新增运行库。缺少工具、数据库或查看器时如实报告，不安装Python、不编造本地预览路径。
