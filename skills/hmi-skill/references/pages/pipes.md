# 独立管道与管网

新建工艺图先决定实际流向、检修空间和设备位置。通过 `python scripts/example_brief.py control-pages pumpwatch --type picture --pattern` 取单件几何。localGeometry.size 为参考宽高 (w,h)，ports 每项为 [朝外方向,u,v]，sightRect 为液位窗相对矩形。它们均以单件图片左上角为原点，与范例排布无关。等比居中 contain 放入 (X,Y,W,H) 时，s=min(W/w,H/h)，管口在 (X+(W-w*s)/2+u*s, Y+(H-h*s)/2+v*s)。液位窗用同样变换，宽高乘 s。用管口反推直段和弯头，法兰略微盖住管端，设备在管道上层。没有锚点时根据图库原图核对接口，不照抄整屏坐标。

`check 工程目录 --new-design` 的 portReview 提示已标定图库元件附近未找到朝向匹配的直管或弯头端点，expected 是建议检查的页面坐标。提示仅供定位。旋转、三通直连、预留管口及未标定图片需单独核实。运行时核对所有接口、流动方向、文字遮挡和报警状态。joinReview 会拦截互相声明连接、端点却相距超过 4 px 的常规横竖直管。中间有阀、过滤器等图片时，两段管道在各自法兰处结束，只记录真实相接的 pipe 端点。

在设计器中制作三通管网，先用 `hmi_context_prepare` 查询当前页以及 `pipe` 的尺寸和属性，再用 `hmi_change_prepare` 批量创建管段。取得真实 CID 后，同批配置互反的 `pipe.connections`。布局和端点可从[四段三通示例](../../assets/examples/pipe-network-static/pages/home.tui)只读查阅。最后用设计器的管道几何结果核对接缝。

水平直管的 `pipe.flow_direction: 1` 从 `start` 向 `end`（左向右），`-1` 反向。竖直直管设 `pipe.rotation.orientation: 1` 时，`start` 在上、`end` 在下，所以向上流设 `-1`。三通向右、向上分流时使用 `pipe.endpoint_flow_directions: {"west":1,"east":-1,"north_branch":-1}`。启动动画需要 `pipe.enable_flow: true` 和正流速。例如测试时设 `pipe.flow_speed: 35`，初始单独关闭 `pipe.enable_flow`。

要随泵状态启停，从实际点位读回运行状态后，以字符串 `"true"` 或 `"false"` 调用 `ui:setProp(cid,"pipe.enable_flow", value)`，逐段检查返回值是否为 `1`。验收时先比较两张静止画面，再比较启动后的多张画面，最后验证停止后纹样不再移动。接缝和动态流动要分别核对。

## 类型与平面结构

管网统一使用 `widgetType: "pipe"`，每段是普通页面 widget。`pipeh`、`pipev` 是禁用的旧类型：AI 不得新建、复制或继续保留，也不得写进 `props.bcg.commandKey`。旧工程遇到 `pipeh` 时迁移为 `pipe` 并设 `pipe.type: "straight"`、`pipe.rotation.orientation: 0`；遇到 `pipev` 时迁移为 `pipe` 并设 `pipe.type: "straight"`、`pipe.rotation.orientation: 1`。两者的 `pipe.rotation.angle_degrees` 初始为 `0`，同时保留原几何尺寸与能够映射的业务属性，再用设计器复核。精确机器规则见 `catalogs/controls/generation-policy.json`。

把管网画成一张图片会丢失各段可编辑性和绑定。历史源码契约中出现旧名称，只是为了识别和迁移旧工程，不构成允许使用的控件目录。

props 中使用带点的原样键。当前可连接管型为 `straight/tee/cross/elbow_east/elbow_south/elbow_west/elbow_north/straight_coupling/multi_bend_spool/u_shape_tray`，最终以 `catalogs/controls/pipe-endpoints.json` 为准。四角旁路元数据已标记 `removed` 且没有端点，不作为新生成管型。未知键在实现中可能回退 straight；不把回退外观视为成功支持。

