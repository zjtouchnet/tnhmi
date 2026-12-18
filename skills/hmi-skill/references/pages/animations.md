# 控件动画配置

## AI 配置步骤

离线编辑时，用 `python scripts/catalog.py controls show <控件类型> --property animations` 查允许的动画和变色目标。再用 `--property animations.<动画类型>` 只取该动作的参数。批量查询可用 `authoring_context.py --detail compact`，每类控件的 `animationCapabilities` 来自设计器公开定义。空列表表示该控件没有通用二维动画。三维场景内部的设备、部件和模型动画走[三维场景](../project/scene3d-draft.md)。

不要把设计标记写成表达式。显隐、闪烁、变色分别查询 `animations.visible`、`blink`、`color`，水平或垂直移动查询 `translate` 和对应的 `movementType`。例如文字变色选择 text，直线变色选择 border。禁用和恢复可用页面脚本 `ui:disable(cid)` 和 `ui:enable(cid)`，保留原权限判断。多状态显示先查控件的读绑定和状态映射。只改外观时保留已有绑定、报警阈值和业务规则。缺少业务阈值时从工程或用户取得，不自行填写。

1. 用 `hmi_capability_query` 查询控件的原生类型和 `fieldPaths:["animations"]`，从 `nativeWidgetSchema.optionalPropertyDefs` 查看该类型允许的动画、字段和 JSON 类型。
2. 从工程查询点位，按返回的设备 ID、段、地址和数据类型编写读绑定。新控件可在 `widget.add.properties.animations` 一起保存。修改已有控件时用 `widget.setProperties`，指定保存后的 CID。临时引用只在创建它的同一批内有效。
3. 用 `hmi_workspace_inspect` 按 CID 回读 `fields:["animations"]`。源结构用 `hmi_project_check` 检查。需要编译或实跑时，查看[构建与运行专题](../project/dsh-runtime.md)，在设计器 AI 中用 `hmi_tool_scope` 选择 `runtime` 并调用 `hmi_project_build`，取得实际构建产物。实跑时改变点位至少两次，确认输入变化及条件解除后的状态。

## 保存结构

动画位于 `props.animations` 对象，以动画类型名为键。每项是 `enabled/binding/trigger/params`，不使用 CSS 动画字符串或 JS 动画函数。

```json
{
  "animations": {
    "visible": {
      "enabled": true,
      "binding": {"deviceId": "PLC1", "segment": "0x", "address": "0", "type": "BOOL", "length": 1},
      "trigger": {"type": "==", "value": "1"},
      "params": {"playMode": "dataSource", "visible": true}
    }
  }
}
```

PLC1、段和地址要替换为工程中已查询的实际可读配置。binding 类型键为 `type`，可选 length 和 bitStart 为整数。表达式通过 `expressionEnabled/expression`，表达式只使用当前输入变量 `value`。trigger 的标准类型为 changed、==、!=、>、>=、<、<=、range；显隐、闪烁、变色、换图使用比较或范围。比较值用字符串 value，范围上下限用字符串 minimum/maximum。位移量、映射范围、时长等 params 使用 JSON 数字。

例如已有本机 HMI `0 / LW / 0` 的 UINT16 点位，横向位置映射可由矩形的下面一项完成。匹配 0、50、100 时，相对控件的原始横坐标移动 0、100、200 像素。

```json
{
  "animations": {
    "translate": {
      "enabled": true,
      "binding": {"deviceId":"0","segment":"LW","address":"0","type":"UINT16","length":1},
      "params": {
        "playMode":"dataSource","movementType":"horizontal",
        "animationCategory":"position","driveMode":"position",
        "startOffsetX":0,"endOffsetX":200,"inputMinimum":0,"inputMaximum":100
      }
    }
  }
}
```

上面的位移位置映射直接使用单个点位值，省略 trigger。若同点位还控制到位标签，给标签设置 `visible` 动画，比较条件使用 `{"type":">=","value":"70"}`。周期播放按类型设置 `params.playMode`，可自动播放的类型以能力查询为准。

### 连续旋转和变色

- 旋转的 `params.driveMode:"continuous"` 读取两个相邻值。绑定的基地址是使能值，0 时恢复，非 0 时读取下一个同类型值作为角度输入。按类型的寄存器宽度和长度计算第二个地址。使用 `UINT16`、`length:1` 绑定 `0 / LW / 0` 时，`LW0` 是使能，`LW1` 是角度输入。先查询两个地址是否可读，再设置 `inputMinimum/inputMaximum` 和 `startAngle/endAngle`。选 `dataSource`，省略触发条件和表达式。验收时保持使能非 0，改变角度输入，再将使能置 0 核对恢复。
- `color` 的条件成立期间，原生运行端在起始色和目标色之间往返渐变。条件解除后恢复原色。验收时在条件成立期间连续取样，再读回解除后的颜色。

### 缩放、透明度和解除后恢复

- 缩放的 `startScaleX/startScaleY/endScaleX/endScaleY` 和 `scaleX/scaleY` 保存倍率，范围 `0.01` 至 `100.0`。`100%` 写 `1.0`，`150%` 写 `1.5`，`200%` 写 `2.0`。中心坐标 `centerX/centerY` 用 `0.0` 至 `1.0` 的相对位置，中心点是 `0.5, 0.5`。
- `startOpacity/endOpacity/opacity` 保存 `0.0` 至 `1.0` 的不透明度。`100%` 写 `1.0`，`25%` 写 `0.25`。
- 用户要求条件解除后复原时，为 `scale` 和 `opacity` 明确写入 `params.autoRestore:true`。一次响应设置 `loop:false`，`durationMs` 用毫秒。省略 `autoRestore` 时不会在条件解除后自动复原。保存后回读倍率、透明度和恢复开关，再实际验证未触发、触发、解除三个阶段。

