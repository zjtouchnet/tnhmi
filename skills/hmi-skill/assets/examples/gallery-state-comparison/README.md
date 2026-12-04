# 图库状态和连续液位对照

![设计器验证预览](preview.png)

本目录包含完整工程、预览图和 `verification-summary.json`；所引用的图库说明与目录也在本技能库内，无需其它工程目录。

这是一个静态原生工程：上排使用同一泵资源的5个真实状态，下排同一容器分别显示20%、55%、85%液位。它不执行网络或PLC写入，也不把图片状态擅自解释为现场运行状态。

## 阅读顺序

1. `example-sources.json`：两个真实资源名称与生成边界。
2. `pages/home.tui`：每个pump_state_*保留完整imageStates，仅props.value不同；tank_*使用container类型，value分别20/55/85，maximum=100。
3. `project.tnp`：原生清单和首页；`pages/home.lua`只有模板注释，没有虚构点击回调。
4. 用 [系统图库查询工具](../../../references/pages/picture-search-file-mode.md) 按原短名查看每个注册状态和参数。

泵资源 `000_centrifugal_pump_0.svg` 的当前预览中，状态2带锁图形，状态3带温度图形，状态4带警示图形；这些是视觉描述，不构成现场状态码协议。实际PLC可能采用完全不同的状态码，需显式映射。

## 可以怎样改造

- 多张静态对照变成一个动态控件：保留一个pump_state控件及全部imageStates，给它绑定已经确认状态映射的本地值源/设备值；不要只留下默认状态。
- 容器改为实时液位：保留container的最大值和量程映射，用正确类型/单位的值源更新液位；不要把20/55/85写入imageStates状态编号。
- 换图时，通过系统图库查询工具取得另一个完整 preset，保持当前控件 ID、几何、绑定和动作，按新图的状态和参数更新图片属性。

## 验证

本例已通过设计器源校验、加载、clean-room恢复、布局、整页渲染和XDP编译，并检查渲染中的5种状态和3档液位。未执行动态绑定/PLC或运行器交互测试。运行渲染需要目标程序的Common Pic资源库；离线AI生成不需要DLL。

在技能目录运行 `python scripts/maintainer/generate_gallery_example.py <新目录>` 可重新生成工程。脚本从当前系统库批量读取两个原始资源的完整配置，再复制 starter。可用 `TN_HMI_DESIGNER_PATH` 指定安装，也可通过 `TN_HMI_PICTURE_QUERY_PATH` 和 `TN_HMI_PICTURE_DATABASE` 指定查询工具与图库。目标目录须是新目录。