```json
{
  "widgetId": "pipe_feed",
  "widgetType": "pipe",
  "displayName": "进料主管",
  "x": 180, "y": 240, "z": 1,
  "width": 240, "height": 24,
  "group_id": 0,
  "enabled": true, "visible": true, "locked": false, "readOnly": false,
  "props": {
    "pipe.type": "straight",
    "pipe.rotation.orientation": 0,
    "pipe.rotation.angle_degrees": 0,
    "pipe.enable_flow": false,
    "pipe.flow_direction": 1,
    "pipe.flow_speed": 0,
    "pipe.flow_phase": 0,
    "pipe.outer_width_override": 20,
    "pipe.fluid_width_ratio": 1,
    "pipe.inner_wall_color": "#87919E",
    "pipe.outer_wall_color": "#56606E",
    "pipe.fluid_color_override": "#38BDF8",
    "pipe.connections": {}
  }
}
```

例子仅是一段无流动的直管，不声称已连接设备。实际插入优先使用包内管道预设的尺寸/属性，并保留其主类型与锚点。

完整互反连接和已验证静态布局可参考技能内的 [四段三通管网例子](../../assets/examples/pipe-network-static/README.md)；源码、配对 Lua、预览及验证摘要都在该目录，不依赖外部示例工程。不要把其中的静态箭头当成动画、复制为现场地址或替换用户已有业务。

## 旋转、厚度与几何

外接矩形与管体方向是两个设置：只把 width/height 改成细高或宽扁，不会自动改变 `pipe.rotation.orientation`。普通直管的水平例子是 width=240、height=24、orientation=0、angle_degrees=0；竖直例子是 width=24、height=240、orientation=1、angle_degrees=0。重排已有管段时同时核对尺寸与方向，不保留与新布局相反的旧 orientation。orientation 与 angle_degrees 相加：若只需90度，不要既设 orientation=1 又另加 angle_degrees=90而转成180度。

主干和支管可分别使用 `pipe.main_run_outer_width_override`、`pipe.branch_run_outer_width_override`；总外宽使用 outer_width_override。`geometry_anchor_x/y` 及 secondary/tertiary 等锚点是具体形状几何参数，按已知预设使用，不能假设所有 elbow/tee 都是外接矩形正中央。图片有不透明背景时还需检查 z 层级和走管路径，管段在图片背后不可见不是接缝成功。

外接矩形边缘并不必然是连接端点。人工排布时应先固定同一管径、方向和端点坐标，再设置连接关系。预设的渲染边界可能超出 widget 的 nominal 矩形，需预览确认。

## 连接数据