例如条件成立时，从原尺寸按中心变为 `150% × 200%`，在 `200` 毫秒内过渡，`scale.params` 应保存为 `{"playMode":"dataSource","startScaleX":1,"startScaleY":1,"endScaleX":1.5,"endScaleY":2,"centerX":0.5,"centerY":0.5,"durationMs":200,"loop":false,"autoRestore":true}`。同条件下从不透明变为四分之一不透明度，`opacity.params` 应保存为 `{"playMode":"dataSource","startOpacity":1,"endOpacity":0.25,"durationMs":200,"loop":false,"autoRestore":true}`。两个动画分别带上它们的 `binding` 与 `trigger`。

## 支持范围

| 控件族 | 允许动画 | 颜色目标 |
|---|---|---|
| svg | visible/blink/opacity/color/translate/scale/rotate | fill/background |
| picture/bit_lamp/word_lamp | visible/blink/opacity/color/translate/scale/rotate | background；图片内部颜色用状态配置 |
| rect/ellipse/circle/shape/line | visible/blink/opacity/color/translate/scale/rotate | fill/border，line 只支持 border |
| button/color_button/combo_button/function_key/set_bit/set_word/multi_state_switch | visible/blink/opacity/color/image_switch | background/border；专属页面是否显示还受 buildUi 限制 |
| label | visible/blink/opacity/color/font_size/marquee/translate/scale | text |
| container/pipe/pro_h/pro_v/prograss/thermo 及能力目录中的自绘仪表 | visible/opacity | 无通用颜色动画；旧 pipeh/pipev 必须先迁移为 pipe |
| dock/frame/group/spliter/tab/toolbar | 无通用动画 | 无 |

其他类型没有默认动画能力。不能因为某类型能存 props 就给它加 rotate；设计器保存过滤器会去掉不支持配置。

## params 按功能读取

| 动画 | 专属参数 |
|---|---|
| visible | visible |
| blink | intervalMs |
| color | target/startColor/endColor/color |
| opacity | startOpacity/endOpacity/opacity/durationMs/loop/pingPong/autoRestore |
| font_size | startSize/endSize/size/durationMs/loop/pingPong/autoRestore |
| image_switch | startImageSource/endImageSource/imageSource |
| scale | startScaleX/startScaleY/endScaleX/endScaleY/scaleX/scaleY、centerX/centerY、durationMs/loop/pingPong/autoRestore |
| rotate | startAngle/endAngle/angle、driveMode（timed/continuous）、inputMinimum/inputMaximum、centerX/centerY、durationMs/loop/pingPong/autoRestore |
| marquee | direction/distancePx/gapPx/durationMs/loop/autoRestore |
| translate | movementType、animationCategory（position/cycle）、driveMode（position/timed）、pathPoints/pathMode、startOffsetX/Y/endOffsetX/Y/offsetX/Y、inputMinimum/Maximum、timingMode/speedPxPerSecond/durationMs、loop/pingPong、cycleMode/closed |

`image_switch` 使用原生图库返回的注册短文件名。先用 `hmi_picture_query` 查询原生图库，自动选图时优先 `reviewRequired:false` 的素材。普通按钮初始图片通过 `imageStates` 配置。条件成立时显示 `params.endImageSource`。条件解除后显示 `params.startImageSource`，省略起始图则恢复按钮原有图片及其状态变化。需要实际换图时，选择两个不同的短文件名，并通过运行端核对初始、触发和解除三张画面。

位置映射与周期运动有不同驱动方式；路径点数组不是字符串。translate 的路径/速度、rotate 的输入映射、scale 的中心参数应读取对应详细 editor/validator 快照，使用其范围及启用条件。不要给所有动画统一添加 durationMs 后认为行为相同。

提交新建或修改时，为目标动画类型提供完整配置。AI 工具更新同类型的一个条目，其余动画保留。只需停用时，对该类型提交 `{"enabled":false}`，已保存参数照常保留。启用点位驱动动画需要可读绑定。

## 源码依据

- `src/workspace/animation/animation_config_types.h`：binding/item 数据类型。
- `src/workspace/animation/animation_config_serializer.cpp`：`animationConfigToMap`、`animationBindingToMap`、`writeAnimationConfigsToProps`。
- `src/workspace/animation/animation_capability_registry.cpp`：`animationCapabilityForWidgetType`、`filterUnsupportedAnimationConfigs`。
- `src/workspace/animation/animation_config_validator.cpp`：实际参数和保存条件。
- `src/workspace/animation/*_animation_editor.cpp`：各类 `saveParams`/配置参数写入。
- `src/workspace/animation/animation_trigger_editor.cpp`、`animation_binding_editor.cpp`：触发器和读地址格式。
- `src/editor/DesignerAnimationPreview.cpp`：设计预览；实际运行由运行器动画实现验证。
- 配套运行端 `src/database/project_db.cpp` 的 `animationBindingChannels` 计算旋转通道地址，`src/runtime/runtime_page_host.cpp` 应用角度映射和变色。