内部 MCP 写入须先核对当前 `pipe.connections` 的已发布 schema，并按 [管道连接差量](../mcp/typed-changes.md#管道连接差量) 使用真实 widgetId 同批设置互反端点；新管段通常分“批量创建取 ID”和“设置连接/必要几何”两批。外部文件模式仍使用下述相同原生结构。工具旧版本没有该字段时，文档示例本身不代表工具可写。

`pipe.connections` 是以本地端点键为键的对象，值为 `{peer_id,peer_endpoint}`：

```text
"pipe.connections": {
  "<本地真实端点键>": {
    "peer_id": "<同页另一管道 widgetId>",
    "peer_endpoint": "<对方真实端点键>"
  }
}
```

这是结构说明，不可把尖括号占位直接落盘。端点键必须来自 `catalogs/controls/pipe-endpoints.json` 的具体 `typeKey`，不能按屏幕方向猜。当前直管的稳定本地键是 `start/end`，三通是 `west/east/north_branch`，十字是 `west/east/north/south`；键是局部身份，方向旋转后仍不变。未知或 removed 管型不能靠运行时回退成 straight 来验收。目标必须是同页 pipe widget，双方端点键必须互相对应；禁止自连、缺失引用和多个连接占用同一对端口。旧的 `pipe.connection_peer_id`、`pipe.connection_local_endpoint`、`pipe.connection_peer_endpoint` 三键仍保持兼容。运行时在 `pipe.connections` 为空时会只读解析完整旧三键；`hmi.py check` 同样只读验证，不把旧值迁移写回。新生成仍优先使用完整 `pipe.connections` 对象。

连接设置包括 `pipe.join_auto/join_same_type/join_collinear/join_facing/join_max_angle/join_max_distance`；其值表达连接判定约束，不能代替真正几何相接。批量移动已连接管段应保持端点对齐，复制管网时重映射 peer_id。

## 流动与状态

流动由 `pipe.enable_flow/flow_direction/flow_speed/flow_phase` 和粒子长度、间隔、比例等控制；颜色包括 fluid_color_override。`pipe.state`、`pipe.fluid_type`、outer_wall_subtype 等是枚举，必须依据目录说明，不凭显示名称猜整数。

`pipe.enable_flow:false` 禁止时间驱动的流动动画，不表示必须隐藏静态箭头/粒子纹理。静态导图可能仍有这些方向标记；不要看到箭头就推断正在流动、反复翻源码或改变其它流体属性。是否动画只能在运行器随时间观察，静态PNG不能证明动画运行。

脚本改流动开关应使用已发布的字符串参数：`ui:setProp("pipe1", "pipe.enable_flow", "false")` / `"true"`，返回 `1` 才表示设置成功；不要把第三参写成 Lua boolean。`getProp` 回读的是字符串，不用 `if 回读值 then` 识别真假。此规则只针对 Lua API 入参，页面原生 `props["pipe.enable_flow"]` 仍为 JSON boolean，详见 [Lua 返回值与类型](../logic/lua-values-and-errors.md)。

三通和十字管的每个端口可用 `pipe.endpoint_flow_directions` 单独设置：三通端点键是 `west/east/north_branch`，十字端点键是 `west/east/north/south`；值 `1` 表示流入交汇中心，`-1` 表示流出中心，`0` 表示停止。端点键是旋转后仍稳定的本地身份；使用当前几何元数据判断它此刻位于页面的哪个方向。缺少此 map 的旧工程仍按 `pipe.flow_direction`、`pipe.main_run_flow_direction` 和 `pipe.branch_run_flow_direction` 工作。不要为了兼容而把旧工程自动转换成新 map。

启动画面动画只表示绘制行为。要随泵/阀/流量变化，另加真实设备值源及动作，保证读值成功时才采用期望状态。连接拓扑本身不模拟压力或流体物理过程。

## 核验

- 离线检查 widgetId 和 peer_id、无重复 ID、connections 结构、管型端点键、同页 pipe peer、互反关系、自连、端口占用和双方显式介质冲突。
- 直管方向与明显细长的外接框相反时，深检查会给出方向提示；它不自动交换尺寸、旋转或改层级。无提示也不代表端点连接正确，短接头/非正交角度仍需看图。
- 有效管型的单段管道没有 `pipe.connections` 或值为 `{}` 都合法；不要求每段管道都连接。未知/removed 管型仍不通过；缺少管型端点元数据时给出警告，不推测端点键。
- 真实端点位置、旋转后朝向、接缝、支管厚度、流动画面必须由设计器/运行器验证。若包内缺某管型端点元数据，不编造；保留已验证预设并在验证报告标记具体几何待检查。
- 用户要求物理接缝相接时，在普通深检查之后使用 `hmi.py verify <project.tnp> --designer <设计器> --output <新报告目录> --require-pipe-joins`。查 `details.checks.pipeConnectionGeometry` 的真实页面端点和 `joins[].distancePx/aligned`，再看PNG；对方端点可能隔着几百像素，即使互反关系合法、管体交叉也不能判为已连接。没有原生几何证据的旧设计器须报告该项未验证，不能靠归一化端点猜值；详见 [命令行验证](../verification/designer-cli.md)。

## 源码依据

- `src/editor/PipeControl.cpp`：`pipeTypeFromKey`、`mergedPipeProps`、`normalizedPipeProps`、`pipePropertiesFromProps`、`pipeConnectionEntries`、`analyzeDedicatedPipeNetwork`。
- `src/editor/PipeControl.h`：`snapPipeRotationToOrthogonal`、管道分析接口。
- `assets/config/widget_default_props.json`：pipe 默认字段。
- `tn_ai_app/src/widget_factory/controls/pipe_control.cpp`：相同带点属性、旋转与连接端点读取、运行绘制。
